"""DeepSeek Chat Completions adapter, including SSE streaming."""
import json
import os
from http.client import HTTPException
from urllib.request import Request, build_opener, HTTPRedirectHandler
from api_config import DEEPSEEK_CHAT, MODEL_PRESETS, validate_url
from urllib.error import HTTPError, URLError


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def urlopen(request, timeout):
    return build_opener(NoRedirect()).open(request, timeout=timeout)


def check_finish(reason):
    if reason not in ("stop", "tool_calls"):
        raise RuntimeError("模型输出未正常结束：" + str(reason))


def read_stream(response, on_delta=None):
    """Reassemble text and indexed tool-call fragments before returning."""
    content = []
    calls = {}
    server_tool_calls = None
    annotations = None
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
                raise RuntimeError("模型 API 流式响应报错")
            choices = chunk["choices"]
            if not choices:
                continue
            choice = choices[0]
            delta = choice["delta"]
            if "server_tool_calls" in delta:
                server_tool_calls = delta["server_tool_calls"]
            if "annotations" in delta:
                annotations = delta["annotations"]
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
        if server_tool_calls is not None:
            message["server_tool_calls"] = server_tool_calls
        if annotations is not None:
            message["annotations"] = annotations
        return message
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        raise RuntimeError("模型 API 流式响应格式不正确") from None


class LLM:
    def __init__(self, api_key, model="deepseek-flash", *, endpoint=DEEPSEEK_CHAT, protocol="DeepSeek"):
        if not api_key:
            raise ValueError("请输入主模型 API Key")
        if protocol not in MODEL_PRESETS:
            raise ValueError("不支持的模型协议")
        self.endpoint = validate_url(endpoint)
        self.protocol = protocol
        self.api_key = api_key
        self.model = model
        self.stream = False
        self.on_delta = None

    @classmethod
    def from_env(cls):
        return cls(os.environ.get("DEEPSEEK_API_KEY", "").strip(),
                   os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"))

    def chat(self, messages, tools):
        if any(tool.get("type") == "deepseek_web_search" for tool in tools):
            if (self.protocol != "DeepSeek" or self.model != "deepseek-flash"
                    or self.endpoint != DEEPSEEK_CHAT):
                raise ValueError("DeepSeek 内置搜索仅支持官方 DeepSeek API 的 deepseek-flash")
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "stream": self.stream,
            "max_tokens": 2048,
        }
        if self.protocol in ("DeepSeek", "GLM"):
            payload["thinking"] = {"type": "disabled"}
        request = Request(
            self.endpoint,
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
            raise RuntimeError(f"模型 API HTTP {exc.code}，检查密钥、余额或限流") from None
        except (URLError, OSError, HTTPException):
            raise RuntimeError("模型 API 连接失败或超时，请检查网络") from None
        except (ValueError, KeyError, IndexError, TypeError):
            raise RuntimeError("模型 API 响应格式不正确") from None
