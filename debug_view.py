"""Local, unredacted inspection of session turns."""
import json
import time
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText


class TurnDebug:
    def __init__(self, send):
        self.send = send
        self.start = time.monotonic()

    def emit(self, title, data):
        try:
            text = json.dumps(data, indent=2, ensure_ascii=False)
            self.send((round(time.monotonic()-self.start, 2), title, text))
        except (TypeError, ValueError, RecursionError):
            self.send((round(time.monotonic()-self.start, 2), title, repr(data)))


class Inspector:
    def __init__(self, root):
        self.root = root
        self.window = None
        self.turns = []
        self.labels = []
        self.index = -1

    def open(self):
        if self.window is not None:
            self.window.deiconify()
            self.window.lift()
            return
        win = self.window = tk.Toplevel(self.root)
        win.title("chatTest · 开发者调试")
        win.geometry("1020x660")
        win.minsize(660, 400)
        win.protocol("WM_DELETE_WINDOW", self.close)
        head = ttk.Frame(win, padding=10)
        head.pack(fill="x")
        ttk.Label(head, text="调用历史").pack(side="left")
        ttk.Button(head, text="清空全部", command=self.clear).pack(side="right")
        ttk.Button(head, text="最新一轮", command=lambda: self.choose(len(self.turns)-1)).pack(side="right", padx=6)
        self.picker = ttk.Combobox(head, state="readonly")
        self.picker.pack(side="left", fill="x", expand=True, padx=8)
        self.picker.bind("<<ComboboxSelected>>", lambda e: self.choose(self.picker.current()))
        ttk.Label(win, text="当前会话的明文记录仅存内存。新会话会清空记录，截图前请检查敏感信息。").pack(anchor="w", padx=12)
        pane = ttk.Panedwindow(win, orient="horizontal")
        pane.pack(fill="both", expand=True, padx=10, pady=10)
        left = ttk.Frame(pane)
        self.listing = tk.Listbox(left, width=30, font=("Microsoft YaHei UI", 10), exportselection=False,
                                  bd=0, highlightthickness=0, selectbackground="#235bbf", activestyle="none")
        scroll = ttk.Scrollbar(left, command=self.listing.yview)
        self.listing.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.listing.pack(fill="both", expand=True)
        right = ttk.Frame(pane)
        self.body = ScrolledText(right, font=("Consolas", 11), bg="#f6f8fc", fg="#192e48",
                                 padx=12, pady=10, wrap="char", relief="flat", state="disabled")
        self.body.pack(fill="both", expand=True)
        pane.add(left, weight=1)
        pane.add(right, weight=4)
        self.listing.bind("<<ListboxSelect>>", self.select)
        self.picker.configure(values=self.labels)
        self.choose(self.index)

    def begin(self, question):
        follow = self.index == len(self.turns)-1
        self.turns.append([])
        summary = " ".join(question.split())
        self.labels.append(f"第 {len(self.turns)} 轮  ·  {time.strftime('%H:%M:%S')}  ·  {summary[:48]}" +
                           ("…" if len(summary) > 48 else ""))
        if self.window is not None:
            self.picker.configure(values=self.labels)
        if follow:
            self.choose(len(self.turns)-1)

    def choose(self, index):
        self.index = index
        if self.window is None:
            return
        self.listing.delete(0, "end")
        if index < 0:
            self.picker.set("")
            self.show("等待下一条消息…")
            return
        self.picker.current(index)
        rows = self.turns[index]
        for row in rows:
            self.listing.insert("end", f" {row[0]:6.2f}s   {row[1]}")
        if rows:
            self.listing.selection_set("end")
            self.listing.see("end")
            self.show(rows[-1][2])
        else:
            self.show("等待调用…")

    def close(self):
        self.window.destroy()
        self.window = None

    def clear(self):
        self.turns.clear()
        self.labels.clear()
        if self.window is not None:
            self.picker.configure(values=())
        self.choose(-1)

    def add(self, row):
        if not self.turns:
            return
        self.turns[-1].append(row)
        if self.window is None or self.index != len(self.turns)-1:
            return
        index = self.listing.size()
        follow = not index or self.listing.curselection() == (index-1,)
        self.listing.insert("end", f" {row[0]:6.2f}s   {row[1]}")
        if follow:
            self.listing.selection_clear(0, "end")
            self.listing.selection_set(index)
            self.listing.see(index)
            self.show(row[2])

    def select(self, event):
        selected = self.listing.curselection()
        if selected and self.index >= 0:
            self.show(self.turns[self.index][selected[0]][2])

    def show(self, text):
        self.body.configure(state="normal")
        self.body.delete("1.0", "end")
        self.body.insert("end", text)
        self.body.configure(state="disabled")
