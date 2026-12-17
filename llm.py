"""DeepSeek Chat Completions adapter, including SSE streaming."""
import json
import os
import re
import time
from http.client import HTTPException
from urllib.request import Request, build_opener, HTTPRedirectHandler
from api_config import DEEPSEEK_CHAT, MODEL_PRESETS, validate_url
from urllib.error import HTTPError, URLError
from diagnostics import logger
from context_manager import OUTPUT


class ImageInputRejected(RuntimeError):
    """The endpoint explicitly rejected image content before generation."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def urlopen(request, timeout):
    return build_opener(NoRedirect()).open(request, timeout=timeout)


def check_finish(reason):
    if reason not in ("stop", "tool_calls"):
        raise RuntimeError("模型输出未正常结束：" + str(reason))


def _provider_error_details(body, api_key=""):
    """Extract safe provider error fields without exposing credentials or raw bodies."""
    try:
        payload = json.loads(body.decode("utf-8", errors="replace"))
    except (ValueError, TypeError):
        return None, None

    if not isinstance(payload, dict):
        return None, None
    error = payload.get("error", payload)
    if not isinstance(error, dict):
        return None, None

    code = error.get("code", error.get("error_code"))
    message = error.get("message", error.get("msg", error.get("detail")))
    if code is not None:
        code = str(code)[:32]
    if isinstance(message, str):
        message = message.replace(api_key, "[已隐藏]") if api_key else message
        message = re.sub(r"(?i)bearer\s+[^\s,;]+", "[已隐藏]", message)
        message = re.sub(
            r"(?i)\b(?:sk|tvly)-[a-z0-9._-]{8,}\b",
            "[已隐藏]", message
        )
        message = re.sub(r"[\r\n\t]+", " ", message).strip()[:240]
    else:
        message = None
    return code, message


def read_stream(response, on_delta=None, on_status=None, usage=None):
    """Reassemble text and indexed tool-call fragments before returning."""
    content = []
    reasoning = []
    calls = {}
    server_tool_calls = None
    annotations = None
    finish = None
    done = False
    search_status_sent = False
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
            if usage is not None and isinstance(chunk.get("usage"), dict):
                usage.update(chunk["usage"])
            if chunk.get("error"):
                raise RuntimeError("模型 API 流式响应报错")
            choices = chunk["choices"]
            if not choices:
                continue
            choice = choices[0]
            delta = choice["delta"]
            if "server_tool_calls" in delta:
                server_tool_calls = delta["server_tool_calls"]
                if on_status is not None and not search_status_sent:
                    for step in server_tool_calls or []:
                        if any(call.get("type") == "deepseek_web_search"
                               for call in step.get("calls") or []):
                            on_status("server_search")
                            search_status_sent = True
                            break
            if "annotations" in delta:
                annotations = delta["annotations"]
            if isinstance(delta.get("reasoning_content"), str):
                reasoning.append(delta["reasoning_content"])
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
        if calls and reasoning:
            message["reasoning_content"] = "".join(reasoning)
        if calls:
            message["tool_calls"] = [calls[i] for i in sorted(calls)]
        if server_tool_calls is not None:
            message["server_tool_calls"] = server_tool_calls
        if annotations is not None:
            message["annotations"] = annotations
        return message
    except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        logger.warning("model stream parse failed error_type=%s", type(exc).__name__)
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
        self.on_status = None
        self.debug = None

    @classmethod
    def from_env(cls):
        return cls(os.environ.get("DEEPSEEK_API_KEY", "").strip(),
                   os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"))

    def chat(self, messages, tools):
        self.last_usage = {}
        native = any(tool.get("type") == "deepseek_web_search" for tool in tools)
        if native:
            if (self.protocol != "DeepSeek" or self.model != "deepseek-flash"
                    or self.endpoint != DEEPSEEK_CHAT):
                raise ValueError("DeepSeek 内置搜索仅支持官方 DeepSeek API 的 deepseek-flash")
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "stream": self.stream,
            "max_tokens": OUTPUT,
        }
        if self.protocol in ("DeepSeek", "GLM"):
            mixed = native and any(tool.get("type") == "function" for tool in tools)
            payload["thinking"] = {"type": "enabled" if mixed else "disabled"}
        if self.debug:
            self.debug.emit("请求体 · POST", payload)
        request = Request(
            self.endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + self.api_key,
                     "Content-Type": "application/json"},
            method="POST",
        )
        started = time.monotonic()
        logger.info("model request started protocol=%s model=%s stream=%s",
                    self.protocol, self.model, self.stream)
        try:
            with urlopen(request, timeout=60) as response:
                if self.stream:
                    message = read_stream(response, self.on_delta, self.on_status, self.last_usage)
                else:
                    body = json.loads(response.read())
                    self.last_usage = body.get("usage") or {}
                    choice = body["choices"][0]
                    check_finish(choice["finish_reason"])
                    message = choice["message"]
            logger.info("model request completed protocol=%s model=%s elapsed_ms=%d",
                        self.protocol, self.model,
                        int((time.monotonic() - started) * 1000))
            return message
        except HTTPError as exc:
            if self.debug:
                self.debug.emit("接口错误", {"http_status": exc.code})
            error_body = exc.read(8192)
            provider_code, provider_message = _provider_error_details(
                error_body, self.api_key
            )
            logger.warning(
                "model request failed http_status=%d provider_code=%s provider_message=%s elapsed_ms=%d",
                exc.code, provider_code or "none",
                provider_message or "none",
                int((time.monotonic() - started) * 1000),
            )
            detail = ""
            if provider_code or provider_message:
                detail = "；" + " ".join(
                    part for part in (
                        f"业务码 {provider_code}" if provider_code else "",
                        provider_message or "",
                    ) if part
                )
            message = (provider_message or "").lower()
            if exc.code == 400 and (
                    ("content.type" in message and "text" in message)
                    or re.search(r"(image_url|image input|images?).{0,60}(unsupported|not supported|不支持)|"
                                 r"(does not support|unsupported|不支持).{0,40}(image|图片|图像)", message)):
                raise ImageInputRejected("模型接口不支持图片输入") from None
            raise RuntimeError(f"模型 API HTTP {exc.code}{detail}") from None
        except (URLError, OSError, HTTPException) as exc:
            logger.warning("model request failed error_type=%s elapsed_ms=%d",
                           type(exc).__name__, int((time.monotonic() - started) * 1000))
            raise RuntimeError("模型 API 连接失败或超时，请检查网络") from None
        except RuntimeError as exc:
            logger.warning("model request failed error_type=%s elapsed_ms=%d",
                           type(exc).__name__, int((time.monotonic() - started) * 1000))
            raise
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            logger.warning("model request failed error_type=%s elapsed_ms=%d",
                           type(exc).__name__, int((time.monotonic() - started) * 1000))
            raise RuntimeError("模型 API 响应格式不正确") from None
