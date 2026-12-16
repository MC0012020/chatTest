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
            model_profiles={
                "DeepSeek": {
                    "endpoint": "https://api.deepseek.com/chat/completions",
                    "model": "deepseek-flash",
                    "api_key": "deepseek-profile-secret",
                },
                "OpenAI compatible": {
                    "endpoint": "https://openrouter.ai/api/v1/chat/completions",
                    "model": "custom-model",
                    "api_key": "openai-profile-secret",
                },
                "GLM": {
                    "endpoint": "https://open.bigmodel.cn/api/paas/v4/chat/completions",
                    "model": "glm-4.7-flash",
                    "api_key": "model-secret",
                },
            },
            search_profiles={
                "DeepSeek Search API（独立）": {
                    "endpoint": "https://api.deepseek.com/v1/tools/search",
                    "api_key": "deepseek-search-secret",
                },
                "Tavily": {
                    "endpoint": TAVILY_SEARCH,
                    "api_key": "search-secret",
                },
            },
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
                for secret in (
                    "search-secret", "deepseek-profile-secret",
                    "openai-profile-secret", "deepseek-search-secret",
                ):
                    self.assertNotIn(secret, saved_text)
                restored = load_config(path)

        self.assertEqual(restored, config)

    def test_schema_v1_migrates_active_values_to_profiles(self):
        payload = {
            "version": 1,
            "model": {
                "protocol": "DeepSeek",
                "endpoint": "https://api.deepseek.com/chat/completions",
                "model": "deepseek-flash",
                "api_key_dpapi": "bW9kZWwta2V5",
            },
            "search": {
                "protocol": SEARCH_TAVILY,
                "endpoint": TAVILY_SEARCH,
                "api_key_dpapi": "c2VhcmNoLWtleQ==",
            },
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.local.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with patch("config_store._unprotect_secret", side_effect=lambda value:
                       base64.b64decode(value).decode("utf-8") if value else ""):
                restored = load_config(path)

        self.assertEqual(restored.api_key, "model-key")
        self.assertEqual(restored.search.api_key, "search-key")
        self.assertEqual(restored.model_profiles["DeepSeek"]["api_key"], "model-key")
        self.assertEqual(restored.search_profiles[SEARCH_TAVILY]["api_key"], "search-key")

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
