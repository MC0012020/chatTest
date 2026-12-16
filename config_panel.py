"""Modal API settings with one selectable search backend."""
import tkinter as tk
from tkinter import ttk
from api_config import (
    APIConfig, MODEL_PRESETS, SEARCH_PRESETS, SearchConfig,
    SEARCH_DEEPSEEK_NATIVE, SEARCH_DEEPSEEK_API,
)


class ConfigDialog(tk.Toplevel):
    def __init__(self, parent, config):
        super().__init__(parent)
        self.withdraw()
        self.title("API 配置")
        self.transient(parent)
        self.resizable(True, False)
        self.result = None
        self.secret_entries = []
        self.model_protocol = tk.StringVar(self, value=config.protocol)
        self.model_url = tk.StringVar(self, value=config.endpoint)
        self.model_name = tk.StringVar(self, value=config.model)
        self.model_key = tk.StringVar(self, value=config.api_key)
        search = config.search
        self.search_protocol = tk.StringVar(self, value=search.protocol)
        self.search_url = tk.StringVar(self, value=search.endpoint)
        self.search_key = tk.StringVar(self, value=search.api_key)
        self.search_hint = tk.StringVar(self)
        self.show_keys = tk.BooleanVar(self, value=False)

        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        ttk.Label(body, text="API 服务配置", font=("Microsoft YaHei UI", 14, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(body, text="主模型负责对话；搜索服务三选一。配置保存在本机，Windows 会加密保护 API Key。").grid(row=1, column=0, sticky="w", pady=(3, 10))

        main = self.section(body, 2, "01  主模型（必需）")
        self.combo(main, 0, 0, "协议", self.model_protocol, MODEL_PRESETS, self.model_changed)
        self.field(main, 0, 2, "模型", self.model_name)
        self.field(main, 1, 0, "API 地址", self.model_url, span=3)
        self.first_key = self.field(main, 2, 0, "API Key", self.model_key, span=3, secret=True)

        search_box = self.section(body, 3, "02  搜索服务（三选一，可选）")
        self.combo(search_box, 0, 0, "搜索方式", self.search_protocol, SEARCH_PRESETS,
                   lambda event: self.search_changed(event, clear=True))
        self.search_key_entry = self.field(search_box, 0, 2, "搜索 Key", self.search_key, secret=True)
        self.search_url_entry = self.field(search_box, 1, 0, "API 地址", self.search_url, span=3)
        ttk.Label(search_box, textvariable=self.search_hint, wraplength=560).grid(
            row=2, column=0, columnspan=4, sticky="w", pady=(3, 0))

        self.error = tk.StringVar(self)
        ttk.Label(body, textvariable=self.error, foreground="#b42318", wraplength=560).grid(row=4, column=0, sticky="ew", pady=(4, 0))
        footer = ttk.Frame(body)
        footer.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        ttk.Checkbutton(footer, text="显示 Key", variable=self.show_keys, command=self.toggle_keys).pack(side="left")
        ttk.Button(footer, text="确定", command=self.apply).pack(side="right", padx=(8, 0))
        ttk.Button(footer, text="取消", command=self.destroy).pack(side="right")
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda event: self.destroy())
        self.search_changed(clear=False)
        self.update_idletasks()
        width, height = max(650, self.winfo_reqwidth()), self.winfo_reqheight()
        x = max(0, parent.winfo_rootx() + (parent.winfo_width() - width) // 2)
        y = max(0, parent.winfo_rooty() + (parent.winfo_height() - height) // 2)
        x = min(x, max(0, self.winfo_screenwidth() - width))
        y = min(y, max(0, self.winfo_screenheight() - height - 40))
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(width, height)
        self.deiconify()
        self.wait_visibility()
        self.grab_set()
        self.first_key.focus_set()

    def section(self, parent, row, title):
        box = ttk.LabelFrame(parent, text=title, padding=(12, 8))
        box.grid(row=row, column=0, sticky="ew", pady=(0, 8))
        box.columnconfigure(1, weight=1)
        box.columnconfigure(3, weight=1)
        return box

    def field(self, parent, row, col, label, var, span=1, secret=False):
        ttk.Label(parent, text=label, width=9).grid(row=row, column=col, sticky="w", padx=(0, 5))
        widget = ttk.Entry(parent, textvariable=var, width=20, show="*" if secret else "")
        widget.grid(row=row, column=col+1, columnspan=span,
                    sticky="ew", padx=(0, 8 if col == 0 and span == 1 else 0), pady=3)
        if secret:
            self.secret_entries.append(widget)
        return widget

    def combo(self, parent, row, col, label, var, choices, handler):
        ttk.Label(parent, text=label, width=9).grid(row=row, column=col, sticky="w", padx=(0, 5))
        widget = ttk.Combobox(parent, textvariable=var, values=tuple(choices), state="readonly", width=20)
        widget.grid(row=row, column=col+1, sticky="ew", padx=(0, 8), pady=3)
        widget.bind("<<ComboboxSelected>>", handler)

    def model_changed(self, event=None):
        url, name = MODEL_PRESETS[self.model_protocol.get()]
        self.model_url.set(url)
        self.model_name.set(name)
        self.model_key.set("")

    def search_changed(self, event=None, clear=False):
        provider = self.search_protocol.get()
        if provider == SEARCH_DEEPSEEK_NATIVE:
            self.search_url.set("使用主模型 API 地址")
            self.search_key.set("")
            self.search_url_entry.configure(state="disabled")
            self.search_key_entry.configure(state="disabled")
            self.search_hint.set("使用主模型 DeepSeek Key；仅支持官方 DeepSeek API 的 deepseek-flash。")
        else:
            if clear or not self.search_url.get() or self.search_url.get() == "使用主模型 API 地址":
                self.search_url.set(SEARCH_PRESETS[provider])
            self.search_url_entry.configure(state="normal")
            self.search_key_entry.configure(state="normal")
            if provider == SEARCH_DEEPSEEK_API:
                self.search_hint.set("调用 DeepSeek 独立 Search API；主模型为官方 DeepSeek 时，搜索 Key 可留空复用主模型 Key。")
            else:
                self.search_hint.set("调用 Tavily 外部搜索；需要单独填写 Tavily API Key。")
        if clear and provider != SEARCH_DEEPSEEK_NATIVE:
            self.search_key.set("")

    def toggle_keys(self):
        for widget in self.secret_entries:
            widget.configure(show="" if self.show_keys.get() else "*")

    def apply(self):
        try:
            search = SearchConfig(self.search_protocol.get(), self.search_url.get().strip(),
                                  self.search_key.get().strip()).validate()
            config = APIConfig(self.model_protocol.get(), self.model_url.get().strip(),
                               self.model_name.get().strip(), self.model_key.get().strip(), search).validate()
        except ValueError as exc:
            self.error.set(str(exc))
            return
        self.result = config
        self.destroy()
