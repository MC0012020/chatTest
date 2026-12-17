import io
import json
import unittest
from unittest.mock import patch

from agent import Agent
from debug_view import TurnDebug
from llm import LLM
from test_agent import call


class DebugTests(unittest.TestCase):
    def test_full_payload(self):
        rows = []
        trace = TurnDebug(rows.append)
        trace.emit("request", {"Authorization": "private", "image_url": {"url":"data:image/png;base64,abcdef"},
                               "arguments": json.dumps({"query":"demo-key search-key foo@example.com 13812345678"}),
                               "reasoning_content":"hidden reasoning", "role":"tool",
                               "content":json.dumps({"password":"hidden pass", "text":"192.168.1.1 https://site/?x=123"})})
        for value in ("private","abcdef","demo-key","search-key","foo@example.com","13812345678",
                      "hidden reasoning","hidden pass","192.168.1.1","site/?x"):
            self.assertIn(value, rows[0][2])
        payload = {"content": "测"*70000, "items": list(range(150))}
        trace.emit("long", payload)
        self.assertEqual(json.loads(rows[-1][2]), payload)

    @patch("llm.urlopen")
    def test_trace(self, post):
        def reply(message, reason):
            return io.BytesIO(json.dumps({"choices":[{"message":message,"finish_reason":reason}]}).encode())
        post.side_effect = [reply(call("get_local_time", "secret-id"),"tool_calls"),
                            reply({"role":"assistant","content":"answer-private"}, "stop")]
        rows = []
        agent = Agent(LLM("secret-key"))
        agent.debug = TurnDebug(rows.append)
        agent.ask("question-private")
        self.assertEqual(sum(title == "请求体 · POST" for _,title,_ in rows),2)
        sent = [json.loads(body) for _,title,body in rows if title=="请求体 · POST"][-1]
        self.assertEqual(sent["messages"][-1]["tool_call_id"],sent["messages"][-2]["tool_calls"][0]["id"])
        for secret in ("secret-id","question-private","answer-private"):
            self.assertIn(secret,str(rows))
        self.assertNotIn("secret-key",str(rows))
        self.assertIsNone(agent.llm.debug)
        self.assertEqual(rows[-1][1],"本轮统计")

    @patch("llm.urlopen",side_effect=TimeoutError)
    def test_failure(self, post):
        agent = Agent(LLM("demo-key"))
        rows = []
        agent.debug = TurnDebug(rows.append)
        with self.assertRaises(RuntimeError):
            agent.ask("hello")
        self.assertEqual(rows[-2][1],"处理失败")
        self.assertIsNone(agent.debug)
