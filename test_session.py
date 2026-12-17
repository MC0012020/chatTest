import json
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from agent import Agent
from api_config import APIConfig, SearchConfig, SEARCH_TAVILY, TAVILY_SEARCH
from gui import ChatWindow
from llm import LLM

SEARCH = SearchConfig(SEARCH_TAVILY, TAVILY_SEARCH, "test-search")


class SessionTests(unittest.TestCase):
    def test_identity_uses_config_without_model_request(self):
        llm = LLM("test-key")
        agent = Agent(llm)
        with patch.object(llm, "chat", return_value={"content": "ok"}) as chat:
            for question in ("你是什么模型？", "你是谁", "当前用的哪个平台"):
                answer = agent.ask(question)
                self.assertIn(llm.model, answer)
                self.assertIn("api.deepseek.com", answer)
                self.assertNotIn("test-key", answer)
            chat.assert_not_called()
            agent.ask("你是什么模型？再查一下流量")
            chat.assert_called_once()

    @patch("agent.execute", return_value={"ok": True, "results": []})
    def test_model_requests_search(self, execute):
        llm = LLM("test-key")
        agent = Agent(llm, search_config=SEARCH)
        call = {"id":"news", "type":"function", "function":{
            "name":"web_search", "arguments":json.dumps({"query":"国内新闻"})}}
        with patch.object(llm, "chat", side_effect=[{"tool_calls":[call]}, {"content":"ok"},
                                                  {"content":"未启用"}]) as chat:
            agent.ask("今日国内新闻")
            self.assertEqual([x["role"] for x in chat.call_args_list[0].args[0]], ["system", "user"])
            self.assertEqual(chat.call_args.args[0][-1]["role"], "tool")
            self.assertIn("Tavily", chat.call_args.args[0][0]["content"])
            agent.search_config = SearchConfig()
            agent.ask("国内新闻")
            self.assertIn("没有联网搜索工具", chat.call_args.args[0][0]["content"])
            execute.assert_called_once()

    @patch("agent.execute")
    def test_no_search_before_model_or_without_tool_call(self, execute):
        llm = LLM("test-key")
        agent = Agent(llm, search_config=SEARCH)
        with patch.object(llm, "chat", side_effect=RuntimeError("HTTP 429")):
            for question in ("今日国内新闻", "枣庄天气"):
                with self.assertRaisesRegex(RuntimeError, "429"):
                    agent.ask(question)
                self.assertEqual(len(agent.stats.requests), 1)
                self.assertEqual(agent.stats.tools, [])
        with patch.object(llm, "chat", return_value={"content":"ok"}):
            agent.ask("今日国内新闻")
        execute.assert_not_called()

    @patch("gui.save_config")
    @patch("gui.ConfigDialog")
    @patch("gui.threading.Thread")
    def test_save_and_send(self, thread, dialog, save):
        win = object.__new__(ChatWindow)
        win.api_config = APIConfig(api_key="test-key")
        win.agent = None
        win.busy = False
        win.llm_factory = LLM
        win.bubbles = ["history"]
        for name in ("root", "entry", "events", "inspector", "stream_var", "append", "set_busy",
                     "status", "config_status", "history"):
            setattr(win, name, Mock())
        win.history.winfo_children.return_value = []
        win.entry.get.return_value = "你好"
        win.send()
        original = win.agent
        for config in (win.api_config, replace(win.api_config, search=SEARCH)):
            dialog.return_value.result = config
            win.open_config()
            win.send()
            self.assertIs(win.agent, original)
            self.assertEqual(win.bubbles, ["history"])
            self.assertEqual(win.agent.search_config, config.effective_search)
        original.messages.extend([
            {"role": "user", "content": "查网速"},
            {"role": "assistant", "content": "查询中", "tool_calls": [{"id": "x"}]},
            {"role": "tool", "content": "raw", "tool_call_id": "x"},
            {"role": "assistant", "content": "网速正常", "reasoning_content": "private",
             "server_tool_calls": [{}], "annotations": [{}]},
        ])
        dialog.return_value.result = replace(win.api_config, protocol="GLM", model="another",
                                             endpoint="https://open.bigmodel.cn/api/paas/v4/chat/completions")
        win.open_config()
        self.assertEqual(len(original.messages), 5)
        win.send()
        self.assertEqual(win.bubbles, ["history"])
        self.assertEqual(win.agent.llm.model, "another")
        with patch.object(win.agent.llm, "chat", return_value={"content": "ok"}) as chat:
            win.agent.ask("继续")
            sent = chat.call_args.args[0]
            self.assertIn("智谱国内", sent[0]["content"])
            self.assertEqual(sent[1:4], [
                {"role": "user", "content": "查网速"},
                {"role": "assistant", "content": "网速正常"},
                {"role": "user", "content": "继续"},
            ])
        win.agent.reset()
        self.assertEqual(len(win.agent.messages), 1)
