"""Runtime API settings. Credentials stay in memory only."""
from dataclasses import dataclass, field, replace
from urllib.parse import urlsplit

DEEPSEEK_CHAT = "https://api.deepseek.com/chat/completions"
DEEPSEEK_SEARCH = "https://api.deepseek.com/v1/tools/search"
TAVILY_SEARCH = "https://api.tavily.com/search"
MODELSCOPE = "魔搭 ModelScope"
MODEL_PRESETS = {
    "DeepSeek": (DEEPSEEK_CHAT, "deepseek-flash"),
    "GLM": ("https://open.bigmodel.cn/api/paas/v4/chat/completions", "glm-4.7-flash"),
    MODELSCOPE: ("https://api-inference.modelscope.cn/v1/chat/completions", "Qwen/Qwen3-8B"),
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
        if name == "image_search":
            return self.protocol == SEARCH_TAVILY and bool(self.api_key)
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
    # Keep credentials for every provider so switching dropdowns never discards input.
    model_profiles: dict = field(default_factory=dict, repr=False)
    search_profiles: dict = field(default_factory=dict, repr=False)

    def _validate_profiles(self):
        if not isinstance(self.model_profiles, dict) or not isinstance(self.search_profiles, dict):
            raise ValueError("API 配置档案格式无效")
        for provider, profile in self.model_profiles.items():
            if provider not in MODEL_PRESETS or not isinstance(profile, dict):
                raise ValueError("主模型配置档案无效")
            endpoint = profile.get("endpoint", MODEL_PRESETS[provider][0])
            model = profile.get("model", MODEL_PRESETS[provider][1])
            key = profile.get("api_key", "")
            if not all(isinstance(value, str) for value in (endpoint, model, key)):
                raise ValueError("主模型配置档案字段无效")
            if endpoint:
                validate_url(endpoint)
        for provider, profile in self.search_profiles.items():
            if provider not in SEARCH_PRESETS or not isinstance(profile, dict):
                raise ValueError("搜索配置档案无效")
            endpoint = profile.get("endpoint", SEARCH_PRESETS[provider])
            key = profile.get("api_key", "")
            if not isinstance(endpoint, str) or not isinstance(key, str):
                raise ValueError("搜索配置档案字段无效")
            if provider != SEARCH_DEEPSEEK_NATIVE and endpoint:
                validate_url(endpoint)

    def validate(self):
        if self.protocol not in MODEL_PRESETS:
            raise ValueError("不支持的模型协议")
        validate_url(self.endpoint)
        if not self.model:
            raise ValueError("请输入模型名称")
        self.search.validate()
        self._validate_profiles()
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
