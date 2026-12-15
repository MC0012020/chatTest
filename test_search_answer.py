import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from search_answer import web_search_answer


def response(calls=True, finish="stop"):
    return io.BytesIO(json.dumps({"choices": [{"finish_reason": finish, "message": {
        "content": "测试回答", "server_tool_calls": [{"calls": [{"type": "deepseek_web_search", "status": "completed", "sources": [{"url": "https://example.com", "title": "测试来源"}]}]}] if calls else [],
        "annotations": [{"type": "url_citation", "url_citation": {"url": "https://example.com", "title": "测试引用"}}]}}]}).encode())


class ServerSearchTests(unittest.TestCase):
    @patch("search_answer.build_opener")
    def test_separate_request(self, opener):
        opener.return_value.open.return_value = response()
        result = web_search_answer("枣庄天气", api_key="fake-key")
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["sources"]), 1)
        request = opener.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.deepseek.com/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer fake-key")
        payload = json.loads(request.data)
        self.assertEqual(payload["tools"], [{"type": "deepseek_web_search"}])
        self.assertFalse(payload["stream"])
        self.assertNotIn("fake-key", str(payload))

    @patch("search_answer.build_opener")
    def test_no_search_or_truncated(self, opener):
        for body in (response(False), response(True, "length"), io.BytesIO(b"{}")):
            opener.return_value.open.return_value = body
            self.assertFalse(web_search_answer("天气", api_key="fake-key")["ok"])

    @patch("search_answer.build_opener")
    def test_invalid_and_http(self, opener):
        for query in (None, "", "x" * 129, "fake-key"):
            self.assertFalse(web_search_answer(query, api_key="fake-key")["ok"])
        self.assertFalse(web_search_answer("天气")["ok"])
        opener.assert_not_called()
        opener.return_value.open.side_effect = HTTPError("https://api.deepseek.com", 429, "limit", {}, None)
        self.assertFalse(web_search_answer("天气", api_key="fake-key")["ok"])
