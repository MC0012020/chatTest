import io
import json
import unittest
from unittest.mock import patch

from agent import Agent
from context_manager import build_context, INPUT, estimate
from llm import LLM
from test_agent import FakeLLM, call


class ContextTests(unittest.TestCase):
    def test_budget_and_recall(self):
        history = []
        for i in range(60):
            history.extend([dict(role="user", content="我的偏好是红茶" if i == 0 else str(i)),
                            dict(role="assistant", content="答复" * 130)])
        current = [dict(role="system", content="rules"), dict(role="user", content="红茶")]
        sent, stats = build_context(history, current, [])
        self.assertEqual(stats["recent"], 8)
        self.assertIn("我的偏好是红茶", sent[-1]["content"])
        self.assertEqual(current[-1]["content"], "红茶")
        self.assertLessEqual(estimate(sent), INPUT)
        self.assertEqual(len(history), 120)
        current[1]["content"] = "长" * 16000
        with self.assertRaises(ValueError):
            build_context([], current, [])

    def test_large_tool_round_and_cleanup(self):
        model = FakeLLM([call("get_top_processes"), {"content": "done"}, {"content": "ok"}])
        agent = Agent(model)
        with patch("agent.execute", return_value={"ok": True, "raw": "字" * 30000}):
            agent.ask("查看")
        self.assertEqual(len(agent.stats.requests), 2)
        self.assertEqual(len(agent.stats.tools), 1)
        self.assertTrue(json.loads(model.requests[1][0][-1]["content"])["truncated"])
        self.assertTrue(agent.stats.requests[-1]["trimmed"])
        self.assertIn("约", agent.stats.details())
        agent.ask("继续")
        self.assertNotIn("raw", str(model.requests[-1]))
        self.assertEqual(len(agent.stats.requests), 1)

    @patch("llm.urlopen")
    def test_provider_usage(self, http):
        model = LLM("dummy")
        usage = dict(prompt_tokens=42, completion_tokens=9)
        agent = Agent(model)
        for stream in [False, True]:
            model.stream = stream
            choice = {"finish_reason":"stop", "delta" if stream else "message":{"content":"done"}}
            body = json.dumps({"choices":[choice], "usage":usage})
            http.return_value = io.BytesIO((f"data: {body}\n\ndata: [DONE]\n" if stream else body).encode())
            agent.ask("hello")
            self.assertEqual(agent.stats.total("input"), "42")
            self.assertEqual(agent.stats.total("output"), "9")
        http.side_effect = RuntimeError("failure")
        with self.assertRaises(RuntimeError):
            agent.ask("failed")
        self.assertFalse(agent.stats.ok)
        self.assertEqual(agent.stats.total("output"), "未知")
        self.assertNotIn("failed", str(agent.messages))
