"use strict";

const element = id => document.getElementById(id);
const storageKey = "jarvis_companion_session";
let token = "";
let expiry = 0;
let polling = false;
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
  try { sessionStorage.removeItem(storageKey); } catch {}
  showPairing();
  state("idle", "Awaiting pairing");
}

async function request(path, { method = "GET", body, key = token } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8500);
  try {
    const response = await fetch(path, {
      method,
      headers: { Authorization: "Bearer " + key, "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
      cache: "no-store",
      signal: controller.signal
    });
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
    clearTimeout(timer);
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
    const pause = element("pause");
    const mute = element("mute");
    pause.dataset.command = desktop.commands_paused ? "resume" : "pause";
    pause.textContent = desktop.commands_paused ? "Resume commands" : "Pause commands";
    mute.dataset.command = desktop.mic_muted ? "unmute assistant" : "mute assistant";
    mute.textContent = desktop.mic_muted ? "Unmute mic" : "Mute mic";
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

element("pair-form").addEventListener("submit", async event => {
  event.preventDefault();
  const key = element("key").value.trim();
  if (!key) return;
  const submit = element("pair");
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
  history.replaceState({}, "", location.pathname);
  element("key").value = invite;
  message("Pairing key loaded. Name this phone if you want, then tap Pair this device.");
} else if (token) {
  state("waiting", "Checking session…");
  status();
}
setInterval(updateCountdown, 1000);
setInterval(() => { if (!document.hidden) status(); }, 12000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) status(); });
