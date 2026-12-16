"""Desktop chat window; run python gui.py. Standard library only."""
import queue
import threading
import time
import traceback
import tkinter as tk
from tkinter import ttk

from agent import Agent
from llm import LLM
from api_config import APIConfig
from config_panel import ConfigDialog
from config_store import load_config, save_config
from diagnostics import logger

BG = '#eef2f7'
WHITE = '#ffffff'
INK = '#17263b'
MUTED = '#64748b'
BLUE = '#2563eb'
FONT = 'Microsoft YaHei UI'


class ChatWindow:
    def __init__(self, root, llm_factory=LLM):
        self.root = root
        self.llm_factory = llm_factory
        self.agent = None
        self.model_identity = None
        self.config_load_error = ""
        try:
            self.api_config = load_config()
        except (OSError, ValueError, RuntimeError) as exc:
            self.api_config = APIConfig()
            self.config_load_error = str(exc)
            logger.warning("configuration load failed error_type=%s", type(exc).__name__)
        logger.info("GUI started config_restored=%s", bool(self.api_config.api_key))
        self.events = queue.Queue()
        self.busy = False
        self.bubbles = []
        self.scroll_job = None
        self.stream_label = None
        root.title('chatTest | PC 网络助手')
        root.geometry('880x680')
        root.minsize(540, 440)
        root.configure(bg=BG)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1)

        header = tk.Frame(root, bg='#17263b', padx=20, pady=13)
        header.grid(row=0, column=0, sticky='ew')
        tk.Label(header, text='chatTest', bg='#17263b', fg=WHITE,
                 font=(FONT, 17, 'bold')).pack(side='left')
        tk.Label(header, text='PC 网络诊断助手', bg='#17263b', fg='#b8c8df',
                 font=(FONT, 10)).pack(side='left', padx=14)

        settings = tk.Frame(root, bg=WHITE, padx=18, pady=9)
        settings.grid(row=1, column=0, sticky='ew', padx=12, pady=(12, 0))
        settings.columnconfigure(0, weight=1)
        self.config_status = tk.StringVar(value=self.config_summary(self.api_config))
        tk.Label(settings, textvariable=self.config_status, bg=WHITE, fg=MUTED,
                 font=(FONT, 10), anchor='w').grid(row=0, column=0, sticky='ew')
        self.stream_var = tk.BooleanVar(value=True)
        self.stream_check = ttk.Checkbutton(settings, text='流式输出', variable=self.stream_var)
        self.stream_check.grid(row=0, column=1, padx=(8, 12))
        self.reset_button = ttk.Button(settings, text='新会话', command=self.reset)
        self.reset_button.grid(row=0, column=2, padx=(0, 8))
        self.config_button = ttk.Button(settings, text='配置', command=self.open_config)
        self.config_button.grid(row=0, column=3)

        area = tk.Frame(root, bg=BG)
        area.grid(row=2, column=0, sticky='nsew', padx=12, pady=8)
        area.rowconfigure(0, weight=1)
        area.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(area, bg=BG, highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky='nsew')
        scrollbar = ttk.Scrollbar(area, orient='vertical', command=self.canvas.yview)
        scrollbar.grid(row=0, column=1, sticky='ns')
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.history = tk.Frame(self.canvas, bg=BG)
        self.window = self.canvas.create_window(0, 0, anchor='nw', window=self.history)
        self.history.bind('<Configure>', self.update_scrollregion)
        self.canvas.bind('<Configure>', self.resize_history)
        for event in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            root.bind(event, self.scroll)

        composer = tk.Frame(root, bg=WHITE, padx=14, pady=10)
        composer.grid(row=3, column=0, sticky='ew', padx=12, pady=(0, 12))
        composer.columnconfigure(0, weight=1)
        self.entry = tk.Text(composer, height=3, width=1, wrap='word', bg='#f8fafc',
                             fg=INK, insertbackground=INK, font=(FONT, 11),
                             relief='flat', padx=10, pady=8, highlightthickness=1,
                             highlightbackground='#dbe3ed', highlightcolor=BLUE)
        self.entry.grid(row=0, column=0, sticky='ew', padx=(0, 10))
        self.entry.bind('<Return>', self.send)
        self.entry.bind('<Shift-Return>', self.newline)
        self.send_button = tk.Button(composer, text='发送', command=self.send,
                                     bg=BLUE, fg=WHITE, activebackground='#1d4ed8',
                                     activeforeground=WHITE, disabledforeground='#c6d7f8',
                                     relief='flat', padx=20, pady=12, font=(FONT, 11, 'bold'))
        self.send_button.grid(row=0, column=1, sticky='s')
        initial_status = (
            '上次配置读取失败，请重新配置' if self.config_load_error else
            ('已恢复上次配置' if self.api_config.api_key else '就绪 · 请在配置中填写主模型 Key')
        )
        self.status = tk.StringVar(value=initial_status)
        tk.Label(composer, textvariable=self.status, bg=WHITE, fg=MUTED,
                 font=(FONT, 9)).grid(row=1, column=0, sticky='w', pady=(6, 0))
        tk.Label(composer, text='Enter 发送 / Shift+Enter 换行', bg=WHITE, fg=MUTED,
                 font=(FONT, 9)).grid(row=1, column=1, sticky='e', pady=(6, 0))
        self.append('assistant', '你好！我是 PC 网络诊断助手。\n可查询本地时间、流量和采集状态；配置搜索服务后可联网查询。')
        self.entry.focus_set()
        root.after(50, self.poll)

    def config_summary(self, config):
        if not config.api_key:
            return 'API 未配置'
        if config.search_enabled:
            return f'主模型已配置 · 搜索：{config.search.protocol}'
        return '主模型已配置 · 搜索未启用'

    def open_config(self):
        if self.busy:
            return
        dialog = ConfigDialog(self.root, self.api_config)
        self.root.wait_window(dialog)
        if dialog.result is None:
            return
        config = dialog.result
        identity = (config.protocol, config.endpoint, config.model, config.api_key)
        if self.agent is not None and identity != self.model_identity:
            self.agent = None
            self.model_identity = None
            for child in self.history.winfo_children():
                child.destroy()
            self.bubbles.clear()
            self.stream_label = None
            self.append('assistant', '主模型配置已变化，已开启新会话。')
        self.api_config = config
        try:
            save_config(config)
            save_status = '配置已保存'
        except (OSError, ValueError, RuntimeError) as exc:
            logger.warning("configuration save failed error_type=%s", type(exc).__name__)
            save_status = f'配置已应用，但保存失败：{exc}'
        self.config_status.set(self.config_summary(config))
        self.status.set(save_status if config.api_key else f'{save_status} · 请配置主模型 Key')
        self.entry.focus_set()

    def newline(self, event):
        if not self.busy:
            self.entry.insert('insert', '\n')
        return 'break'

    def update_scrollregion(self, event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox('all'))

    def resize_history(self, event):
        self.canvas.itemconfigure(self.window, width=event.width)
        for role, label in self.bubbles:
            label.configure(wraplength=self.bubble_width(role, event.width))

    def bubble_width(self, role, width):
        return max(100, int(width * (0.68 if role == 'user' else 0.78)) - 40)

    def scroll(self, event):
        widget = event.widget
        while widget is not None and widget != self.canvas:
            widget = getattr(widget, 'master', None)
        if widget != self.canvas:
            return
        if getattr(event, 'num', None) in (4, 5):
            delta = -1 if event.num == 4 else 1
        else:
            delta = -int(event.delta / 120) or (-1 if event.delta > 0 else 1)
        self.canvas.yview_scroll(delta, 'units')
        return 'break'

    def append(self, role, text):
        name, color, foreground = {
            'user': ('你', BLUE, WHITE),
            'assistant': ('Agent', WHITE, INK),
            'tool': ('工具调用', '#dfeee9', '#24634f'),
            'error': ('错误', '#fce8e8', '#a83030'),
        }[role]
        row = tk.Frame(self.history, bg=BG)
        row.pack(fill='x', padx=12, pady=6)
        side = 'e' if role == 'user' else 'w'
        tk.Label(row, text=name, bg=BG, fg=MUTED, font=(FONT, 9, 'bold')).pack(anchor=side, pady=(0, 3))
        label = tk.Label(row, text=text, bg=color, fg=foreground, justify='left', anchor='w',
                         font=(FONT, 11 if role in ('user', 'assistant') else 10), padx=14, pady=10,
                         wraplength=self.bubble_width(role, max(480, self.canvas.winfo_width())))
        label.pack(anchor=side)
        label.bind('<Button-3>', lambda event: self.copy_menu(event, label.cget('text')))
        self.bubbles.append((role, label))
        if self.scroll_job is None:
            self.scroll_job = self.root.after_idle(self.scroll_bottom)
        return label

    def copy_menu(self, event, text):
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label='复制消息', command=lambda: self.copy(text))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def copy(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    def scroll_bottom(self):
        self.root.update_idletasks()
        self.scroll_job = None
        self.update_scrollregion()
        self.canvas.yview_moveto(1.0)

    def set_busy(self, busy):
        self.busy = busy
        state = 'disabled' if busy else 'normal'
        for widget in (self.entry, self.send_button, self.reset_button, self.stream_check, self.config_button):
            widget.configure(state=state)
        self.status.set('Agent 正在处理…' if busy else '就绪')
        if not busy:
            self.entry.focus_set()

    def send(self, event=None):
        if self.busy:
            return 'break'
        question = self.entry.get('1.0', 'end-1c').strip()
        if not question:
            return 'break'
        config = self.api_config
        if not config.api_key:
            self.status.set('请先配置主模型 API Key')
            self.open_config()
            return 'break'
        try:
            config.validate()
            protocol, endpoint, model, key, search = config.protocol, config.endpoint, config.model, config.api_key, config.effective_search
            identity = (protocol, endpoint, model, key, search.protocol, search.endpoint, search.api_key)
            if self.agent is None or identity != self.model_identity:
                llm = self.llm_factory(key, model, endpoint=endpoint, protocol=protocol)
                if self.agent is not None:
                    # Never send the previous provider's conversation to a new endpoint.
                    for child in self.history.winfo_children():
                        child.destroy()
                    self.bubbles.clear()
                    self.append('assistant', '主模型配置已变化，已开启新会话。')
                self.agent = Agent(llm, trace=self.trace, search_config=search)
                self.model_identity = identity
            else:
                self.agent.search_config = search
        except ValueError as exc:
            self.status.set(str(exc))
            return 'break'
        self.agent.llm.stream = self.stream_var.get()
        self.agent.llm.on_delta = self.stream_delta
        self.agent.llm.on_status = self.stream_status
        self.stream_label = None
        self.entry.delete('1.0', 'end')
        self.append('user', question)
        self.set_busy(True)
        threading.Thread(target=self.ask, args=(question,), daemon=True).start()
        return 'break'

    def stream_delta(self, text):
        self.events.put(('delta', text))

    def stream_status(self, event):
        if event == "server_search":
            self.events.put(("status", "DeepSeek 正在联网搜索…"))

    def trace(self, name, result):
        if name == "web_search":
            if result.get("state") == "started":
                backend = self.api_config.effective_search.protocol
                self.events.put(("status", f"正在联网搜索（{backend}）…"))
            elif result.get("ok"):
                count = len(result.get("results") or [])
                self.events.put(("status", f"搜索完成（{count}条结果），正在整理…"))
                self.events.put(("tool", f"联网搜索完成 · {count}条结果"))
            else:
                self.events.put(("status", "搜索失败，正在整理可用信息…"))
                self.events.put(("tool", "联网搜索失败"))
            return
        if name == "deepseek_web_search":
            if result.get("ok"):
                self.events.put(("status", "DeepSeek 搜索完成，正在整理…"))
                self.events.put(("tool", "DeepSeek 内置搜索完成"))
            else:
                self.events.put(("tool", "DeepSeek 内置搜索状态异常"))
            return
        self.events.put(('tool', f"{name} · {'成功' if result.get('ok') else '失败'}"))

    def ask(self, question):
        # Worker thread: never access Tk widgets here.
        started = time.monotonic()
        try:
            answer = self.agent.ask(question)
            logger.info("chat completed elapsed_ms=%d",
                        int((time.monotonic() - started) * 1000))
            self.events.put(('assistant', answer))
        except (RuntimeError, ValueError) as exc:
            logger.warning("chat failed error_type=%s elapsed_ms=%d",
                           type(exc).__name__, int((time.monotonic() - started) * 1000))
            self.events.put(('error', str(exc)))
        except Exception as exc:
            stack = "".join(traceback.format_tb(exc.__traceback__))
            logger.error("chat worker failed error_type=%s\n%s", type(exc).__name__, stack)
            self.events.put(('error', '发生未知异常'))

    def append_delta(self, text):
        if self.stream_label is None:
            self.stream_label = self.append('assistant', text)
        else:
            self.stream_label.configure(text=self.stream_label.cget('text') + text)
            if self.scroll_job is None:
                self.scroll_job = self.root.after_idle(self.scroll_bottom)

    def poll(self):
        pending = []
        for _ in range(500):
            try:
                role, text = self.events.get_nowait()
            except queue.Empty:
                break
            if role == 'delta':
                pending.append(text)
                continue
            if pending:
                self.append_delta(''.join(pending))
                pending.clear()
            if role == 'status':
                self.status.set(text)
                continue
            if role == 'assistant' and self.stream_label is not None:
                self.stream_label.configure(text=text)
            else:
                self.append(role, text)
            # Tool events separate model rounds. Final answer must not be duplicated.
            self.stream_label = None
            if role in ('assistant', 'error'):
                self.set_busy(False)
        if pending:
            self.append_delta(''.join(pending))
        self.root.after(50, self.poll)

    def reset(self):
        if self.busy:
            return
        if self.agent is not None:
            self.agent.reset()
        for child in self.history.winfo_children():
            child.destroy()
        self.bubbles.clear()
        self.stream_label = None
        self.entry.delete('1.0', 'end')
        self.append('assistant', '已开启新会话，请输入你的问题。')
        self.status.set('就绪')
        self.entry.focus_set()


def main():
    root = tk.Tk()
    ChatWindow(root)
    root.mainloop()


if __name__ == '__main__':
    main()
