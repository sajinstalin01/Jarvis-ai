import json
import socket
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from jarvis_remote import JarvisRemoteServer, relay_origin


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
