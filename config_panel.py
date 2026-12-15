"""Collapsible in-window API configuration panel."""
import tkinter as tk
from tkinter import ttk
from api_config import MODEL_PRESETS, SEARCH_PRESETS, DEEPSEEK_CHAT, DEEPSEEK_SEARCH, SearchConfig, validate_url


class ConfigPanel(ttk.Frame):
    def __init__(self, parent, model_key):
        super().__init__(parent, padding=(0, 4))
        self.model_key = model_key
        self.controls = []
        self.model_protocol = tk.StringVar(value="DeepSeek")
        self.model_url = tk.StringVar(value=DEEPSEEK_CHAT)
        self.model_name = tk.StringVar(value="deepseek-flash")
        self.search_protocol = tk.StringVar(value="DeepSeek Search")
        self.search_url = tk.StringVar(value=DEEPSEEK_SEARCH)
        self.search_key = tk.StringVar()
        self.answer_url = tk.StringVar(value=DEEPSEEK_CHAT)
        self.answer_model = tk.StringVar(value="deepseek-flash")
        self.answer_key = tk.StringVar()
        self.columnconfigure(1, weight=1)
        self.columnconfigure(3, weight=1)

        self.heading(0, "主模型 · Chat Completions")
        self.combo(1, 0, "协议", self.model_protocol, MODEL_PRESETS, self.model_changed)
        self.field(1, 2, "模型", self.model_name)
        self.field(2, 0, "地址", self.model_url, span=3)
        self.heading(3, "独立网页搜索 · Key 留空关闭")
        self.combo(4, 0, "协议", self.search_protocol, SEARCH_PRESETS, self.search_changed)
        self.field(4, 2, "Key", self.search_key, secret=True)
        self.field(5, 0, "地址", self.search_url, span=3)
        self.heading(6, "综合搜索 · DeepSeek 服务端协议 · Key 留空关闭")
        self.field(7, 0, "模型", self.answer_model)
        self.field(7, 2, "Key", self.answer_key, secret=True)
        self.field(8, 0, "地址", self.answer_url, span=3)
        ttk.Label(self, text="各 Key 独立、不保存。综合搜索会额外调用模型。").grid(row=9, column=0, columnspan=4, sticky="w", pady=(4, 0))

    def heading(self, row, text):
        ttk.Label(self, text=text).grid(row=row, column=0, columnspan=4, sticky="w", pady=(5, 1))

    def field(self, row, col, label, var, span=1, secret=False):
        ttk.Label(self, text=label).grid(row=row, column=col, sticky="w", padx=(0, 6))
        widget = ttk.Entry(self, textvariable=var, width=12, show="*" if secret else "")
        widget.grid(row=row, column=col+1, columnspan=span, sticky="ew", padx=(0, 8), pady=2)
        self.controls.append((widget, "normal"))

    def combo(self, row, col, label, var, choices, handler):
        ttk.Label(self, text=label).grid(row=row, column=col, sticky="w", padx=(0, 6))
        widget = ttk.Combobox(self, textvariable=var, values=tuple(choices), state="readonly", width=18)
        widget.grid(row=row, column=col+1, sticky="ew", padx=(0, 8), pady=2)
        widget.bind("<<ComboboxSelected>>", handler)
        self.controls.append((widget, "readonly"))

    def model_changed(self, event=None):
        url, name = MODEL_PRESETS[self.model_protocol.get()]
        self.model_url.set(url)
        self.model_name.set(name)
        self.model_key.delete(0, "end")

    def search_changed(self, event=None):
        self.search_url.set(SEARCH_PRESETS[self.search_protocol.get()])
        self.search_key.set("")

    def set_busy(self, busy):
        for widget, state in self.controls:
            widget.configure(state="disabled" if busy else state)

    def read(self):
        protocol = self.model_protocol.get()
        if protocol not in MODEL_PRESETS:
            raise ValueError("不支持的模型协议")
        endpoint = validate_url(self.model_url.get().strip())
        name = self.model_name.get().strip()
        if not name:
            raise ValueError("请输入模型名称")
        search = SearchConfig(self.search_protocol.get(), self.search_url.get().strip(),
                              self.search_key.get().strip(), self.answer_url.get().strip(),
                              self.answer_model.get().strip(), self.answer_key.get().strip()).validate()
        return protocol, endpoint, name, search
