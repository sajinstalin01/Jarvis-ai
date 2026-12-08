"""Short-lived, authenticated remote companion for the JARVIS desktop."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from remote_files import SharedFolder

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
    "pc volume up", "pc volume down", "pc volume mute",
}
_WINDOW_ACTIONS = {"focus", "minimize", "maximize", "restore", "close"}


@dataclass
class _Device:
    label: str
    platform: str
    address: str
    last_seen: float


class _BoundedHTTPServer(ThreadingHTTPServer):
    """Limit concurrent connection workers without changing companion routes."""
    def __init__(self, *args, **kwargs):
        self._slots = threading.BoundedSemaphore(24)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


class _DualStackServer(_BoundedHTTPServer):
    address_family = socket.AF_INET6

    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()


class _LocalNetworkServer(_BoundedHTTPServer):
    def __init__(self, interface, port, handler):
        self.network = interface.network
        super().__init__((str(interface.ip), port), handler)

    def verify_request(self, request, client_address):
        return ip_address(client_address[0]) in self.network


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
    launch = re.fullmatch(r"(?:launch|open app)\s+([\w .+'(),&-]{1,80})", command)
    if launch:
        return "launch " + launch[1]
    raise ValueError("Choose a supported companion action.")


class JarvisRemoteServer:
    def __init__(self, command_handler, status_handler, *, app_catalog=None, running_apps=None, window_action=None):
        self.command_handler = command_handler
        self.status_handler = status_handler
        self.app_catalog = app_catalog
        self.running_apps = running_apps
        self.window_action = window_action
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
        self._proxied = False
        self.local_direct = False
        self.probe_id = ""
        self._files = None

    def share_folder(self, path=None):
        share = SharedFolder.select(path) if path else None
        with self._lock:
            if not self.running:
                raise ValueError("Start a phone session before sharing a folder.")
            if self.local_direct and share:
                raise ValueError("File sharing needs HTTPS or a private VPN.")
            self._files = share
        return share.root.name if share else ""

    def shared_folder_name(self):
        with self._lock:
            return self._files.root.name if self._files else ""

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
                return pairing or (self.host == "127.0.0.1" and not self._proxied)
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

    def start(self, allow_lan=False, port=8765, certfile=None, keyfile=None, *, proxied=False, vpn_address="",
              local_network=None):
        with self._lock:
            if self.server is not None:
                return self.token
            if vpn_address:
                from remote_network import private_vpn_ipv4
                if allow_lan or proxied or local_network or not private_vpn_ipv4(vpn_address):
                    raise ValueError("Choose a single validated private VPN address.")
            if local_network:
                from remote_network import local_interface
                local_network = local_interface(str(local_network))
                if not local_network or allow_lan or proxied:
                    raise ValueError("Direct local pairing needs an IPv4 address on a private subnet.")
            self.host = "0.0.0.0" if allow_lan else vpn_address or (str(local_network.ip) if local_network else "127.0.0.1")
            self.port = int(port)
            if (self.port == 0 and proxied) or (self.port and not 1024 <= self.port <= 65535):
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

                def parse_request(self):
                    if not super().parse_request():
                        return False
                    if local_network:
                        host, port = self.server.server_address
                        if self.headers.get("Host") != f"{host}:{port}":
                            self._send(400, {"ok": False, "error": "Open the private address shown by JARVIS."})
                            return False
                    return True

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
                    try:
                        address = urlsplit(self.path)
                    except ValueError:
                        self._send(400, {"ok": False, "error": "Invalid request."})
                        return
                    route = address.path
                    if route in PAGES:
                        name, mime = PAGES[route]
                        try:
                            body = (ASSETS / name).read_bytes()
                        except OSError:
                            self._send(503, {"ok": False, "error": "Companion assets unavailable."})
                            return
                        self._write(200, body, mime)
                    elif route in IMAGES:
                        try:
                            self._write(200, IMAGES[route].read_bytes(), "image/svg+xml")
                        except OSError:
                            self._send(404, {"ok": False, "error": "Image unavailable."})
                    elif route == "/api/connection":
                        self._send(200, {"instance": owner.probe_id})
                    elif route == "/api/status":
                        if not owner._authenticate(self._bearer()):
                            self._reject()
                            return
                        devices = owner.devices()
                        self._send(200, {"ok": True, "status": owner.status_handler(),
                                         "expires_at": owner.token_expires_at, "server_time": time.time(),
                                         "shared_folder": owner.shared_folder_name(),
                                         "devices": {"paired": len(devices),
                                                     "online": sum(row["online"] for row in devices)}})
                    elif route in {"/api/files", "/api/files/download"}:
                        self._shared_files(route, address.query)
                    elif route in {"/api/apps", "/api/windows"}:
                        if not owner._authenticate(self._bearer()):
                            self._reject()
                            return
                        source = owner.running_apps if route == "/api/windows" else owner.app_catalog
                        try:
                            apps = source() if source else []
                        except PermissionError:
                            self._send(403, {"ok": False, "error": "App discovery is disabled on the desktop."})
                            return
                        except (OSError, RuntimeError):
                            self._send(503, {"ok": False, "error": "Installed apps could not be listed."})
                            return
                        self._send(200, {"ok": True, "apps": apps})
                    else:
                        self._send(404, {"ok": False, "error": "Not found."})

                def _shared_files(self, route, query):
                    device = self._bearer()
                    if not owner._authenticate(device):
                        self._reject()
                        return
                    if local_network:
                        self._send(403, {"ok": False, "error": "File sharing needs HTTPS or a private VPN."})
                        return
                    with owner._lock:
                        # A browser receives its own token through pairing before seeing files.
                        share = owner._files if _digest(device) in owner._devices else None
                    if not share:
                        self._send(403, {"ok": False, "error": "Share a folder from JARVIS on the PC first."})
                        return
                    try:
                        requested = parse_qs(query, max_num_fields=4).get("path", [""])[0]
                        if route == "/api/files":
                            listing = share.listing(requested)
                        else:
                            handle, filename, size = share.open_download(requested)
                    except (ValueError, OSError):
                        self._send(404, {"ok": False, "error": "The file or folder is unavailable in this share."})
                        return
                    if route == "/api/files":
                        with owner._lock:
                            changed = owner._files is not share
                        if changed or not owner._authenticate(device):
                            self._reject()
                            return
                        self._send(200, {"ok": True, **listing})
                        return
                    with handle:
                        self.send_response(200)
                        self.send_header("Content-Type", "application/octet-stream")
                        self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(filename, safe=""))
                        self.send_header("Content-Length", str(size))
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("X-Content-Type-Options", "nosniff")
                        self.end_headers()
                        remaining = size
                        try:
                            while remaining and owner._authenticate(device):
                                with owner._lock:
                                    if owner._files is not share:
                                        break
                                chunk = handle.read(min(65536, remaining))
                                if not chunk:
                                    break
                                self.wfile.write(chunk)
                                remaining -= len(chunk)
                        except OSError:
                            pass

                def _payload(self):
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 2048 or self.headers.get_content_type() != "application/json":
                        raise ValueError("Expected a small JSON request.")
                    body = json.loads(self.rfile.read(length))
                    if not isinstance(body, dict):
                        raise ValueError("Expected a JSON object.")
                    return body

                def do_POST(self):
                    if self.path not in {"/api/pair", "/api/command", "/api/disconnect", "/api/windows"}:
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
                        if self.path == "/api/windows":
                            payload = self._payload()
                            identifier, action = payload.get("id"), payload.get("action")
                            confirmed = payload.get("confirmed") is True
                            if (not isinstance(identifier, str) or not re.fullmatch(r"[0-9]{1,10}\.[0-9]{1,16}", identifier)
                                    or not isinstance(action, str) or action not in _WINDOW_ACTIONS
                                    or (action == "close" and not confirmed)):
                                raise ValueError("Invalid window action.")
                            if not owner.window_action:
                                self._send(503, {"ok": False, "error": "Window controls are unavailable."})
                                return
                            accepted, result = owner.window_action(identifier, action, confirmed=confirmed)
                            self._send(200 if accepted else 409, {"ok": accepted, "result": result, "error": "" if accepted else result})
                            return
                        selected = remote_command(self._payload().get("command"))
                        result = (json.dumps(owner.status_handler(), ensure_ascii=False) if selected == "pc status"
                                  else owner.command_handler(selected))
                        self._send(200, {"ok": True, "result": result})
                    except (ValueError, TypeError):
                        self._send(400, {"ok": False, "error": "Request could not be processed."})
                    except PermissionError:
                        self._send(403, {"ok": False, "error": "The desktop denied permission for this action."})
                    except OSError:
                        return
                    except Exception:
                        self._send(500, {"ok": False, "error": "Command failed."})

                def do_PUT(self):
                    self._send(405, {"ok": False, "error": "Method not allowed."})

                do_DELETE = do_PUT

            if local_network:
                server = _LocalNetworkServer(local_network, self.port, Handler)
            elif allow_lan and socket.has_dualstack_ipv6():
                try:
                    server = _DualStackServer(("::", self.port), Handler)
                except OSError:
                    server = _BoundedHTTPServer((self.host, self.port), Handler)
            else:
                server = _BoundedHTTPServer((self.host, self.port), Handler)
            try:
                if tls_context:
                    server.socket = tls_context.wrap_socket(server.socket, server_side=True,
                                                            do_handshake_on_connect=False)
                server.daemon_threads = True
                self.server = server
                self.port = server.server_address[1]
                self.scheme = "https" if allow_lan else "http"
                self._proxied = proxied
                self.local_direct = bool(local_network)
                self.probe_id = secrets.token_urlsafe(16)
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
            self._files = None
            self.local_direct = False
            self.probe_id = ""
            timer, self._expiry_timer = self._expiry_timer, None
            if timer:
                timer.cancel()
        if server is not None:
            server.shutdown()
            server.server_close()
