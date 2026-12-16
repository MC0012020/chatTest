import copy
import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from agent import Agent
from tools import execute, web_search
from api_config import SearchConfig, SEARCH_TAVILY, TAVILY_SEARCH


class FakeLLM:
    api_key = "fake-key-for-test"

    def __init__(self):
        self.requests = []

    def chat(self, messages, tools):
        self.requests.append(copy.deepcopy((messages, tools)))
        if len(self.requests) == 1:
            return {"content": None, "tool_calls": [{"id": "s1", "type": "function", "function": {"name": "web_search", "arguments": '{"query":"枣庄天气"}'}}]}
        return {"content": "done"}


class SearchTests(unittest.TestCase):
    @patch("tools.build_opener")
    def test_search_loop(self, opener):
        opener.return_value.open.return_value = io.BytesIO(json.dumps({"results": [{"title": "示例天气", "url": "https://example.com", "summary": "测试数据"}]}).encode())
        llm = FakeLLM()
        traced = []
        self.assertEqual(Agent(
            llm, trace=lambda name, result: traced.append((name, result)),
            search_config=SearchConfig(api_key="fake-key-for-test")
        ).ask("枣庄天气"), "done")
        self.assertEqual(traced[0], ("web_search", {"state": "started"}))
        self.assertEqual(traced[1][0], "web_search")
        self.assertTrue(traced[1][1]["ok"])
        request = opener.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.deepseek.com/v1/tools/search")
        self.assertEqual(request.get_header("Authorization"), "Bearer fake-key-for-test")
        self.assertEqual(json.loads(request.data)["query"], "枣庄天气")
        self.assertEqual(json.loads(llm.requests[1][0][-1]["content"])["results"][0]["title"], "示例天气")
        self.assertNotIn(llm.api_key, str(llm.requests))
        self.assertIn("web_search", [t["function"]["name"] for t in llm.requests[0][1]])

    @patch("tools.build_opener")
    def test_invalid_and_error(self, opener):
        for args in ('{}', '{"query":123}', '{"query":""}', '{"query":"fake-key"}', '{"query":"a","extra":1}'):
            self.assertFalse(execute("web_search", args, api_key="fake-key")["ok"])
        self.assertFalse(execute("web_search", '{"query":"天气"}')["ok"])
        opener.assert_not_called()
        opener.return_value.open.side_effect = HTTPError("https://api.deepseek.com", 429, "rate", {}, None)
        self.assertFalse(execute("web_search", '{"query":"天气"}', api_key="fake-key")["ok"])

    @patch("tools.build_opener")
    def test_search_logs_outcome_without_query_or_key(self, opener):
        opener.return_value.open.return_value = io.BytesIO(
            json.dumps({"results": [{"title": "Example", "url": "https://example.com"}]}).encode()
        )
        query = "private diagnostic search phrase"
        secret = "tvly-test-secret"
        with self.assertLogs("chatTest", level="INFO") as captured:
            result = web_search(
                query, api_key=secret, endpoint=TAVILY_SEARCH, protocol=SEARCH_TAVILY
            )
        self.assertTrue(result["ok"])
        logs = "\\n".join(captured.output)
        self.assertIn("search started backend=Tavily", logs)
        self.assertIn("search completed backend=Tavily", logs)
        self.assertNotIn(query, logs)
        self.assertNotIn(secret, logs)
