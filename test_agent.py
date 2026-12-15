import copy
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from agent import Agent
from tools import execute, get_daily_traffic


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
    def test_real_ledger_format(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "PcTrafficMonitorV31" / "daily.json"
            path.parent.mkdir()
            path.write_text(json.dumps({"days": {date.today().isoformat():
                [{"Down": 10, "Up": 2}, {"Down": 20, "Up": 3}, {"Down": 1, "Up": 4}]}))
            with patch.dict(os.environ, {"LOCALAPPDATA": directory}):
                result = get_daily_traffic()
                self.assertTrue(result["ok"])
                self.assertEqual(result["total"], 40)
                self.assertEqual(result["proxy"]["total"], 12)
                path.unlink()
                self.assertFalse(get_daily_traffic()["ok"])

    def test_loop_and_context(self):
        llm = FakeLLM([call("get_local_time"), call("get_daily_traffic", "c2"),
                       {"content": "done"}, {"content": "followup"}])
        agent = Agent(llm)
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
