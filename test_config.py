import io
import json
import unittest
from unittest.mock import patch
from api_config import SearchConfig, validate_url
from llm import LLM
from tools import execute, schemas


class ConfigTests(unittest.TestCase):
    def test_tool_registration(self):
        names = lambda c: {t["function"]["name"] for t in schemas(c)}
        self.assertEqual(len(names(SearchConfig())), 5)
        configured = names(SearchConfig(api_key="search-key"))
        self.assertEqual(len(configured), 6)
        self.assertIn("web_search", configured)
        self.assertNotIn("web_search_answer", configured)
        self.assertNotIn("deepseek_web_search", configured)

    @patch("tools.build_opener")
    def test_tavily_separate_key(self, opener):
        opener.return_value.open.return_value = io.BytesIO(json.dumps({"results": [
            {"title": "test", "url": "https://example.com", "content": "snippet"}]}).encode())
        c = SearchConfig(protocol="Tavily Search", endpoint="https://api.tavily.com/search", api_key="search-key")
        result = execute("web_search", '{"query":"weather"}', api_key="model-key", search_config=c)
        self.assertTrue(result["ok"])
        self.assertEqual(result["results"][0]["summary"], "snippet")
        req = opener.return_value.open.call_args.args[0]
        self.assertEqual(req.get_header("Authorization"), "Bearer search-key")
        self.assertEqual(req.full_url, "https://api.tavily.com/search")
        self.assertEqual(json.loads(req.data)["max_results"], 5)
        self.assertFalse(execute("web_search", '{"query":"weather"}', api_key="model-key", search_config=SearchConfig())["ok"])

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
        self.assertEqual(validate_url("http://127.0.0.1:8080/v1/chat/completions"), "http://127.0.0.1:8080/v1/chat/completions")
