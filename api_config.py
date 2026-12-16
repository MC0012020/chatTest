""""Runtime API settings. Credentials stay in memory only."""
from dataclasses import dataclass, field, replace
from urllib.parse import urlsplit

DEEPSEEK_CHAT = "https://api.deepseek.com/chat/completions"
DEEPSEEK_SEARCH = "https://api.deepseek.com/v1/tools/search"
TAVILY_SEARCH = "https://api.tavily.com/search"
MODEL_PRESETS = {
    "DeepSeek": (DEEPSEEK_CHAT, "deepseek-flash"),
    "GLM": ("https://open.bigmodel.cn/api/paas/v4/chat/completions", "glm-4.7-flash"),
    "OpenAI compatible": ("https://openrouter.ai/api/v1/chat/completions", ""),
}
SEARCH_DEEPSEEK_API = "DeepSeek Search API（独立）"
SEARCH_DEEPSEEK_NATIVE = "DeepSeek 内置搜索"
SEARCH_TAVILY = "Tavily"
SEARCH_PRESETS = {
    SEARCH_DEEPSEEK_API: DEEPSEEK_SEARCH,
    SEARCH_DEEPSEEK_NATIVE: "",
    SEARCH_TAVILY: TAVILY_SEARCH,
}


def validate_url(url):
    p = urlsplit(url)
    if (not p.hostname or p.username or p.password or p.query or p.fragment
            or not (p.scheme == "https" or
                    (p.scheme == "http" and p.hostname in ("localhost", "127.0.0.1", "::1")))):
        raise ValueError("API 地址须为 HTTPS（本地回环可用 HTTP），不得含密钥或查询参数")
    return url


@dataclass(frozen=True)
class SearchConfig:
    protocol: str = SEARCH_DEEPSEEK_API
    endpoint: str = DEEPSEEK_SEARCH
    api_key: str = field(default="", repr=False)

    def validate(self):
        if self.protocol not in SEARCH_PRESETS:
            raise ValueError("不支持的搜索服务")
        if self.protocol != SEARCH_DEEPSEEK_NATIVE and self.api_key:
            validate_url(self.endpoint)
        return self

    def enabled(self, name):
        if name == "web_search":
            return self.protocol != SEARCH_DEEPSEEK_NATIVE and bool(self.api_key)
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
        if self.search.protocol == SEARCH_DEEPSEEK_NATIVE:
            if (self.protocol != "DeepSeek" or self.model != "deepseek-flash"
                    or self.endpoint != DEEPSEEK_CHAT):
                raise ValueError("DeepSeek 内置搜索仅支持官方 DeepSeek API 的 deepseek-flash")
        return self

    @property
    def effective_search(self):
        if (self.search.protocol == SEARCH_DEEPSEEK_API and not self.search.api_key
                and self.protocol == "DeepSeek" and self.endpoint == DEEPSEEK_CHAT):
            return replace(self.search, api_key=self.api_key)
        return self.search

    @property
    def search_enabled(self):
        return (self.search.protocol == SEARCH_DEEPSEEK_NATIVE
                or bool(self.effective_search.api_key))
