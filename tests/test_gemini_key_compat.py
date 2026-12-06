import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class GeminiKeyCompatibilityTests(unittest.TestCase):
    def test_legacy_adapter_uses_managed_keys(self):
        from core import gemini
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "keys.json"
            path.write_text(json.dumps({"api_keys": {"gemini": ["pool-key"]}}), encoding="utf-8")
            with patch.object(gemini, "_KEY_FILE", path), patch.object(gemini, "_cached_key", None), \
                    patch("core.api_key_manager.ENV_FILE", path.with_suffix(".env")), \
                    patch.dict("os.environ", {}, clear=True):
                self.assertEqual(gemini.api_key(refresh=True), "pool-key")
