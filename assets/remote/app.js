"use strict";
const $ = id => document.getElementById(id);
const storageKey = "jarvis_peer_2";
let token = "";
try { token = localStorage.getItem(storageKey) || ""; } catch {}
const invite = new URLSearchParams(location.hash.slice(1)).get("pair");
if (invite) history.replaceState({}, "", location.pathname);

function connected(value) {
  $("login").hidden = value;
  $("panel").hidden = !value;
}
function forget() {
  token = "";
  try { localStorage.removeItem(storageKey); } catch {}
  connected(false);
}
async function request(path, {method = "GET", body, key = token} = {}) {
  const response = await fetch(path, {
    method,
    headers: {Authorization: "Bearer " + key, "Content-Type": "application/json"},
    body: body ? JSON.stringify(body) : undefined
  });
  const data = await response.json();
  if (!response.ok) {
    if (response.status === 401) forget();
    throw new Error(data.error || "Could not reach the companion.");
  }
  return data;
}
async function pair(key) {
  if (!key) return;
  try {
    const data = await request("/api/pair", {method: "POST", key, body: {label: $("name").value}});
    token = data.token;
    $("key").value = "";
    try { localStorage.setItem(storageKey, token); } catch {}
    connected(true);
    await status(true);
  } catch (error) { $("output").textContent = error.message; }
}
async function status(show) {
  if (!token) return;
  try {
    const data = await request("/api/status");
    $("devices").textContent = data.devices.online + " online · " + data.devices.paired + " paired";
    if (show) $("output").textContent = Object.entries(data.status).map(([k,v]) => k + ": " + v).join("\n");
  } catch (error) { $("output").textContent = error.message; }
}
async function command(text) {
  try {
    const data = await request("/api/command", {method: "POST", body: {command: text}});
    $("output").textContent = data.result || "Action received.";
  } catch (error) { $("output").textContent = error.message; }
}
$("pair").addEventListener("click", () => pair($("key").value.trim()));
$("key").addEventListener("keydown", event => { if (event.key === "Enter") $("pair").click(); });
$("status").addEventListener("click", () => status(true));
$("lock").addEventListener("click", () => { if (confirm("Lock the desktop now?")) command("lock screen"); });
$("launch").addEventListener("click", () => { if ($("app").value.trim()) command("launch " + $("app").value.trim()); });
for (const button of document.querySelectorAll("[data-command]")) {
  button.addEventListener("click", () => command(button.dataset.command));
}
$("disconnect").addEventListener("click", async () => {
  try { await request("/api/disconnect", {method: "POST"}); }
  catch (error) { $("output").textContent = error.message; return; }
  forget();
  $("output").textContent = "This device was disconnected.";
});
if (invite) {
  pair(invite);
} else if (token) {
  connected(true);
  status(true);
}
setInterval(() => status(false), 15000);
