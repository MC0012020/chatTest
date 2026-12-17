"""Desktop chat window; run python gui.py. Standard library only."""
import queue
import re
import threading
import time
import traceback
import webbrowser
import tkinter as tk
from tkinter import ttk
from urllib.parse import urlsplit

from agent import Agent
from native_search import KINDS
from debug_view import Inspector, TurnDebug
from llm import LLM
from api_config import APIConfig
from config_panel import ConfigDialog
from config_store import load_config, save_config
from diagnostics import logger
from reply_view import Reply
from web_content import thumbnail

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
        root.title('chatTest v1.0 | PC 网络助手')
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
        self.inspector = Inspector(root)
        ttk.Button(header, text="开发者调试", command=self.inspector.open).pack(side="right", padx=12)
        self.stream_var = tk.BooleanVar(value=False)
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
        self.append('assistant', '你好！我是 PC 网络诊断助手。\n可以查实时网速、今日流量、近 90 天内的程序流量排名和采集状态。配置搜索服务后可联网查询。')
        self.entry.focus_set()
        root.after(50, self.poll)

    def config_summary(self, config):
        if not config.api_key:
            return 'API 未配置'
        search = config.search.protocol if config.search_enabled else '未启用'
        return f'{config.model} · {urlsplit(config.endpoint).hostname} · 搜索：{search}'

    @staticmethod
    def session_identity(config):
        return config.protocol, config.endpoint, config.model, config.api_key

    def open_config(self):
        if self.busy:
            return
        dialog = ConfigDialog(self.root, self.api_config)
        self.root.wait_window(dialog)
        if dialog.result is None:
            return
        config = dialog.result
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
            width = self.bubble_width(role, event.width)
            if isinstance(label, Reply):
                label.resize(width)
            else:
                label.configure(wraplength=width)

    def bubble_width(self, role, width):
        if role == 'assistant':
            return max(100, min(880, width - 66))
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

    def append(self, role, text, streaming=False):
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
        width = self.bubble_width(role, max(480, self.canvas.winfo_width()))
        if role == 'assistant' and not streaming:
            label = Reply(row, text, width, self.copy_menu, self.load_card)
        else:
            label = tk.Label(row, text=text, bg=color, fg=foreground, justify='left', anchor='w',
                             font=(FONT, 11 if role in ('user', 'assistant') else 10), padx=14, pady=10,
                             wraplength=width)
            label.bind('<Button-3>', lambda event: self.copy_menu(event, label.cget('text')))
        label.pack(anchor=side)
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
            identity = self.session_identity(config)
            if self.agent is None or identity != self.model_identity:
                llm = self.llm_factory(key, model, endpoint=endpoint, protocol=protocol)
                if self.agent is None:
                    self.agent = Agent(llm, trace=self.trace, search_config=search)
                else:
                    self.agent.switch_model(llm)
                self.model_identity = identity
            self.agent.search_config = search
        except ValueError as exc:
            self.status.set(str(exc))
            return 'break'
        self.inspector.begin(question)
        self.agent.debug = TurnDebug(lambda row: self.events.put(("debug", row)))
        self.pending_galleries = []
        self.stream_buffer = ""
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
        if name in ("web_fetch", "image_search"):
            title = "读取网页正文" if name == "web_fetch" else "搜索图片"
            if result.get("state") == "started":
                self.events.put(("status", f"正在{title}…"))
            elif not result.get("ok"):
                self.events.put(("tool", f"{title}失败 · {result.get('error', '请稍后重试')}"))
            elif name == "web_fetch" and "results" in result:
                count = sum(bool(r.get("read")) for r in result["results"])
                self.events.put(("tool", f"已读取 {count} 篇正文"))
                if result.get("images"):
                    self.events.put(("pictures", result["images"]))
            elif name == "web_fetch":
                self.events.put(("tool", f"已读取网页 · {result.get('title') or urlsplit(result['url']).hostname}"))
            elif result.get("images"):
                self.events.put(("pictures", result["images"]))
            else:
                self.events.put(("tool", "未找到相关图片"))
            return
        if name == "web_search":
            if result.get("state") == "started":
                backend = self.api_config.effective_search.protocol
                self.events.put(("status", f"正在联网搜索（{backend}）…"))
            elif result.get("ok"):
                count = len(result.get("results") or [])
                self.events.put(("status", f"搜索完成（{count}条结果），正在整理…"))
                read = sum(bool(r.get("read")) for r in result["results"])
                self.events.put(("tool", f"联网搜索完成 · {count} 条结果 · 已读 {read} 篇正文"))
                if result.get("images"):
                    self.events.put(("pictures", result["images"]))
            else:
                self.events.put(("status", "搜索失败，正在整理可用信息…"))
                self.events.put(("tool", "联网搜索失败"))
            return
        if name == "native_gallery":
            self.events.put(("pictures", result["images"]))
            return
        if name in ("deepseek_web_search", "deepseek_read_url"):
            label = KINDS.get(result.get("kind"), "内置搜索")
            state = "完成" if result.get("ok") else "失败"
            self.events.put(("tool", f"DeepSeek {label}{state}"))
            return
        self.events.put(('tool', f"{name} · {'成功' if result.get('ok') else '失败'}"))

    def show_images(self, pictures):
        heading = "网页配图 · 点击标题阅读来源" if pictures[0].get("source") else "相关配图 · 点击查看原图"
        label = self.append("tool", heading)
        gallery = tk.Frame(label.master, bg=BG)
        gallery.pack(anchor="w", pady=(5, 0))
        def layout(event=None):
            cols = max(1, (event.width if event else self.canvas.winfo_width() - 24) // 204)
            for i, card in enumerate(gallery.winfo_children()):
                card.grid(row=i // cols, column=i % cols, padx=(0, 8), pady=3)
        label.master.bind("<Configure>", layout, add="+")
        for pic in pictures:
            url = pic["url"]
            card = tk.Frame(gallery, width=196, height=191, bg=WHITE)
            card.grid_propagate(False)
            card.grid_columnconfigure(0, weight=1)
            card.grid_rowconfigure(0, weight=1)
            preview = tk.Label(card, bg=WHITE, fg=MUTED, text="加载中…", cursor="hand2")
            preview.grid(row=0, column=0, sticky="nsew")
            link = pic.get("source", url)
            caption = pic.get("title") or pic.get("description") or urlsplit(link).hostname
            prefix = f"图{pic['number']} " if "number" in pic else ""
            source = tk.Label(card, bg=WHITE, fg=BLUE, text=prefix + caption[:23], wraplength=184,
                              font=(FONT, 9), cursor="hand2", width=22, pady=6)
            source.grid(row=1, column=0)
            preview.bind("<Button-1>", lambda e, u=url: webbrowser.open(u))
            source.bind("<Button-1>", lambda e, u=link: webbrowser.open(u))
            threading.Thread(target=self.load_image, args=(preview, url, pic.get("preview")), daemon=True).start()
        layout()

    def load_card(self, preview, pic):
        threading.Thread(target=self.load_image, args=(preview, pic["url"], pic.get("preview"), True),
                         daemon=True).start()

    def load_image(self, preview, url, raw=None, card=False):
        if card:
            from io import BytesIO
            try:
                from PIL import Image, ImageOps
                with Image.open(BytesIO(raw or thumbnail(url))) as im:
                    im.thumbnail((108, 108))
                    buf = BytesIO()
                    ImageOps.pad(im, (108, 108), color="#f5f7fa").save(buf, format="PNG")
                    raw = buf.getvalue()
            except (ImportError, OSError, ValueError, TypeError):
                raw = None
            self.events.put(("card_preview", (preview, raw)))
            return
        self.events.put(("thumbnail", (preview, raw or thumbnail(url))))

    def ask(self, question):
        # Worker thread: never access Tk widgets here.
        started = time.monotonic()
        try:
            answer = self.agent.ask(question)
            logger.info("chat completed elapsed_ms=%d",
                        int((time.monotonic() - started) * 1000))
            outcome = ('assistant', answer)
        except (RuntimeError, ValueError) as exc:
            logger.warning("chat failed error_type=%s elapsed_ms=%d",
                           type(exc).__name__, int((time.monotonic() - started) * 1000))
            outcome = ('error', str(exc))
        except Exception as exc:
            stack = "".join(traceback.format_tb(exc.__traceback__))
            logger.error("chat worker failed error_type=%s\n%s", type(exc).__name__, stack)
            outcome = ('error', '发生未知异常')
        self.events.put(('outcome', (*outcome, self.agent.stats)))

    def show_stats(self, parent, stats):
        link = tk.Label(parent, bg=BG, fg=MUTED, cursor="hand2", font=(FONT, 9))
        link.pack(anchor="w", pady=(4, 0))
        detail = tk.Label(parent, text=stats.details(), bg="#e4edf8", fg=INK,
                          justify="left", padx=10, pady=7, font=(FONT, 9))
        def toggle(event=None):
            opened = detail.winfo_manager() == "pack"
            if opened:
                detail.pack_forget()
            else:
                detail.pack(anchor="w", pady=3)
            link.configure(text=stats.headline() + ("  ▸ 调用详情" if opened else "  ▾ 收起"))
            self.root.after_idle(self.update_scrollregion)
        link.configure(text=stats.headline() + "  ▸ 调用详情")
        link.bind("<Button-1>", toggle)
        parent.bind("<Configure>", lambda e: detail.configure(wraplength=max(100, e.width - 28)), add="+")

    def append_delta(self, text):
        self.stream_buffer = (self.stream_buffer if self.stream_label is not None else "") + text
        shown = re.sub(r"\[\[卡片:[\d:]+\]\]\s*", "", self.stream_buffer)
        shown = re.sub(r"\[\[卡片[:\d\]]*$", "", shown)
        if self.stream_label is None:
            self.stream_label = self.append('assistant', shown, streaming=True)
        else:
            self.stream_label.configure(text=shown)
            if self.scroll_job is None:
                self.scroll_job = self.root.after_idle(self.scroll_bottom)

    def poll(self):
        pending = []
        for _ in range(500):
            try:
                role, text = self.events.get_nowait()
            except queue.Empty:
                break
            if role == "debug":
                self.inspector.add(text)
                continue
            if role == 'delta':
                pending.append(text)
                continue
            if pending:
                self.append_delta(''.join(pending))
                pending.clear()
            if role == 'status':
                self.status.set(text)
                continue
            if role in ("thumbnail", "card_preview"):
                preview, data = text
                if preview.winfo_exists():
                    if data:
                        preview.photo = tk.PhotoImage(master=preview, data=data, format="png")
                        preview.configure(image=preview.photo, text="")
                    elif role == "card_preview":
                        preview.caption.destroy()
                        preview.destroy()
                    else:
                        preview.configure(text="预览不可用，点击查看原图")
                continue
            if role == "pictures":
                self.pending_galleries.append(text)
                continue
            stats = None
            if role == 'outcome':
                role, text, stats = text
            if role == 'assistant' and self.stream_label is not None:
                old = self.stream_label
                reply = Reply(old.master, text, self.bubble_width(role, self.canvas.winfo_width()), self.copy_menu, self.load_card)
                self.bubbles[self.bubbles.index((role, old))] = (role, reply)
                old.destroy()
                reply.pack(anchor='w')
                if self.scroll_job is None:
                    self.scroll_job = self.root.after_idle(self.scroll_bottom)
            else:
                self.append(role, text)
            if stats is not None:
                self.show_stats(self.bubbles[-1][1].master, stats)
                for gallery in self.pending_galleries:
                    if not hasattr(text, "parts") or gallery[0].get("native_gallery"):
                        self.show_images(gallery)
                inline = any(isinstance(part, dict) and part.get("image") for part in getattr(text, "parts", []))
                searched = stats.web.get("search") or any(ms is None for _, _, ms in stats.tools)
                if (not self.pending_galleries and not inline and self.agent.research.want_images and searched
                        and not self.agent.research.no_images and stats.ok):
                    self.append("tool", "本轮未找到可用配图，可尝试单独搜图。")
                self.pending_galleries.clear()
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
        self.inspector.clear()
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
