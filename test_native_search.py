import unittest
from unittest.mock import patch

from agent import Agent
from api_config import SearchConfig, SEARCH_DEEPSEEK_NATIVE
from test_agent import FakeLLM

URL = "https://example.org/article"
IMG = "https://example.org/photo.jpg"


def response(text, image=IMG):
    calls = [{"type": "deepseek_web_search", "status": "completed", "kind": "deep_search",
              "sources": [{"url": URL}]} for _ in range(6)]
    calls[4].update(kind="deep_image_search", sources=[{"url": URL, "image_url": image}])
    return {"content": text, "server_tool_calls": [{"calls": calls}],
            "annotations": [{"url_citation": {"url": URL, "start_index": 0, "end_index": len(text)}}]}


class NativeTests(unittest.TestCase):
    def run_turn(self, result, question="今日新闻带图"):
        self.events = []
        self.agent = Agent(FakeLLM([result]), trace=lambda n,r: self.events.append((n,r)),
                           search_config=SearchConfig(protocol=SEARCH_DEEPSEEK_NATIVE))
        return self.agent.ask(question)

    @patch("native_search.web_fetch")
    def test_six_calls(self, fetch):
        answer = self.run_turn(response("[[卡片:8]] 标题 | 新闻内容"))
        self.assertNotIn("[[卡片", answer)
        self.assertEqual(answer.parts[0]["image"]["url"], IMG)
        self.assertEqual(len(self.agent.stats.tools), 6)
        self.assertEqual(self.agent.stats.details().count("深度网页搜索"), 5)
        self.assertEqual(self.agent.stats.details().count("深度图片搜索"), 1)
        fetch.assert_not_called()

    @patch("native_search.web_fetch")
    def test_cover(self, fetch):
        fetch.return_value = {"images":[{"url": IMG}]}
        answer = self.run_turn(response("**标题** 具体内容", None))
        self.assertEqual(answer.parts[0]["image"]["source"], URL)
        fetch.assert_called_once_with(URL)

    @patch("native_search.web_fetch", return_value={"ok":False})
    def test_unmatched(self, fetch):
        data = response("[[卡片:4]] 标题 | 内容")
        data["annotations"][0]["url_citation"]["url"] = URL+"2"
        answer = self.run_turn(data)
        self.assertIsNone(answer.parts[0]["image"])
        self.assertEqual(self.events[-1][0], "native_gallery")
        self.assertEqual(self.events[-1][1]["images"][0]["source"], URL)

    @patch("native_search.web_fetch")
    def test_text_only(self, fetch):
        answer = self.run_turn(response("[[卡片:7]] 内容"), "新闻纯文字")
        self.assertNotIn("[[卡片", answer)
        self.assertFalse(any(n == "native_gallery" for n,r in self.events))
        fetch.assert_not_called()

    @patch("native_search.web_fetch", return_value={"ok":False})
    def test_separate_headings_and_multiple_citations(self, fetch):
        text = "## 今日要闻\n\n**第一条**\n\n第一段内容\n\n### 第二条\n第二段内容"
        data = response(text)
        data["annotations"] = [
            {"url_citation": {"url": url, "start_index": text.index(word),
                              "end_index": text.index(word)+len(word)}}
            for word, url in [("第一段", URL+"2"), ("第一段", URL), ("第二段", URL+"3")]]
        answer = self.run_turn(data)
        cards = [p for p in answer.parts if isinstance(p,dict)]
        self.assertEqual([c["title"] for c in cards], ["第一条", "第二条"])
        self.assertEqual(cards[0]["image"]["url"], IMG)
        self.assertIsNone(cards[1]["image"])
        self.assertIn("## 今日要闻",answer)
        self.assertIn(URL+"2",answer)
        self.assertNotIn("native_gallery",[n for n,r in self.events])

    @patch("native_search.web_fetch")
    def test_separate_heading_preserves_uncited_text(self, fetch):
        text = "**标题**\n\n没有引用的普通段落"
        data = response(text)
        data["annotations"] = []
        self.assertEqual(self.run_turn(data),text)
        fetch.assert_not_called()
