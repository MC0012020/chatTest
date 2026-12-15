"""Desktop chat window; run python gui.py. Standard library only."""
import queue
import threading
import tkinter as tk
from tkinter import ttk

from agent import Agent
from llm import LLM
from config_panel import ConfigPanel

BG = '#eef2f7'
WHITE = '#ffffff'
INK = '#17263b'
MUTED = '#64748b'
BLUE = '#2563eb'
FONT = 'Microsoft YaHei UI'
MODEL = 'deepseek-flash'


class ChatWindow:
    def __init__(self, root, llm_factory=LLM):
        self.root = root
        self.llm_factory = llm_factory
        self.agent = None
        self.model_identity = None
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
        self.model_label = tk.Label(header, text=MODEL, bg='#304563', fg=WHITE,
                 padx=10, pady=4, font=(FONT, 10))
        self.model_label.pack(side='right')

        settings = tk.Frame(root, bg=WHITE, padx=18, pady=9)
        settings.grid(row=1, column=0, sticky='ew', padx=12, pady=(12, 0))
        settings.columnconfigure(1, weight=1)
        tk.Label(settings, text='模型 Key', bg=WHITE, fg=INK,
                 font=(FONT, 10, 'bold')).grid(row=0, column=0, padx=(0, 10))
        self.key = ttk.Entry(settings, show='*', font=(FONT, 11))
        self.key.grid(row=0, column=1, sticky='ew', ipady=4)
        self.show_key = tk.BooleanVar(value=False)
        ttk.Checkbutton(settings, text='显示', variable=self.show_key,
                        command=self.toggle_key).grid(row=0, column=2, padx=8)
        self.reset_button = ttk.Button(settings, text='新会话', command=self.reset)
        self.stream_var = tk.BooleanVar(value=True)
        self.stream_check = ttk.Checkbutton(settings, text='流式输出', variable=self.stream_var)
        self.stream_check.grid(row=0, column=3, padx=(0, 8))
        self.reset_button.grid(row=0, column=4)
        self.config_button = ttk.Button(settings, text='配置 ▾', command=self.toggle_config)
        self.config_button.grid(row=0, column=5, padx=(6, 0))
        tk.Label(settings, text='Key 仅在本次运行中使用；本地诊断数据按需发送给所选模型。',
                 bg=WHITE, fg=MUTED, font=(FONT, 9), anchor='w').grid(row=1, column=0, columnspan=6, sticky='ew', pady=(6, 0))
        self.config_panel = ConfigPanel(settings, self.key)
        self.config_panel.grid(row=2, column=0, columnspan=6, sticky='ew')
        self.config_panel.grid_remove()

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
        self.status = tk.StringVar(value='就绪 · 请输入 API Key')
        tk.Label(composer, textvariable=self.status, bg=WHITE, fg=MUTED,
                 font=(FONT, 9)).grid(row=1, column=0, sticky='w', pady=(6, 0))
        tk.Label(composer, text='Enter 发送 / Shift+Enter 换行', bg=WHITE, fg=MUTED,
                 font=(FONT, 9)).grid(row=1, column=1, sticky='e', pady=(6, 0))
        self.append('assistant', '你好！我是 PC 网络诊断助手。\n可查询本地时间、流量和采集状态；配置搜索服务后可联网查询。')
        self.key.focus_set()
        root.after(50, self.poll)

    def toggle_config(self):
        if self.config_panel.winfo_manager():
            self.config_panel.grid_remove()
            self.config_button.configure(text='配置 ▾')
            self.root.minsize(540, 440)
        else:
            self.config_panel.grid()
            self.config_button.configure(text='配置 ▴')
            self.root.update_idletasks()
            height = max(680, self.config_panel.winfo_reqheight() + 390)
            self.root.minsize(680, height)
            if self.root.winfo_height() < height or self.root.winfo_width() < 680:
                self.root.geometry(f"{max(680, self.root.winfo_width())}x{max(height, self.root.winfo_height())}")

    def toggle_key(self):
        self.key.configure(show='' if self.show_key.get() else '*')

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
        for widget in (self.key, self.entry, self.send_button, self.reset_button, self.stream_check, self.config_button):
            widget.configure(state=state)
        self.config_panel.set_busy(busy)
        self.status.set('Agent 正在处理…' if busy else '就绪')
        if not busy:
            self.entry.focus_set()

    def send(self, event=None):
        if self.busy:
            return 'break'
        question = self.entry.get('1.0', 'end-1c').strip()
        if not question:
            return 'break'
        key = self.key.get().strip()
        if not key:
            self.status.set('请先在顶部输入 API Key')
            self.key.focus_set()
            return 'break'
        try:
            protocol, endpoint, model, search = self.config_panel.read()
            identity = (protocol, endpoint, model, key)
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
        self.model_label.configure(text=model)
        if self.config_panel.winfo_manager():
            self.toggle_config()
        self.agent.llm.stream = self.stream_var.get()
        self.agent.llm.on_delta = self.stream_delta
        self.stream_label = None
        self.entry.delete('1.0', 'end')
        self.append('user', question)
        self.set_busy(True)
        threading.Thread(target=self.ask, args=(question,), daemon=True).start()
        return 'break'

    def stream_delta(self, text):
        self.events.put(('delta', text))

    def trace(self, name, result):
        self.events.put(('tool', f"{name} · {'成功' if result.get('ok') else '失败'}"))

    def ask(self, question):
        # Worker thread: never access Tk widgets here.
        try:
            self.events.put(('assistant', self.agent.ask(question)))
        except (RuntimeError, ValueError) as exc:
            self.events.put(('error', str(exc)))
        except Exception:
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
