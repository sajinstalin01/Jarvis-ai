"""Select and verify companion network addresses without changing the firewall or VPN."""
from dataclasses import dataclass
from ipaddress import ip_address, ip_interface, ip_network
import json
import os
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

_VPN_V4 = ip_network("100.64.0.0/10")
_LOCAL_V4 = tuple(map(ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


@dataclass(frozen=True)
class PrivateVpn:
    address: str = ""
    https_origin: str = ""


def private_vpn_ipv4(value):
    try:
        addr = ip_address(value)
    except ValueError:
        return ""
    return str(addr) if addr.version == 4 and addr in _VPN_V4 else ""


def discover_private_vpn(port):
    program = shutil.which("tailscale")
    if os.name == "nt":
        installed = Path(os.getenv("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe"
        program = str(installed) if installed.is_file() else program
    if not program:
        return PrivateVpn()

    def read_json(*args):
        try:
            response = subprocess.run([program, *args], capture_output=True, timeout=2.0, check=True,
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            data = json.loads(response.stdout) if len(response.stdout) <= 2_000_000 else {}
            return data if isinstance(data, dict) else {}
        except (OSError, subprocess.SubprocessError, ValueError):
            return {}

    status = read_json("status", "--json")
    if status.get("BackendState") != "Running":
        return PrivateVpn()
    own = status.get("Self") or {}
    addresses = own.get("TailscaleIPs") or status.get("TailscaleIPs") or ()
    address = next((addr for addr in map(private_vpn_ipv4, addresses) if addr), "")
    serve = read_json("serve", "status", "--json")
    return PrivateVpn(address, private_serve_origin(serve, own.get("DNSName"), port))


def private_serve_origin(data, dns_name, port):
    from jarvis_remote import relay_origin

    name = str(dns_name or "").strip().rstrip(".").lower()
    if not name.endswith(".ts.net"):
        return ""
    for authority, config in (data.get("Web") or {}).items():
        try:
            server = urlsplit("https://" + authority)
            peer_port = server.port
        except ValueError:
            continue
        forwarding = (data.get("TCP") or {}).get(str(peer_port), {})
        if server.hostname != name or not forwarding.get("HTTPS"):
            continue
        if (data.get("AllowFunnel") or {}).get(authority):
            continue
        root = (config.get("Handlers") or {}).get("/", {})
        target = str(root.get("Proxy") or "").rstrip("/")
        if target == f"http://127.0.0.1:{port}":
            return relay_origin("https://" + authority)
    return ""


def lan_ipv4():
    """Choose the OS default route without sending a packet."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as connection:
        connection.connect(("192.0.2.1", 80))
        return connection.getsockname()[0]


def local_interface(value):
    try:
        interface = ip_interface(value)
    except ValueError:
        return None
    return interface if interface.version == 4 and any(interface.network.subnet_of(net) for net in _LOCAL_V4) else None


def discover_local_network(preferred=""):
    """Select an active private IPv4 adapter for same-network pairing."""
    import psutil

    try:
        adapters = psutil.net_if_stats()
        addresses = psutil.net_if_addrs()
    except (OSError, psutil.Error):
        return None
    try:
        default = lan_ipv4()
    except OSError:
        default = ""
    choices = []
    for name, entries in addresses.items():
        if name not in adapters or not adapters[name].isup:
            continue
        virtual = any(part in name.casefold() for part in ("virtual", "vmware", "vethernet", "docker", "loopback",
                                                            "tailscale", "tap-", "tunnel", "bluetooth"))
        for entry in entries:
            if entry.family != socket.AF_INET or not entry.netmask:
                continue
            interface = local_interface(f"{entry.address}/{entry.netmask}")
            if not interface or interface.network.prefixlen > 30:
                continue
            if preferred and entry.address == preferred:
                return interface
            if not preferred and not virtual:
                choices.append((entry.address != default, name, interface))
    return min(choices, default=(False, "", None))[2]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def probe_companion(base, expected):
    """Check the chosen URL without sending the pairing or device token."""
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(base + "api/connection", timeout=4) as response:
            result = json.loads(response.read(1024))
        if isinstance(result, dict) and result.get("instance") == expected:
            return "URL verified from this PC. Open the same URL on a phone connected to the approved network."
        return "That address reached a different service. Check the relay target and port."
    except HTTPError as exc:
        code = exc.code
        exc.close()
        return f"URL returned HTTP {code}. Verify the relay target, port, and its access policy."
    except (OSError, ValueError, TypeError) as exc:
        reason = exc.reason if isinstance(exc, URLError) else exc
        if isinstance(reason, ssl.SSLCertVerificationError):
            return "The certificate is untrusted or does not match this URL. Use the certificate hostname or a private VPN address."
        if isinstance(reason, ConnectionRefusedError):
            return "Connection refused. Start the relay or check the port, firewall profile, and VPN connection."
        return "Could not verify this URL from the PC. Check the address, port, and private network."
