import json
import unittest
from unittest.mock import patch

from cards import Catalog, CardAnswer
from agent import Agent
from test_agent import FakeLLM, call
from test_web_content import CONFIG, URL


class TestCards(unittest.TestCase):
    def setUp(self):
        self.catalog = Catalog()
        self.result = dict(results=[dict(url=URL), dict(url=URL+"2")],
                           images=[dict(url=URL+".png", source=URL), dict(url=URL+".jpg")])
        self.catalog.register(self.result)

    def test_reordered(self):
        answer = self.catalog.render("## 标题\n[[卡片:2:1]] 乙 | 详情\n[[卡片:1]] 甲 | 摘要")
        self.assertIsInstance(answer, CardAnswer)
        self.assertNotIn("[[", answer)
        self.assertIsNone(answer.parts[1]["image"])
        self.assertEqual(answer.parts[2]["image"]["source"], URL)
        self.assertIn(URL+"2", answer)

    def test_related_only_if_selected(self):
        answer = self.catalog.render("[[卡片:2:2]] 乙 | 内容")
        self.assertEqual(answer.parts[0]["image"]["url"], URL+".jpg")
        self.assertIsNone(self.catalog.render("[[卡片:2]] 乙 | 内容").parts[0]["image"])

    def test_fallback(self):
        self.assertEqual(self.catalog.render("普通 **回复**"), "普通 **回复**")
        self.assertEqual(self.catalog.render("[[卡片:99]] 标题 | 内容"), "标题 | 内容")
        answer = self.catalog.render(f"- **标题** 详情 [报道]({URL})")
        self.assertEqual(answer.parts[0]["image"]["source"], URL)

    @patch("tools.web_fetch")
    @patch("tools.web_search")
    def test_agent(self, search, fetch):
        search.return_value = dict(ok=True, results=[dict(title="标题",url=URL)])
        fetch.return_value = dict(ok=True, url=URL, text="报道",images=[dict(url=URL+".jpg",source=URL)])
        llm = FakeLLM([call("web_search", "s", '{"query":"新闻"}'),
                       {"content":"[[卡片:1:1]] 标题 | 摘要"}])
        agent = Agent(llm, search_config=CONFIG)
        answer = agent.ask("科技新闻")
        self.assertEqual(answer.parts[0]["image"]["source"],URL)
        self.assertEqual(json.loads(llm.requests[1][0][-1]["content"])["results"][0]["source_id"],1)
        self.assertIs(type(agent.messages[-1]["content"]),str)
        self.assertNotIn("[[卡片",agent.messages[-1]["content"])
