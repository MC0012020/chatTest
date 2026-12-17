import io
import json
import unittest
from unittest.mock import patch

from agent import Agent
from api_config import SearchConfig, SEARCH_TAVILY, TAVILY_SEARCH
from test_agent import FakeLLM, call
from tools import execute
from web_content import web_fetch


URL = "https://example.org/article"
CONFIG = SearchConfig(SEARCH_TAVILY, TAVILY_SEARCH, "test-tavily-key")


class WebTools(unittest.TestCase):
    @patch("web_content.download")
    def test_article(self, download):
        html = "<title>新闻</title><nav>导航内容</nav><article><script>忽略</script><p>" + "正文" * 3000 + "</p></article>"
        download.return_value = URL, html.encode("gb18030"), "gb18030", "text/html"
        result = web_fetch(URL)
        self.assertEqual(result["title"], "新闻")
        self.assertEqual(result["text"], "正文" * 2250)
        self.assertTrue(result["truncated"])
        download.return_value = URL, ("<div>下载客户端</div>" * 20).encode(), "utf-8", "text/html"
        self.assertFalse(web_fetch(URL)["ok"])

    @patch("web_content.socket.create_connection")
    def test_reject_nonpublic(self, connect):
        for url in ["http://127.0.0.1/", "http://[::1]/", "https://192.168.0.1/",
                    "file:///test", "https://198.18.0.5/", "https://a:b@example.org/"]:
            self.assertFalse(web_fetch(url)["ok"])
        connect.assert_not_called()

    @patch("tools.web_fetch")
    @patch("tools.web_search")
    def test_search_fetch_and_reset(self, search, fetch):
        search.return_value = {"ok": True, "results": [{"url": URL}]}
        fetch.return_value = {"ok": True, "text": "正文", "url": URL}
        llm = FakeLLM([call("web_search", "a", '{"query":"国内新闻"}'),
                       call("web_fetch", "b", json.dumps({"url": URL})), {"content":"摘要"}])
        a = Agent(llm, search_config=CONFIG)
        self.assertEqual(a.ask("国内新闻"), "摘要")
        fetch.assert_called_once_with(URL)
        self.assertEqual(json.loads(llm.requests[2][0][-1]["content"])["text"], "正文")
        a.reset()
        self.assertFalse(a.source_urls)
        self.assertFalse(execute("web_fetch", json.dumps({"url": URL}))["ok"])

    @patch("tools.build_opener")
    def test_images(self, opener):
        payload = {"images": [{"url": URL, "description": "照片"}, URL, "file:///xx", "https://example.org/2"]}
        opener.return_value.open.return_value = io.BytesIO(json.dumps(payload).encode())
        result = execute("image_search", '{"query":"雪山"}', search_config=CONFIG)
        self.assertEqual(len(result["images"]), 2)
        request = opener.return_value.open.call_args.args[0]
        self.assertTrue(json.loads(request.data)["include_images"])
        self.assertFalse(execute("image_search", '{"query":"test-tavily-key"}', search_config=CONFIG)["ok"])
        opener.return_value.open.side_effect = TimeoutError()
        self.assertFalse(execute("image_search", '{"query":"天气"}', search_config=CONFIG)["ok"])

    @patch("tools.build_opener")
    @patch("web_content.download")
    def test_no_tools_before_model(self, download, opener):
        agent = Agent(FakeLLM([{"content": "ok"}]), search_config=CONFIG)
        agent.ask("读一下 " + URL + "，给我张图")
        download.assert_not_called()
        opener.assert_not_called()
