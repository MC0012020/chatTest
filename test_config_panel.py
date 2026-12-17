import unittest

from api_config import (
    MODEL_PRESETS, MODELSCOPE, SEARCH_PRESETS, SEARCH_DEEPSEEK_API,
    SEARCH_DEEPSEEK_NATIVE, SEARCH_TAVILY,
)
from config_panel import ConfigDialog


class FakeVar:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class FakeWidget:
    def __init__(self):
        self.options = {}

    def configure(self, **kwargs):
        self.options.update(kwargs)


class ConfigPanelTests(unittest.TestCase):
    def test_model_values_survive_provider_switches(self):
        dialog = object.__new__(ConfigDialog)
        dialog._active_model_protocol = "DeepSeek"
        dialog.model_protocol = FakeVar("GLM")
        dialog.model_url = FakeVar(MODEL_PRESETS["DeepSeek"][0])
        dialog.model_name = FakeVar(MODEL_PRESETS["DeepSeek"][1])
        dialog.model_key = FakeVar("deepseek-key")
        dialog.model_profiles = {}

        dialog.model_changed()
        self.assertEqual(dialog.model_profiles["DeepSeek"]["api_key"], "deepseek-key")
        self.assertEqual(dialog.model_url.get(), MODEL_PRESETS["GLM"][0])
        self.assertEqual(dialog.model_name.get(), MODEL_PRESETS["GLM"][1])
        self.assertEqual(dialog.model_key.get(), "")

        dialog.model_url.set("https://open.bigmodel.cn/api/paas/v4/chat/completions")
        dialog.model_name.set("glm-custom")
        dialog.model_key.set("glm-key")
        dialog.model_protocol.set(MODELSCOPE)
        dialog.model_changed()
        self.assertEqual(dialog.model_key.get(), "")
        self.assertEqual(dialog.model_name.get(), "Qwen/Qwen3-8B")
        self.assertEqual(dialog.model_url.get(), "https://api-inference.modelscope.cn/v1/chat/completions")
        dialog.model_key.set("ms-test")
        dialog.model_protocol.set("DeepSeek")
        dialog.model_changed()
        self.assertEqual(dialog.model_key.get(), "deepseek-key")

        dialog.model_protocol.set("GLM")
        dialog.model_changed()
        self.assertEqual(dialog.model_url.get(), "https://open.bigmodel.cn/api/paas/v4/chat/completions")
        self.assertEqual(dialog.model_name.get(), "glm-custom")
        self.assertEqual(dialog.model_key.get(), "glm-key")
        dialog.model_protocol.set(MODELSCOPE)
        dialog.model_changed()
        self.assertEqual(dialog.model_key.get(), "ms-test")

    def test_search_values_survive_provider_switches(self):
        dialog = object.__new__(ConfigDialog)
        dialog._active_search_protocol = SEARCH_TAVILY
        dialog.search_protocol = FakeVar(SEARCH_DEEPSEEK_NATIVE)
        dialog.search_url = FakeVar(SEARCH_PRESETS[SEARCH_TAVILY])
        dialog.search_key = FakeVar("tavily-key")
        dialog.search_profiles = {}
        dialog.search_url_entry = FakeWidget()
        dialog.search_key_entry = FakeWidget()
        dialog.search_hint = FakeVar()

        dialog.search_changed()
        self.assertEqual(dialog.search_profiles[SEARCH_TAVILY]["api_key"], "tavily-key")
        self.assertEqual(dialog.search_url.get(), "使用主模型 API 地址")
        self.assertEqual(dialog.search_key_entry.options["state"], "disabled")

        dialog.search_protocol.set(SEARCH_DEEPSEEK_API)
        dialog.search_changed()
        self.assertEqual(dialog.search_url.get(), SEARCH_PRESETS[SEARCH_DEEPSEEK_API])
        self.assertEqual(dialog.search_key.get(), "")

        dialog.search_url.set("https://api.tavily.com/search")
        dialog.search_key.set("deepseek-search-key")
        dialog.search_protocol.set(SEARCH_TAVILY)
        dialog.search_changed()
        self.assertEqual(dialog.search_key.get(), "tavily-key")
        self.assertEqual(dialog.search_url.get(), SEARCH_PRESETS[SEARCH_TAVILY])


if __name__ == "__main__":
    unittest.main()
