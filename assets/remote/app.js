"use strict";

const element = id => document.getElementById(id);
const storageKey = "jarvis_companion_session";
let token = "";
let expiry = 0;
let polling = false;
let capabilities = {};
let scanningApps = false;
let updatingWindow = false;
try {
  token = sessionStorage.getItem(storageKey) || "";
  localStorage.removeItem("jarvis_peer_2");
} catch {}

function message(text, isError = false) {
  const output = element("output");
  output.textContent = text;
  output.toggleAttribute("data-error", isError);
}

function state(kind, text) {
  element("connection").dataset.state = kind;
  element("connection-label").textContent = text;
}

function showPairing() {
  element("login").hidden = false;
  element("panel").hidden = true;
  element("disconnect").hidden = true;
  element("countdown").hidden = true;
  element("hero-title").textContent = "Pair your phone";
  element("hero-subtitle").textContent = "Scan the desktop QR code or enter the pairing key.";
}

function forget() {
  token = "";
  expiry = 0;
  capabilities = {};
  element("open-apps").textContent = "";
  delete element("open-apps").dataset.snapshot;
  try { sessionStorage.removeItem(storageKey); } catch {}
  showPairing();
  state("idle", "Awaiting pairing");
}

async function request(path, { method = "GET", body, key = token, binary = false } = {}) {
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  const timer = controller && setTimeout(() => controller.abort(), binary ? 60000 : 8500);
  try {
    const response = await fetch(path, {
      method,
      headers: { Authorization: "Bearer " + key, "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
      cache: "no-store",
      signal: controller ? controller.signal : undefined
    });
    if (response.ok && binary) return response.blob();
    const data = await response.json();
    if (!response.ok) {
      if (response.status === 401 && path !== "/api/pair") forget();
      throw new Error(data.error || "The desktop rejected this request.");
    }
    return data;
  } catch (error) {
    if (error.name === "AbortError" || error instanceof TypeError) {
      throw new Error("Desktop unreachable. Check your Wi-Fi or private VPN and try again.");
    }
    throw error;
  } finally {
    if (timer) clearTimeout(timer);
  }
}

function connected() {
  element("login").hidden = true;
  element("panel").hidden = false;
  element("disconnect").hidden = false;
  element("hero-title").textContent = "Desktop connected";
  element("hero-subtitle").textContent = "Your JARVIS session is ready.";
  state("online", "Paired");
}

function metric(id, value) {
  const meter = element(id + "-meter");
  if (typeof value !== "number" || !Number.isFinite(value)) {
    element(id).textContent = "—";
    meter.hidden = true;
    return;
  }
  element(id).textContent = Math.round(value) + "%";
  meter.value = Math.min(100, Math.max(0, value));
  meter.hidden = false;
}

function updateCountdown() {
  if (!expiry || !token) return;
  const seconds = Math.ceil((expiry - Date.now()) / 1000);
  if (seconds <= 0) {
    forget();
    message("Session expired. Open a new pairing session on your desktop.", true);
    return;
  }
  const minutes = Math.floor(seconds / 60);
  element("countdown").textContent = "Session ends in " + minutes + ":" + String(seconds % 60).padStart(2, "0");
  element("countdown").hidden = false;
}

async function status(report = false) {
  if (!token || polling) return;
  polling = true;
  const activeToken = token;
  try {
    const data = await request("/api/status", { key: activeToken });
    if (activeToken !== token) return;
    const desktop = data.status || {};
    const peers = data.devices || {};
    connected();
    element("hero-subtitle").textContent = desktop.host || "Your JARVIS session is ready.";
    metric("cpu", desktop.cpu_percent);
    metric("ram", desktop.memory_percent);
    metric("disk", desktop.disk_percent);
    element("devices").textContent = (peers.online ?? 0) + " online · " + (peers.paired ?? 0) + " paired";
    element("voice").textContent = desktop.voice_state
      ? "Voice: " + desktop.voice_state + (desktop.always_listening ? " · Always-on mic" : "") : "";
    element("file-panel").hidden = !data.shared_folder;
    if (!data.shared_folder) {
      element("file-list").textContent = "";
      element("file-up").hidden = true;
      element("shared-folder").textContent = "";
    } else if (!element("shared-folder").textContent) {
      element("shared-folder").textContent = data.shared_folder;
    }
    const pause = element("pause");
    const mute = element("mute");
    pause.dataset.command = desktop.commands_paused ? "resume" : "pause";
    pause.textContent = desktop.commands_paused ? "Resume commands" : "Pause commands";
    mute.dataset.command = desktop.mic_muted ? "unmute assistant" : "mute assistant";
    mute.textContent = desktop.mic_muted ? "Unmute mic" : "Mute mic";
    capabilities = desktop.capabilities || {};
    renderAccess(desktop.commands_paused);
    renderWeather(desktop.weather);
    if (capabilities.apps) loadRunningApps();
    if (data.expires_at && data.server_time) {
      expiry = Date.now() + (data.expires_at - data.server_time) * 1000;
      updateCountdown();
    }
    if (report) message("Desktop status refreshed.");
  } catch (error) {
    if (token) state("offline", "Connection interrupted");
    message(error.message, true);
  } finally {
    polling = false;
  }
}

async function pairDevice() {
  const key = element("key").value.trim();
  if (!key) return;
  const submit = element("pair");
  if (submit.disabled) return;
  submit.disabled = true;
  state("waiting", "Pairing…");
  try {
    const data = await request("/api/pair", { method: "POST", key, body: { label: element("name").value } });
    token = data.token;
    try { sessionStorage.setItem(storageKey, token); } catch {}
    element("key").value = "";
    await status(true);
  } catch (error) {
    state("offline", "Could not pair");
    message(error.message, true);
  } finally {
    submit.disabled = false;
  }
}

element("pair-form").addEventListener("submit", event => {
  event.preventDefault();
  return pairDevice();
});

async function command(text) {
  if (!token) return;
  try {
    const data = await request("/api/command", { method: "POST", body: { command: text } });
    message(data.result || "Desktop action requested.");
    setTimeout(() => status(), 300);
  } catch (error) {
    message(error.message, true);
  }
}

element("status").addEventListener("click", () => status(true));
element("lock").addEventListener("click", () => {
  if (confirm("Lock the desktop now?")) command("lock screen");
});
element("launch-form").addEventListener("submit", event => {
  event.preventDefault();
  const app = element("app").value.trim();
  if (app) command("launch " + app);
});
element("load-apps").addEventListener("click", async () => {
  const button = element("load-apps");
  button.disabled = true;
  try {
    const data = await request("/api/apps");
    const choices = element("installed-apps");
    choices.textContent = "";
    for (const name of data.apps || []) {
      const option = document.createElement("option");
      option.value = name;
      choices.appendChild(option);
    }
    message(data.apps.length ? data.apps.length + " installed apps available. Type to filter." : "No installed apps returned.");
    element("app").focus();
  } catch (error) {
    message(error.message, true);
  } finally {
    button.disabled = false;
  }
});

function renderAccess(paused) {
  element("scan-open").disabled = capabilities.apps === false;
  element("load-apps").disabled = capabilities.apps === false;
  element("launch-app").disabled = capabilities.launch === false || Boolean(paused);
  element("lock").disabled = capabilities.lock === false || Boolean(paused);
  for (const control of document.querySelectorAll("[data-capability]")) {
    if (control.dataset.capability) control.disabled = capabilities[control.dataset.capability] === false || Boolean(paused);
  }
  if (!capabilities.apps) {
    element("open-apps").textContent = "";
    delete element("open-apps").dataset.snapshot;
    element("open-apps-status").textContent = "App discovery needs Read Apps permission on the desktop.";
  }
  updateWindowButtons(paused);
}

function updateWindowButtons(paused = element("pause").dataset.command === "resume") {
  for (const control of document.querySelectorAll("[data-window]")) {
    if (control.dataset.window) {
      control.disabled = updatingWindow || !capabilities.windows || !element("open-apps").value || paused;
    }
  }
}

async function loadRunningApps(showError = false) {
  if (!token || scanningApps || !capabilities.apps) return;
  scanningApps = true;
  const activeToken = token;
  const choice = element("open-apps");
  try {
    const { apps } = await request("/api/windows", { key: activeToken });
    if (activeToken !== token || !capabilities.apps) return;
    const snapshot = JSON.stringify(apps);
    if (snapshot !== choice.dataset.snapshot) {
      const selected = choice.value;
      choice.textContent = "";
      for (const app of apps) {
        const option = document.createElement("option");
        option.value = app.id;
        option.textContent = app.name + " · " + app.windows + (app.windows === 1 ? " window" : " windows");
        choice.appendChild(option);
      }
      if (apps.some(app => app.id === selected)) choice.value = selected;
      choice.dataset.snapshot = snapshot;
    }
    const status = apps.length ? apps.length + " open apps" : "No visible apps found.";
    element("open-apps-status").textContent = status + (capabilities.windows ? "" : " Enable Window Control on the desktop to manage apps.");
  } catch (error) {
    if (activeToken !== token) return;
    element("open-apps-status").textContent = "Open apps could not be refreshed.";
    if (showError) message(error.message, true);
  } finally {
    scanningApps = false;
    updateWindowButtons();
  }
}

async function requestWindow(action) {
  const id = element("open-apps").value;
  if (!id || !capabilities.windows || updatingWindow) return;
  if (action === "close" && !confirm("Ask this app to close its windows? Check your PC for any save prompts.")) return;
  updatingWindow = true;
  updateWindowButtons();
  try {
    const result = await request("/api/windows", { method: "POST", body: { id, action, confirmed: action === "close" } });
    message(result.result);
    setTimeout(() => loadRunningApps(), 900);
  } catch (error) {
    message(error.message, true);
  } finally {
    updatingWindow = false;
    updateWindowButtons();
  }
}

element("scan-open").addEventListener("click", () => loadRunningApps(true));
element("open-apps").addEventListener("change", () => updateWindowButtons());
for (const control of document.querySelectorAll("[data-window]")) {
  if (control.dataset.window) control.addEventListener("click", () => requestWindow(control.dataset.window));
}

function renderWeather(weather) {
  element("weather-panel").hidden = !weather;
  if (!weather) return;
  element("weather-current").textContent = weather.city + " · " + Math.round(weather.temperature) + " °C · " + weather.condition;
  const details = [weather.provider];
  if (typeof weather.feels_like === "number") details.push("Feels like " + Math.round(weather.feels_like) + " °C");
  if (typeof weather.humidity === "number") details.push("Humidity " + Math.round(weather.humidity) + "%");
  if (typeof weather.wind_kmh === "number") details.push("Wind " + Math.round(weather.wind_kmh) + " km/h");
  if (weather.aqi) details.push("US EPA air-quality category " + weather.aqi + "/6");
  if (typeof weather.pm25 === "number") details.push("PM₂.₅ " + weather.pm25 + " µg/m³");
  if (weather.stale) details.push("Last available report");
  element("weather-details").textContent = details.join(" · ");
  const points = weather.hours || [];
  const chart = element("weather-chart");
  chart.toggleAttribute("hidden", points.length < 2);
  if (points.length < 2) {
    element("weather-range").textContent = "Hourly forecast unavailable.";
    return;
  }
  const low = Math.min(...points.map(point => point.temp));
  const high = Math.max(...points.map(point => point.temp));
  const range = Math.max(1, high - low);
  const path = points.map((point, i) => (i ? "L" : "M") + (8 + i / (points.length - 1) * 344) + " "
    + (90 - (point.temp - low) / range * 80));
  element("weather-line").setAttribute("d", path.join(" "));
  element("weather-range").textContent = points[0].time + "–" + points[points.length - 1].time + " local time · "
    + Math.round(low) + "° to " + Math.round(high) + " °C";
}

async function downloadFile(file, button) {
  button.disabled = true;
  try {
    const data = await request("/api/files/download?path=" + encodeURIComponent(file.path), { binary: true });
    const url = URL.createObjectURL(data);
    const link = document.createElement("a");
    link.href = url;
    link.download = file.name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 15_000);
    message("Download requested.");
  } catch (error) {
    message(error.message, true);
  } finally {
    button.disabled = false;
  }
}

async function browseFiles(path = "") {
  try {
    const data = await request("/api/files?path=" + encodeURIComponent(path));
    const list = element("file-list");
    const up = element("file-up");
    element("shared-folder").textContent = data.folder;
    up.hidden = data.parent === null;
    up.dataset.path = data.parent || "";
    list.textContent = "";
    for (const file of data.entries) {
      const row = document.createElement("li");
      const name = document.createElement("span");
      name.textContent = file.name;
      row.appendChild(name);
      const action = document.createElement("button");
      action.type = "button";
      action.textContent = file.kind === "folder" ? "Open" : file.download ? "Download" : "Too large";
      action.disabled = file.kind === "file" && !file.download;
      action.addEventListener("click", () => file.kind === "folder" ? browseFiles(file.path) : downloadFile(file, action));
      row.appendChild(action);
      list.appendChild(row);
    }
    if (data.limited || !data.entries.length) {
      const row = document.createElement("li");
      row.textContent = data.limited ? "Showing up to 250 entries." : "This folder is empty.";
      list.appendChild(row);
    }
    message("");
  } catch (error) {
    message(error.message, true);
  }
}

element("browse-files").addEventListener("click", () => browseFiles());
element("file-up").addEventListener("click", () => browseFiles(element("file-up").dataset.path));
for (const button of document.querySelectorAll("[data-command]")) {
  button.addEventListener("click", () => command(button.dataset.command));
}
element("disconnect").addEventListener("click", async () => {
  try {
    await request("/api/disconnect", { method: "POST" });
    forget();
    message("This device was disconnected.");
  } catch (error) {
    message(error.message, true);
  }
});

const invite = new URLSearchParams(location.hash.slice(1)).get("pair");
if (invite) {
  forget();
  try { history.replaceState({}, "", location.pathname); } catch {}
  element("key").value = invite;
  message("Connecting to JARVIS…");
  pairDevice();
} else if (token) {
  state("waiting", "Checking session…");
  status();
}
setInterval(updateCountdown, 1000);
setInterval(() => { if (!document.hidden) status(); }, 12000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) status(); });
