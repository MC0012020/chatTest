"""DeepSeek Chat Completions protocol adapter (standard library only)."""
import json
import os
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


class LLM:
    def __init__(self, api_key, model="deepseek-flash"):
        if not api_key:
            raise ValueError("请设置 DEEPSEEK_API_KEY")
        self.api_key = api_key
        self.model = model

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
            "stream": False,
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
                body = json.loads(response.read())
        except HTTPError as exc:
            # Do not print raw requests, authentication or response bodies.
            raise RuntimeError(f"DeepSeek HTTP {exc.code}，检查密钥、余额或限流") from None
        except (URLError, TimeoutError):
            raise RuntimeError("DeepSeek 连接失败或超时，请检查网络") from None
        try:
            choice = body["choices"][0]
            message = choice["message"]
            if choice["finish_reason"] not in ("stop", "tool_calls"):
                raise RuntimeError("模型输出未正常结束：" + str(choice["finish_reason"]))
            return message
        except (KeyError, IndexError, TypeError):
            raise RuntimeError("DeepSeek 响应格式不正确") from None
