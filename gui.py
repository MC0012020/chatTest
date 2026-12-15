"""Simple desktop chat: python gui.py (Tkinter, no third-party dependencies)."""
import os
import queue
import threading
import tkinter as tk
from tkinter import simpledialog, ttk
from tkinter.scrolledtext import ScrolledText

from agent import Agent
from llm import LLM


class ChatWindow:
    def __init__(self, root, llm):
        self.root = root
        self.events = queue.Queue()
        self.agent = Agent(llm, trace=self.trace)
        self.busy = False
        root.title("chatTest | " + llm.model)
        root.geometry("760x500")
        root.minsize(460, 320)
        frame = ttk.Frame(root, padding=10)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="本地时间及累计流量可能按需发送给 DeepSeek。").pack(anchor="w")
        self.history = ScrolledText(frame, wrap="word", state="disabled", font=("Microsoft YaHei UI", 11))
        self.history.pack(fill="both", expand=True, pady=8)
        bar = ttk.Frame(frame)
        bar.pack(fill="x")
        self.entry = ttk.Entry(bar)
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", self.send)
        self.send_button = ttk.Button(bar, text="发送", command=self.send)
        self.send_button.pack(side="left", padx=5)
        self.reset_button = ttk.Button(bar, text="清空会话", command=self.reset)
        self.reset_button.pack(side="left")
        self.status = tk.StringVar(value="就绪")
        ttk.Label(frame, textvariable=self.status).pack(anchor="w", pady=(5, 0))
        self.entry.focus_set()
        root.after(50, self.poll)

    def append(self, text):
        self.history.configure(state="normal")
        self.history.insert("end", text + "\n\n")
        self.history.configure(state="disabled")
        self.history.see("end")

    def set_busy(self, busy):
        self.busy = busy
        state = "disabled" if busy else "normal"
        for widget in (self.entry, self.send_button, self.reset_button):
            widget.configure(state=state)
        self.status.set("正在请求模型…" if busy else "就绪")
        if not busy:
            self.entry.focus_set()

    def send(self, event=None):
        question = self.entry.get().strip()
        if self.busy or not question:
            return
        self.entry.delete(0, "end")
        self.append("你：" + question)
        self.set_busy(True)
        threading.Thread(target=self.ask, args=(question,), daemon=True).start()

    def trace(self, name, result):
        state = "成功" if result.get("ok") else "失败"
        self.events.put(("tool", f"[工具] {name} -> {state}"))

    def ask(self, question):
        # Worker thread: never access Tk widgets here.
        try:
            self.events.put(("done", "Agent：" + self.agent.ask(question)))
        except (RuntimeError, ValueError) as exc:
            self.events.put(("done", "错误：" + str(exc)))
        except Exception:
            self.events.put(("done", "错误：发生未知异常"))

    def poll(self):
        # UI thread: consume events from the worker.
        while True:
            try:
                kind, text = self.events.get_nowait()
            except queue.Empty:
                break
            self.append(text)
            if kind == "done":
                self.set_busy(False)
        self.root.after(50, self.poll)

    def reset(self):
        if self.busy:
            return
        self.agent.reset()
        self.history.configure(state="normal")
        self.history.delete("1.0", "end")
        self.history.configure(state="disabled")
        self.status.set("已清空会话")


def main():
    root = tk.Tk()
    root.withdraw()
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key:
        key = (simpledialog.askstring("chatTest", "DeepSeek API Key（不保存）", show="*", parent=root) or "").strip()
    if not key:
        root.destroy()
        return
    ChatWindow(root, LLM(key, os.environ.get("DEEPSEEK_MODEL", "deepseek-flash")))
    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()
