import copy
import unittest
from unittest.mock import patch
from agent import Agent
from tools import execute


def call(name, ident="c1", arguments="{}"):
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": ident, "type": "function",
         "function": {"name": name, "arguments": arguments}}]}


class FakeLLM:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.requests = []

    def chat(self, messages, tools):
        self.requests.append(copy.deepcopy((messages, tools)))
        return next(self.replies)


class Tests(unittest.TestCase):
    def test_loop_and_context(self):
        llm = FakeLLM([call("get_local_time"), call("get_daily_traffic", "c2"),
                       {"content": "done"}, {"content": "followup"}])
        agent = Agent(llm)
        with patch("agent.execute", return_value={"ok": True}):
            self.assertEqual(agent.ask("检查"), "done")
        msgs, tools = llm.requests[2]
        self.assertEqual([m["role"] for m in msgs],
                         ["system", "user", "assistant", "tool", "assistant", "tool"])
        self.assertEqual(msgs[3]["tool_call_id"], "c1")
        self.assertEqual(msgs[5]["tool_call_id"], "c2")
        self.assertEqual(agent.ask("继续"), "followup")
        self.assertEqual(llm.requests[3][0][-2]["content"], "done")
        agent.reset()
        self.assertEqual(len(agent.messages), 1)

    def test_native_search_metadata_is_kept_in_history(self):
        server_calls = [{"index": 0, "calls": [{"type": "deepseek_web_search",
                         "kind": "search", "status": "completed"}]}]
        annotations = [{"type": "url_citation", "url_citation": {
            "url": "https://example.com", "title": "Example"}}]
        llm = FakeLLM([{"content": "天气晴。", "server_tool_calls": server_calls,
                        "annotations": annotations}, {"content": "继续"}])
        traced = []
        agent = Agent(llm, trace=lambda name, result: traced.append((name, result)))
        answer = agent.ask("枣庄天气")
        self.assertIn("https://example.com", answer)
        self.assertEqual(agent.messages[-1]["server_tool_calls"], server_calls)
        self.assertEqual(agent.messages[-1]["annotations"], annotations)
        self.assertEqual(traced[0][0], "deepseek_web_search")
        self.assertEqual(agent.ask("继续"), "继续")
        self.assertEqual(llm.requests[1][0][-2]["server_tool_calls"], server_calls)

    def test_whitelist_and_args(self):
        self.assertFalse(execute("shell", "{}")["ok"])
        self.assertFalse(execute("get_local_time", '{"x":1}')["ok"])
        self.assertFalse(execute("get_local_time", "bad")["ok"])

    def test_loop_limit_rolls_back(self):
        agent = Agent(FakeLLM([call("get_local_time")]), max_rounds=1)
        with self.assertRaises(RuntimeError):
            agent.ask("test")
        self.assertEqual(len(agent.messages), 1)


if __name__ == "__main__":
    unittest.main()
