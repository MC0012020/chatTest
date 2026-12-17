import json
import unittest
from datetime import date
from unittest.mock import patch

from agent import Agent
from research import Research
from test_agent import FakeLLM, call
from test_web_content import URL, CONFIG
from tools import execute


def run_search(session, args):
    return execute("web_search", json.dumps(args), search_config=CONFIG, research=session)


class ResearchTests(unittest.TestCase):
    @patch("web_content.download")
    @patch("tools.web_search")
    def test_batch(self, search, download):
        search.return_value = {"ok": True, "results": [
            {"title": "报道", "url": URL + suffix, "summary": "摘要"}
            for suffix in ("", "?utm_source=x", "2", "3", "4")]}
        def page(url):
            if url.endswith("4"):
                raise TimeoutError
            stamp = "1999-12-01" if url.endswith("2") else date.today().isoformat()
            html = (f'<meta property="article:published_time" content="{stamp}">'
                    '<meta property="og:image" content="/cover.jpg"><article>'
                    '<img src="logo.png"><img data-src="/news.jpg" alt="活动">'
                    '<p>' + '一条新闻' * 60 + '</p></article>')
            return url, html.encode(), "utf-8", "text/html"
        download.side_effect = page
        session = Research()
        session.begin("今日新闻带配图")
        result = run_search(session, {"query": "新闻"})
        self.assertEqual(len(result["results"]), 2)
        self.assertEqual(result["images"][0]["url"], "https://example.org/news.jpg")
        self.assertEqual(result["images"][0]["source"], URL)
        self.assertFalse(result["results"][1]["read"])
        self.assertEqual(result["results"][1]["published"], "日期未核实")
        self.assertEqual(session.counts["duplicates"], 2)
        self.assertEqual(session.counts["filtered"], 1)
        session.begin("今日新闻带配图")
        run_search(session, {"query": "新闻"})
        self.assertEqual(session.counts["hits"], 4)
        self.assertEqual(session.counts["failed"], 1)
        self.assertEqual(search.call_count, 1)

    @patch("tools.web_fetch")
    @patch("tools.web_search")
    def test_forecast(self, search, fetch):
        search.return_value = {"ok": True, "results": [{"title": "天气", "url": URL}]}
        fetch.return_value = {"ok": True, "text": "明天晴", "published": "2025-01-01", "url": URL}
        session = Research()
        session.begin("今日天气")
        self.assertEqual(run_search(session, {"query": "天气", "read": True})["results"][0]["text"], "明天晴")
        self.assertFalse(run_search(session, {"query": "天气", "published_on": "2025-02-31"})["ok"])

    @patch("tools.web_fetch")
    def test_batch_allowlist(self, fetch):
        args = json.dumps(dict(url=URL, more=[URL+"2"]))
        self.assertFalse(execute("web_fetch", args, allowed_urls=[URL])["ok"])
        fetch.assert_not_called()
        fetch.side_effect = lambda u: dict(ok=True, url=u, text=u)
        self.assertEqual(len(execute("web_fetch", args, allowed_urls=[URL, URL+"2"])["results"]), 2)

    @patch("agent.thumbnail", return_value=b"png")
    @patch("tools.web_search")
    def test_optional_vision(self, search, thumb):
        search.return_value = dict(ok=True, images=[dict(url=URL)])
        for enabled in (False, True):
            llm = FakeLLM([call("image_search", "s", '{"query":"山"}'), {"content":"山"}])
            a = Agent(llm, search_config=CONFIG)
            llm.model = "example-VL" if enabled else "unknown"
            self.assertEqual(a.ask("山的图片"), "山")
            self.assertEqual("base64," in str(llm.requests), enabled)
            self.assertNotIn("base64,", str(a.messages))
            self.assertIn("搜索 1 次", a.stats.details())
            a.switch_model(llm)
            self.assertFalse(a.research.cache)
        thumb.assert_called_once()

    @patch("agent.thumbnail", return_value=b"png")
    @patch("tools.web_fetch", return_value={"ok": False})
    @patch("tools.build_opener")
    def test_vision_fallback_without_article(self, opener, fetch, preview):
        import io
        payload = {"results": [{"url": URL, "title": "科技", "content": "摘要"}],
                   "images": [{"url": URL + ".jpg", "description": "科技示意图"}]}
        opener.return_value.open.return_value = io.BytesIO(json.dumps(payload).encode())
        llm = FakeLLM([call("web_search", "s", '{"query":"科技"}'), {"content":"要闻"}])
        events = []
        a = Agent(llm, search_config=CONFIG, trace=lambda n, r: events.append(r))
        a.ask("今日科技要闻，检查配图")
        self.assertTrue(json.loads(opener.return_value.open.call_args.args[0].data)["include_images"])
        self.assertEqual(events[-1]["images"][0]["url"], URL + ".jpg")
        self.assertNotIn("source", events[-1]["images"][0])
        self.assertIn("base64,", str(llm.requests))
        self.assertEqual(a.stats.web["search"], 1)

    @patch("tools.web_search")
    @patch("tools.web_fetch")
    def test_picture_priority(self, fetch, search):
        search.return_value = dict(ok=True, results=[dict(url=URL)], images=[dict(url=URL+"fallback")])
        fetch.return_value = dict(ok=True, url=URL, text="正文", images=[dict(url=URL+"original", source=URL)])
        session = Research()
        session.begin("带图")
        result = run_search(session, {"query":"科技"})
        self.assertEqual([p["url"] for p in result["images"]], [URL+"original"])
        session.begin("纯文字", vision=True)
        self.assertFalse(run_search(session, {"query":"科技"})["images"])

    @patch("agent.thumbnail", return_value=b"png")
    @patch("tools.web_search")
    @patch("llm.urlopen")
    def test_glm_text_only_and_unknown_image_rejection(self, http, search, preview):
        from llm import LLM
        from urllib.error import HTTPError
        import io
        def reply(msg, reason):
            return io.BytesIO(json.dumps({"choices":[{"finish_reason":reason,"message":msg}]}).encode())
        search.return_value = dict(ok=True, images=[dict(url=URL)])
        for known in (True, False):
            http.reset_mock()
            search.reset_mock()
            responses = [reply(call("image_search", "s", '{"query":"AI"}'), "tool_calls")]
            if not known:
                error = {"error":{"code":1210,"message":"messages.content.type 参数非法，取值范围 [text]"}}
                responses.append(HTTPError(URL, 400, "bad", {}, io.BytesIO(json.dumps(error).encode())))
            responses.append(reply({"content":"完成"}, "stop"))
            http.side_effect = responses
            llm = LLM("test-key", "glm-4.7-flash" if known else "unknown",
                      endpoint="https://open.bigmodel.cn/api/paas/v4/chat/completions", protocol="GLM")
            a = Agent(llm, search_config=CONFIG)
            self.assertEqual(a.ask("检查AI图片"), "完成")
            self.assertTrue(a.text_only and a.stats.display_only)
            self.assertEqual(http.call_count, 2 if known else 3)
            self.assertNotIn(b"base64,", http.call_args.args[0].data)
            self.assertEqual(search.call_count, 1)
        preview.assert_called_once()
