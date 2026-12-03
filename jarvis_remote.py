"""Short-lived, authenticated remote companion for the JARVIS desktop."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import ssl
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

SESSION_SECONDS = 600
ACTIVE_SECONDS = 45
MAX_DEVICES = 32
ASSETS = Path(__file__).resolve().parent / "assets" / "remote"
PAGES = {"/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"),
         "/app.js": ("app.js", "text/javascript"), "/styles.css": ("styles.css", "text/css")}
IMAGES = {"/hologram-globe.svg": ASSETS.parent / "hologram-globe.svg",
          "/hologram-helmet.svg": ASSETS.parent / "hologram-helmet.svg"}


def relay_origin(value):
    """Validate an HTTPS origin selected by the desktop owner."""
    try:
        url = urlsplit(str(value or "").strip())
        port = url.port
    except ValueError:
        return ""
    host = url.hostname or ""
    if (url.scheme != "https" or url.username or url.password or not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", host)
            or url.path not in {"", "/"} or url.query or url.fragment or port == 0):
        return ""
    return f"https://{host}{':' + str(port) if port and port != 443 else ''}/"

_DESKTOP_COMMANDS = {
    "dashboard", "briefing", "mute assistant", "unmute assistant", "pause", "resume",
    "stop", "pause speech", "resume speech", "stop speech",
}


@dataclass
class _Device:
    label: str
    platform: str
    address: str
    last_seen: float


def _platform(agent):
    for name in ("Android", "iPhone", "iPad", "Windows", "Macintosh", "Linux", "ChromeOS"):
        marker = "CrOS" if name == "ChromeOS" else name
        if marker in agent:
            return "macOS" if name == "Macintosh" else name
    return "Browser"


def _digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def remote_command(value):
    if not isinstance(value, str) or len(value) > 160:
        raise ValueError("Invalid command.")
    command = value.strip().casefold()
    if command in {"status", "pc status"}:
        return "pc status"
    if command in {"lock", "lock screen", "pc lock"}:
        return "pc lock"
    if command in _DESKTOP_COMMANDS:
        return command
    launch = re.fullmatch(r"(?:launch|open app)\s+([\w .+'()-]{1,80})", command)
    if launch:
        return "launch " + launch[1]
    raise ValueError("Choose a supported companion action.")


class JarvisRemoteServer:
    def __init__(self, command_handler, status_handler):
        self.command_handler = command_handler
        self.status_handler = status_handler
        self.server = None
        self.thread = None
        self.token = None
        self.token_expires_at = 0.0
        self.host = "127.0.0.1"
        self.port = 8765
        self.scheme = "http"
        self._lock = threading.Lock()
        self._expiry_timer = None
        self._devices = {}

    @property
    def running(self) -> bool:
        return self.server is not None

    def devices(self):
        now = time.monotonic()
        with self._lock:
            rows = sorted(self._devices.values(), key=lambda peer: peer.last_seen, reverse=True)
            return [{"label": peer.label, "platform": peer.platform, "address": peer.address,
                     "online": now - peer.last_seen <= ACTIVE_SECONDS} for peer in rows]

    def _authenticate(self, supplied, *, pairing=False):
        if not supplied or len(supplied) > 128 or not supplied.isascii():
            return False
        with self._lock:
            if not self.token or time.time() >= self.token_expires_at:
                return False
            if hmac.compare_digest(supplied, self.token):
                return True
            if pairing:
                return False
            device = self._devices.get(_digest(supplied))
            if device:
                device.last_seen = time.monotonic()
            return device is not None

    def _pair(self, pairing_key, address, agent, label):
        if not self._authenticate(pairing_key, pairing=True):
            return None
        platform = _platform(agent)
        name = " ".join(label.split())[:60] if isinstance(label, str) else ""
        name = "".join(char for char in name if char.isprintable())
        with self._lock:
            if not self.token or not hmac.compare_digest(pairing_key, self.token) or time.time() >= self.token_expires_at:
                return None
            if len(self._devices) >= MAX_DEVICES:
                raise ValueError("Device list is full. Start a new pairing session on the desktop.")
            token = secrets.token_urlsafe(32)
            self._devices[_digest(token)] = _Device(name or platform, platform, address, time.monotonic())
            return token

    def rotate(self):
        """Replace the pairing code and disconnect any paired browsers."""
        with self._lock:
            if not self.running or time.time() >= self.token_expires_at:
                return None
            self.token = secrets.token_urlsafe(32)
            self._devices.clear()
            return self.token

    def start(self, allow_lan=False, port=8765, certfile=None, keyfile=None, *, proxied=False):
        with self._lock:
            if self.server is not None:
                return self.token
            self.host = "0.0.0.0" if allow_lan else "127.0.0.1"
            self.port = int(port)
            if not 1024 <= self.port <= 65535:
                raise ValueError("Remote-control port must be between 1024 and 65535.")
            tls_context = None
            if allow_lan:
                if not (certfile and keyfile):
                    raise ValueError("LAN access requires a trusted TLS certificate and private key.")
                tls_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                tls_context.minimum_version = ssl.TLSVersion.TLSv1_2
                tls_context.load_cert_chain(certfile=certfile, keyfile=keyfile)
            owner = self

            class Handler(BaseHTTPRequestHandler):
                server_version = "JarvisRemote/2.0"
                sys_version = ""
                timeout = 5

                def log_message(self, fmt, *args):
                    return

                def _write(self, status, body, content_type):
                    self.send_response(status)
                    self.send_header("Content-Type", content_type + "; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Referrer-Policy", "no-referrer")
                    self.send_header("Content-Security-Policy",
                                     "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self'; "
                                     "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
                    self.end_headers()
                    self.wfile.write(body)

                def _send(self, status, payload):
                    self._write(status, json.dumps(payload).encode("utf-8"), "application/json")

                def _bearer(self):
                    value = self.headers.get("Authorization", "")
                    return value[7:] if value.startswith("Bearer ") else ""

                def _reject(self):
                    self._send(401, {"ok": False, "error": "Pair with JARVIS to continue."})

                def do_GET(self):
                    if self.path in PAGES:
                        name, mime = PAGES[self.path]
                        try:
                            body = (ASSETS / name).read_bytes()
                        except OSError:
                            self._send(503, {"ok": False, "error": "Companion assets unavailable."})
                            return
                        self._write(200, body, mime)
                    elif self.path in IMAGES:
                        try:
                            self._write(200, IMAGES[self.path].read_bytes(), "image/svg+xml")
                        except OSError:
                            self._send(404, {"ok": False, "error": "Image unavailable."})
                    elif self.path == "/api/status":
                        if not owner._authenticate(self._bearer()):
                            self._reject()
                            return
                        devices = owner.devices()
                        self._send(200, {"ok": True, "status": owner.status_handler(),
                                         "expires_at": owner.token_expires_at, "server_time": time.time(),
                                         "devices": {"paired": len(devices),
                                                     "online": sum(row["online"] for row in devices)}})
                    else:
                        self._send(404, {"ok": False, "error": "Not found."})

                def _payload(self):
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 2048 or self.headers.get_content_type() != "application/json":
                        raise ValueError("Expected a small JSON request.")
                    body = json.loads(self.rfile.read(length))
                    if not isinstance(body, dict):
                        raise ValueError("Expected a JSON object.")
                    return body

                def do_POST(self):
                    if self.path not in {"/api/pair", "/api/command", "/api/disconnect"}:
                        self._send(404, {"ok": False, "error": "Not found."})
                        return
                    token = self._bearer()
                    try:
                        if self.path == "/api/pair":
                            if not owner._authenticate(token, pairing=True):
                                self._reject()
                                return
                            address = "HTTPS relay" if proxied and self.client_address[0] == "127.0.0.1" else self.client_address[0]
                            device = owner._pair(token, address, self.headers.get("User-Agent", ""),
                                                 self._payload().get("label"))
                            if not device:
                                self._reject()
                                return
                            self._send(201, {"ok": True, "token": device})
                            return
                        if not owner._authenticate(token):
                            self._reject()
                            return
                        if self.path == "/api/disconnect":
                            with owner._lock:
                                owner._devices.pop(_digest(token), None)
                            self._send(200, {"ok": True})
                            return
                        selected = remote_command(self._payload().get("command"))
                        result = (json.dumps(owner.status_handler(), ensure_ascii=False) if selected == "pc status"
                                  else owner.command_handler(selected))
                        self._send(200, {"ok": True, "result": result})
                    except (ValueError, TypeError):
                        self._send(400, {"ok": False, "error": "Request could not be processed."})
                    except OSError:
                        return
                    except Exception:
                        self._send(500, {"ok": False, "error": "Command failed."})

                def do_PUT(self):
                    self._send(405, {"ok": False, "error": "Method not allowed."})

                do_DELETE = do_PUT

            server = ThreadingHTTPServer((self.host, self.port), Handler)
            try:
                if tls_context:
                    server.socket = tls_context.wrap_socket(server.socket, server_side=True,
                                                            do_handshake_on_connect=False)
                server.daemon_threads = True
                self.server = server
                self.scheme = "https" if allow_lan else "http"
                self.token = secrets.token_urlsafe(32)
                self.token_expires_at = time.time() + SESSION_SECONDS
                self.thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .15},
                                               name="JarvisRemoteAPI", daemon=True)
                self.thread.start()
                self._expiry_timer = threading.Timer(SESSION_SECONDS, self.stop, args=(server,))
                self._expiry_timer.daemon = True
                self._expiry_timer.start()
                return self.token
            except Exception:
                server.server_close()
                self.server = None
                self.token = None
                self.token_expires_at = 0.0
                raise

    def stop(self, expected_server=None):
        with self._lock:
            if expected_server is not None and self.server is not expected_server:
                return
            server, self.server = self.server, None
            self.token = None
            self.token_expires_at = 0.0
            self.thread = None
            self._devices.clear()
            timer, self._expiry_timer = self._expiry_timer, None
            if timer:
                timer.cancel()
        if server is not None:
            server.shutdown()
            server.server_close()
