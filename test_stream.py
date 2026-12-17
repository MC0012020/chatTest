import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from agent import Agent
from api_config import MODELSCOPE, MODEL_PRESETS, SEARCH_TAVILY, TAVILY_SEARCH, SearchConfig
from llm import LLM, read_stream, _provider_error_details


def sse(*choices, done=True):
    chunks = ["data: " + json.dumps({"choices": [c]}, ensure_ascii=False) + "\n\n" for c in choices]
    return io.BytesIO(("".join(chunks) + ("data: [DONE]\n\n" if done else "")).encode())


def delta(content=None, tool_calls=None, finish=None, **extra):
    value = {"content": content, "tool_calls": tool_calls}
    value.update(extra)
    return {"delta": value, "finish_reason": finish}


class StreamTests(unittest.TestCase):
    def test_mixed_stream_tool_continuation(self):
        chunks = []
        call = {"index":0, "id":"t1", "function":{"name":"get_local_time","arguments":"{}"}}
        result = read_stream(sse(delta(reasoning_content="part1"), delta(reasoning_content="part2"),
                                 delta(tool_calls=[call], finish="tool_calls")), chunks.append)
        self.assertEqual(result["reasoning_content"], "part1part2")
        self.assertEqual(chunks, [])


    @patch("llm.urlopen")
    def test_modelscope_stream_with_tavily(self, http):
        url, name = MODEL_PRESETS[MODELSCOPE]
        model = LLM("ms-test", name, endpoint=url, protocol=MODELSCOPE)
        model.stream = True
        search = SearchConfig(SEARCH_TAVILY, TAVILY_SEARCH, "tvly-test")
        http.return_value = sse(delta("ok"), delta(finish="stop"))
        self.assertEqual(Agent(model, search_config=search).ask("你好"), "ok")
        req = http.call_args.args[0]
        self.assertEqual(req.full_url, url)
        self.assertEqual(req.get_header("Authorization"), "Bearer ms-test")
        body = json.loads(req.data)
        self.assertEqual(body["model"], "Qwen/Qwen3-8B")
        self.assertTrue(body["stream"])
        self.assertNotIn("thinking", body)
        self.assertIn("魔搭 ModelScope", body["messages"][0]["content"])
        self.assertIn("web_search", [t["function"]["name"] for t in body["tools"]])
        self.assertNotIn(b"tvly-test", req.data)

    def test_text(self):
        seen = []
        result = read_stream(sse(delta("你好"), delta("世界"), delta(finish="stop")), seen.append)
        self.assertEqual(seen, ["你好", "世界"])
        self.assertEqual(result["content"], "你好世界")

    @patch("llm.urlopen")
    def test_tool_roundtrip(self, http):
        first = sse(delta(tool_calls=[{"index": 0, "id": "c1", "type": "function", "function": {"name": "get_local_time", "arguments": "{"}}]),
                    delta(tool_calls=[{"index": 0, "function": {"arguments": "}"}}]), delta(finish="tool_calls"))
        second = sse(delta("今天"), delta("有时间数据"), delta(finish="stop"))
        http.side_effect = [first, second]
        model = LLM("test-key")
        model.stream = True
        seen = []
        model.on_delta = seen.append
        agent = Agent(model)
        self.assertEqual(agent.ask("今天几号"), "今天有时间数据")
        self.assertEqual(seen, ["今天", "有时间数据"])
        request = json.loads(http.call_args.args[0].data)
        self.assertTrue(request["stream"])
        self.assertEqual(request["messages"][-1]["tool_call_id"], "c1")
        self.assertTrue(json.loads(request["messages"][-1]["content"])["ok"])

    @patch("llm.urlopen")
    def test_nonstream(self, http):
        http.return_value = io.BytesIO(b'{"choices":[{"finish_reason":"stop","message":{"content":"ok"}}]}')
        model = LLM("test-key")
        self.assertEqual(model.chat([], [])["content"], "ok")
        self.assertFalse(json.loads(http.call_args.args[0].data)["stream"])

    def test_native_search_stream_metadata(self):
        calls = [{"index": 0, "calls": [{"type": "deepseek_web_search", "kind": "search", "status": "completed"}]}]
        citations = [{"type": "url_citation", "url_citation": {"url": "https://example.com", "title": "Example"}}]
        statuses = []
        result = read_stream(sse(delta("天气晴。"), delta(finish="stop",
                             server_tool_calls=calls, annotations=citations)),
                             on_status=statuses.append)
        self.assertEqual(statuses, ["server_search"])
        self.assertEqual(result["server_tool_calls"], calls)
        self.assertEqual(result["annotations"], citations)

    @patch("llm.urlopen")
    def test_http_error_shows_provider_business_code(self, http):
        body = json.dumps({
            "error": {"code": "1113", "message": "您的账户已欠费，请充值后重试"}
        }).encode("utf-8")
        http.side_effect = HTTPError(
            "https://open.bigmodel.cn/api/paas/v4/chat/completions",
            429, "Too Many Requests", {}, io.BytesIO(body)
        )
        model = LLM(
            "test-secret", "glm-4.7-flash",
            endpoint="https://open.bigmodel.cn/api/paas/v4/chat/completions",
            protocol="GLM",
        )
        with self.assertRaisesRegex(RuntimeError, "HTTP 429.*1113.*账户已欠费"):
            model.chat([], [])

    def test_provider_error_details_redact_credentials(self):
        body = json.dumps({
            "error": {
                "code": 1302,
                "message": "Bearer test-secret-token 请求受限"
            }
        }).encode("utf-8")
        code, message = _provider_error_details(body, "test-secret-token")
        self.assertEqual(code, "1302")
        self.assertNotIn("test-secret-token", message)
        self.assertNotIn("Bearer", message)
        self.assertIn("请求受限", message)

    def test_interruption(self):
        for response in (sse(delta("partial"), done=False), sse(delta(finish="length")),
                         sse(delta(finish="tool_calls"))):
            with self.assertRaises(RuntimeError):
                read_stream(response)

    def test_multiple_calls(self):
        result = read_stream(sse(delta(tool_calls=[
            {"index": 1, "id": "b", "function": {"name": "web_search", "arguments": '{"query":'}},
            {"index": 0, "id": "a", "function": {"name": "get_local_time", "arguments": "{}"}}]),
            delta(tool_calls=[{"index": 1, "function": {"arguments": '"天气"}'}}]), delta(finish="tool_calls")))
        self.assertEqual([c["id"] for c in result["tool_calls"]], ["a", "b"])
        self.assertEqual(json.loads(result["tool_calls"][1]["function"]["arguments"]), {"query": "天气"})
