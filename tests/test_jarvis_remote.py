import json
import socket
import tempfile
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from jarvis_remote import JarvisRemoteServer, _LocalNetworkServer, relay_origin
from remote_network import local_interface, private_serve_origin, private_vpn_ipv4, probe_companion


class JarvisRemoteTests(unittest.TestCase):
    def setUp(self):
        self.commands = []
        self.remote = JarvisRemoteServer(
            lambda command: self.commands.append(command) or "accepted",
            lambda: {"cpu": 10, "host": "test"},
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.token = self.remote.start(port=port)
        self.port = self.remote.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.remote.stop()

    def request(self, path, method="GET", token=None, body=None):
        data = json.dumps(body).encode() if body is not None else None
        headers = {}
        if token:
            headers["Authorization"] = "Bearer " + token
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urlopen(req, timeout=3) as response:
                return response.status, json.loads(response.read().decode())
        except HTTPError as exc:
            return exc.code, json.loads(exc.read().decode())

    def test_requires_token(self):
        status, _ = self.request("/api/status")
        self.assertEqual(status, 401)

    def test_running_app_actions_require_pairing_and_close_confirmation(self):
        calls = []
        identifier = "123.1780000000000"
        self.remote.running_apps = lambda: [{"id": identifier, "name": "Example", "windows": 1}]
        self.remote.window_action = lambda app, action, *, confirmed: (True, calls.append((app, action, confirmed)) or "Requested")
        self.assertEqual(self.request("/api/windows")[0], 401)
        _, pair = self.request("/api/pair", "POST", self.token, {"label": "Phone"})
        peer = pair["token"]
        status, data = self.request("/api/windows", token=peer)
        self.assertEqual(status, 200)
        self.assertEqual(data["apps"][0]["id"], identifier)
        for app, action, flag in ((identifier, "close", False), ("fake", "focus", True), (identifier, "kill", True)):
            with self.subTest(action=action):
                self.assertEqual(self.request("/api/windows", "POST", peer,
                                              {"id": app, "action": action, "confirmed": flag})[0], 400)
        self.assertEqual(calls, [])
        self.assertEqual(self.request("/api/windows", "POST", peer,
                                      {"id": identifier, "action": "close", "confirmed": True})[0], 200)
        self.assertEqual(calls, [(identifier, "close", True)])
        self.remote.window_action = lambda *_args, **_kwargs: (False, "This app is no longer open.")
        self.assertEqual(self.request("/api/windows", "POST", peer, {"id": identifier, "action": "focus"})[0], 409)

    def test_phone_hud_assets_and_session_deadline(self):
        with urlopen(self.base + "/", timeout=3) as response:
            self.assertIn(b"Phone Companion", response.read())
            self.assertIn("img-src 'self'", response.headers["Content-Security-Policy"])
        with urlopen(self.base + "/hologram-globe.svg", timeout=3) as response:
            self.assertEqual(response.headers.get_content_type(), "image/svg+xml")
        _, payload = self.request("/api/status", token=self.token)
        self.assertGreater(payload["expires_at"], payload["server_time"])

    def test_relay_config_only_accepts_clean_https_origin(self):
        self.assertEqual(relay_origin("https://PC.example.ts.net:443/"), "https://pc.example.ts.net/")
        for invalid in ("http://example.org", "https://name@example.org", "https://example.org/path",
                        "https://example.org/?key=value", "https://example.org/#fragment"):
            with self.subTest(invalid=invalid):
                self.assertEqual(relay_origin(invalid), "")

    def test_private_route_check_matches_this_session_without_a_key(self):
        self.assertIn("verified", probe_companion(self.base + "/", self.remote.probe_id))
        self.assertIn("different service", probe_companion(self.base + "/", "another instance"))

    def test_direct_local_network_accepts_only_the_private_subnet(self):
        from types import SimpleNamespace

        interface = local_interface("192.168.50.8/24")
        server = SimpleNamespace(network=interface.network)
        self.assertTrue(_LocalNetworkServer.verify_request(server, None, ("192.168.50.12", 1024)))
        self.assertFalse(_LocalNetworkServer.verify_request(server, None, ("192.168.51.12", 1024)))
        for unsafe in ("127.0.0.1/8", "8.8.8.8/24", "100.101.2.3/24", "192.168.51.12/0", "fe80::2/64"):
            self.assertIsNone(local_interface(unsafe))
            with self.assertRaises(ValueError):
                JarvisRemoteServer(lambda _: None, dict).start(local_network=unsafe)

    def test_private_vpn_discovery_excludes_public_funnel_and_wrong_ports(self):
        host = "desktop.example.ts.net"
        service = {
            "Web": {f"{host}:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8765"}}}},
            "TCP": {"443": {"HTTPS": True}},
        }
        self.assertEqual(private_serve_origin(service, host + ".", 8765), "https://" + host + "/")
        self.assertEqual(private_serve_origin(service, host, 9999), "")
        self.assertEqual(private_serve_origin({**service, "AllowFunnel": {f"{host}:443": True}}, host, 8765), "")
        self.assertEqual(private_vpn_ipv4("100.101.2.3"), "100.101.2.3")
        self.assertEqual(private_vpn_ipv4("192.168.0.10"), "")

    def test_remote_files_require_paired_device_and_local_folder_selection(self):
        _, paired = self.request("/api/pair", "POST", self.token, {"label": "Phone"})
        peer = paired["token"]
        self.assertEqual(self.request("/api/files", token=peer)[0], 403)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shared = root / "Shared"
            shared.mkdir()
            (shared / "notes.txt").write_bytes(b"phone copy")
            (root / "private.txt").write_text("private")
            self.remote.share_folder(shared)
            self.assertEqual(self.request("/api/files", token=self.token)[0], 403)
            self.assertEqual(self.request("/api/files?path=..", token=peer)[0], 404)
            status, listing = self.request("/api/files", token=peer)
            self.assertEqual(status, 200)
            self.assertEqual([row["name"] for row in listing["entries"]], ["notes.txt"])
            request = Request(self.base + "/api/files/download?path=notes.txt",
                              headers={"Authorization": "Bearer " + peer})
            with urlopen(request, timeout=3) as response:
                self.assertIn("attachment", response.headers["Content-Disposition"])
                self.assertEqual(response.read(), b"phone copy")
            self.remote.share_folder()
            self.assertEqual(self.request("/api/files", token=peer)[0], 403)

    def test_status_with_token(self):
        status, payload = self.request("/api/status", token=self.token)
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])

    def test_rejects_arbitrary_shell(self):
        status, payload = self.request(
            "/api/command", "POST", self.token, {"command": "run whoami"}
        )
        self.assertEqual(status, 400)
        self.assertEqual(self.commands, [])

    def test_launch_is_forwarded_to_allowlisted_handler(self):
        status, payload = self.request(
            "/api/command", "POST", self.token, {"command": "launch notepad"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.commands, ["launch notepad"])

    def test_pair_devices_count_and_rotation_revokes_old_tokens(self):
        peers = []
        for label in ("Mobile", "Tablet"):
            status, result = self.request("/api/pair", "POST", self.token, {"label": label})
            self.assertEqual(status, 201)
            peers.append(result["token"])
        peer_a, peer_b = peers
        self.assertNotEqual(peer_a, peer_b)
        _, status = self.request("/api/status", token=peer_a)
        self.assertEqual(status["devices"], {"paired": 2, "online": 2})
        self.assertEqual({row["label"] for row in self.remote.devices()}, {"Mobile", "Tablet"})
        status, _ = self.request("/api/command", "POST", peer_b, {"command": "pause"})
        self.assertEqual(status, 200)
        self.assertEqual(self.commands, ["pause"])
        self.request("/api/disconnect", "POST", peer_b)
        self.assertEqual(len(self.remote.devices()), 1)
        new_master = self.remote.rotate()
        self.assertNotEqual(new_master, self.token)
        self.assertEqual(self.remote.devices(), [])
        self.assertEqual(self.request("/api/status", token=peer_a)[0], 401)
        self.assertEqual(self.request("/api/pair", "POST", self.token, {})[0], 401)


if __name__ == "__main__":
    unittest.main()
