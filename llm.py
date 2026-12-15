"""DeepSeek Chat Completions adapter, including SSE streaming."""
import json
import os
from http.client import HTTPException
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


def check_finish(reason):
    if reason not in ("stop", "tool_calls"):
        raise RuntimeError("模型输出未正常结束：" + str(reason))


def read_stream(response, on_delta=None):
    """Reassemble text and indexed tool-call fragments before returning."""
    content = []
    calls = {}
    finish = None
    done = False
    try:
        for line in response:
            line = line.decode("utf-8").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                done = True
                break
            chunk = json.loads(data)
            if chunk.get("error"):
                raise RuntimeError("DeepSeek 流式响应报错")
            choices = chunk["choices"]
            if not choices:
                continue
            choice = choices[0]
            delta = choice["delta"]
            text = delta.get("content")
            if text:
                if not isinstance(text, str):
                    raise ValueError("invalid content")
                content.append(text)
                if on_delta is not None:
                    on_delta(text)
            for part in delta.get("tool_calls") or []:
                i = part["index"]
                if type(i) is not int or not 0 <= i < 8:
                    raise ValueError("invalid tool index")
                call = calls.setdefault(i, {"id": "", "type": "function",
                    "function": {"name": "", "arguments": ""}})
                if part.get("type", "function") != "function":
                    raise ValueError("invalid tool type")
                if part.get("id"):
                    call["id"] += part["id"]
                for key in ("name", "arguments"):
                    value = (part.get("function") or {}).get(key)
                    if value is not None:
                        call["function"][key] += value
            if choice.get("finish_reason") is not None:
                finish = choice["finish_reason"]
                check_finish(finish)
        if not done or finish is None:
            raise RuntimeError("模型流式响应中断，未收到结束标记")
        if bool(calls) != (finish == "tool_calls") or sorted(calls) != list(range(len(calls))):
            raise ValueError("inconsistent tool calls")
        message = {"role": "assistant", "content": "".join(content) or None}
        if calls:
            message["tool_calls"] = [calls[i] for i in sorted(calls)]
        return message
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        raise RuntimeError("DeepSeek 流式响应格式不正确") from None


class LLM:
    def __init__(self, api_key, model="deepseek-flash"):
        if not api_key:
            raise ValueError("请设置 DEEPSEEK_API_KEY")
        self.api_key = api_key
        self.model = model
        self.stream = False
        self.on_delta = None

    @classmethod
    def from_env(cls):
        return cls(os.environ.get("DEEPSEEK_API_KEY", "").strip(),
                   os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"))

    def chat(self, messages, tools):
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "thinking": {"type": "disabled"},
            "stream": self.stream,
            "max_tokens": 2048,
        }
        request = Request(
            "https://api.deepseek.com/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + self.api_key,
                     "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=60) as response:
                if self.stream:
                    return read_stream(response, self.on_delta)
                body = json.loads(response.read())
            choice = body["choices"][0]
            check_finish(choice["finish_reason"])
            return choice["message"]
        except HTTPError as exc:
            raise RuntimeError(f"DeepSeek HTTP {exc.code}，检查密钥、余额或限流") from None
        except (URLError, OSError, HTTPException):
            raise RuntimeError("DeepSeek 连接失败或超时，请检查网络") from None
        except (ValueError, KeyError, IndexError, TypeError):
            raise RuntimeError("DeepSeek 响应格式不正确") from None
