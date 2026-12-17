import io
import json
import unittest
from unittest.mock import patch
from api_config import (
    APIConfig, SearchConfig, validate_url, SEARCH_DEEPSEEK_API,
    SEARCH_DEEPSEEK_NATIVE, SEARCH_TAVILY, DEEPSEEK_CHAT, MODEL_PRESETS,
)
from llm import LLM
from tools import execute, schemas


class ConfigTests(unittest.TestCase):
    def test_glm_uses_domestic_bigmodel_endpoint(self):
        self.assertEqual(MODEL_PRESETS["GLM"][0], "https://open.bigmodel.cn/api/paas/v4/chat/completions")

    def test_selected_search_provider_only(self):
        names = lambda c: {t.get("function", {}).get("name", t.get("type")) for t in schemas(c)}
        self.assertEqual(len(names(SearchConfig())), 7)
        self.assertIn("web_fetch", names(SearchConfig()))
        self.assertNotIn("image_search", names(SearchConfig()))
        self.assertIn("get_process_history", names(SearchConfig()))
        ds_api = names(SearchConfig(protocol=SEARCH_DEEPSEEK_API, api_key="search-key"))
        self.assertEqual(len(ds_api), 8)
        self.assertIn("web_search", ds_api)
        self.assertNotIn("deepseek_web_search", ds_api)
        tavily = names(SearchConfig(protocol=SEARCH_TAVILY, endpoint="https://api.tavily.com/search", api_key="tavily-key"))
        self.assertEqual(len(tavily), 9)
        self.assertIn("image_search", tavily)
        self.assertIn("web_search", tavily)
        native = names(SearchConfig(protocol=SEARCH_DEEPSEEK_NATIVE))
        self.assertEqual(len(native), 8)
        self.assertIn("deepseek_web_search", native)
        self.assertNotIn("web_search", native)

    def test_native_search_requires_supported_model(self):
        config = APIConfig(protocol="DeepSeek", endpoint=DEEPSEEK_CHAT, model="deepseek-flash",
                           search=SearchConfig(protocol=SEARCH_DEEPSEEK_NATIVE))
        self.assertIs(config.validate(), config)
        with self.assertRaises(ValueError):
            APIConfig(protocol="GLM", endpoint="https://open.bigmodel.cn/api/paas/v4/chat/completions",
                      model="glm-4.7-flash",
                      search=SearchConfig(protocol=SEARCH_DEEPSEEK_NATIVE)).validate()
        with self.assertRaises(ValueError):
            APIConfig(protocol="DeepSeek", endpoint=DEEPSEEK_CHAT, model="deepseek-chat",
                      search=SearchConfig(protocol=SEARCH_DEEPSEEK_NATIVE)).validate()

    def test_deepseek_search_reuses_main_key(self):
        config = APIConfig(protocol="DeepSeek", endpoint=DEEPSEEK_CHAT, model="deepseek-flash",
                           api_key="main-key", search=SearchConfig(protocol=SEARCH_DEEPSEEK_API))
        self.assertEqual(config.effective_search.api_key, "main-key")
        self.assertFalse(config.search.api_key)

    @patch("llm.urlopen")
    def test_native_search_and_local_tools_in_one_request(self, http):
        http.return_value = io.BytesIO(b'{"choices":[{"finish_reason":"stop","message":{"content":"ok","server_tool_calls":[],"annotations":[]}}]}')
        model = LLM("model-key")
        model.chat([], schemas(SearchConfig(protocol=SEARCH_DEEPSEEK_NATIVE)))
        payload = json.loads(http.call_args.args[0].data)
        self.assertEqual(payload["thinking"], {"type": "enabled"})
        self.assertIn({"type": "deepseek_web_search"}, payload["tools"])
        self.assertTrue(any(t.get("type") == "function" for t in payload["tools"]))

    @patch("llm.urlopen")
    def test_local_without_native_search(self, http):
        http.return_value = io.BytesIO(b'{"choices":[{"finish_reason":"stop","message":{"content":"ok"}}]}')
        LLM("model-key").chat([], schemas(SearchConfig()))
        self.assertEqual(json.loads(http.call_args.args[0].data)["thinking"]["type"], "disabled")

    @patch("tools.build_opener")
    def test_tavily_separate_key(self, opener):
        opener.return_value.open.return_value = io.BytesIO(json.dumps({"results": [
            {"title": "test", "url": "https://example.com", "content": "snippet"}]}).encode())
        c = SearchConfig(protocol=SEARCH_TAVILY, endpoint="https://api.tavily.com/search", api_key="search-key")
        result = execute("web_search", '{"query":"weather"}', api_key="model-key", search_config=c)
        self.assertTrue(result["ok"])
        self.assertEqual(result["results"][0]["summary"], "snippet")
        req = opener.return_value.open.call_args.args[0]
        self.assertEqual(req.get_header("Authorization"), "Bearer search-key")
        self.assertEqual(req.full_url, "https://api.tavily.com/search")
        self.assertEqual(json.loads(req.data)["max_results"], 5)

    @patch("llm.urlopen")
    def test_model_config(self, http):
        http.return_value = io.BytesIO(b'{"choices":[{"finish_reason":"stop","message":{"content":"ok"}}]}')
        model = LLM("model-key", "custom", endpoint="https://example.com/chat/completions", protocol="OpenAI compatible")
        model.chat([], [])
        req = http.call_args.args[0]
        self.assertEqual(req.full_url, "https://example.com/chat/completions")
        self.assertEqual(req.get_header("Authorization"), "Bearer model-key")
        self.assertNotIn("thinking", json.loads(req.data))

    def test_urls(self):
        for url in ("http://example.com/api", "https://user:secret@example.com/api", "https://example.com/api?key=x"):
            with self.assertRaises(ValueError):
                validate_url(url)
        self.assertEqual(validate_url("http://127.0.0.1:8080/api"), "http://127.0.0.1:8080/api")


if __name__ == "__main__":
    unittest.main()
