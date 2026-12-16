import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from api_config import APIConfig, SearchConfig, SEARCH_TAVILY, TAVILY_SEARCH
from config_store import load_config, save_config, _protect_secret, _unprotect_secret


class ConfigStoreTests(unittest.TestCase):
    def test_round_trip_preserves_settings_without_plaintext_keys(self):
        config = APIConfig(
            protocol="GLM",
            endpoint="https://open.bigmodel.cn/api/paas/v4/chat/completions",
            model="glm-4.7-flash",
            api_key="model-secret",
            search=SearchConfig(
                protocol=SEARCH_TAVILY,
                endpoint=TAVILY_SEARCH,
                api_key="search-secret",
            ),
        )

        protect = lambda value: base64.b64encode(value.encode("utf-8")).decode("ascii")
        unprotect = lambda value: base64.b64decode(value).decode("utf-8")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.local.json"
            with patch("config_store._protect_secret", side_effect=protect), \
                 patch("config_store._unprotect_secret", side_effect=unprotect):
                save_config(config, path)
                saved_text = path.read_text(encoding="utf-8")
                self.assertNotIn("model-secret", saved_text)
                self.assertNotIn("search-secret", saved_text)
                restored = load_config(path)

        self.assertEqual(restored, config)

    def test_missing_file_returns_default_config(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(load_config(Path(directory) / "missing.json"), APIConfig())

    def test_unknown_schema_version_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps({"version": 999}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_config(path)

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI is only available on Windows")
    def test_windows_dpapi_secret_round_trip(self):
        secret = "test-api-key-123"
        self.assertEqual(_unprotect_secret(_protect_secret(secret)), secret)


if __name__ == "__main__":
    unittest.main()
