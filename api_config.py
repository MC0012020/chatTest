"""Runtime API settings. Credentials are never saved or placed in tool schemas."""
from dataclasses import dataclass, field
from urllib.parse import urlsplit

DEEPSEEK_CHAT = "https://api.deepseek.com/chat/completions"
DEEPSEEK_SEARCH = "https://api.deepseek.com/v1/tools/search"
TAVILY_SEARCH = "https://api.tavily.com/search"
MODEL_PRESETS = {
    "DeepSeek": (DEEPSEEK_CHAT, "deepseek-flash"),
    "GLM": ("https://api.z.ai/api/paas/v4/chat/completions", "glm-4.7-flash"),
    "OpenAI compatible": ("https://openrouter.ai/api/v1/chat/completions", ""),
}
SEARCH_PRESETS = {"DeepSeek Search": DEEPSEEK_SEARCH, "Tavily Search": TAVILY_SEARCH}


def validate_url(url):
    p = urlsplit(url)
    if (not p.hostname or p.username or p.password or p.query or p.fragment
            or not (p.scheme == "https" or
                    (p.scheme == "http" and p.hostname in ("localhost", "127.0.0.1", "::1")))):
        raise ValueError("API 地址须为 HTTPS（本地回环可用 HTTP），不得含密钥或查询参数")
    return url


@dataclass(frozen=True)
class SearchConfig:
    protocol: str = "DeepSeek Search"
    endpoint: str = DEEPSEEK_SEARCH
    api_key: str = field(default="", repr=False)
    answer_endpoint: str = DEEPSEEK_CHAT
    answer_model: str = "deepseek-flash"
    answer_key: str = field(default="", repr=False)

    def validate(self):
        if self.protocol not in SEARCH_PRESETS:
            raise ValueError("不支持的搜索协议")
        if self.api_key:
            validate_url(self.endpoint)
        if self.answer_key:
            validate_url(self.answer_endpoint)
            if not self.answer_model:
                raise ValueError("请输入综合搜索模型名称")
        return self

    def enabled(self, name):
        if name == "web_search":
            return bool(self.api_key)
        if name == "web_search_answer":
            return bool(self.answer_key)
        return True


@dataclass(frozen=True)
class APIConfig:
    protocol: str = "DeepSeek"
    endpoint: str = DEEPSEEK_CHAT
    model: str = "deepseek-flash"
    api_key: str = field(default="", repr=False)
    search: SearchConfig = field(default_factory=SearchConfig)

    def validate(self):
        if self.protocol not in MODEL_PRESETS:
            raise ValueError("不支持的模型协议")
        validate_url(self.endpoint)
        if not self.model:
            raise ValueError("请输入模型名称")
        self.search.validate()
        return self
