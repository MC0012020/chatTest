"""Small, read-only Markdown view for assistant replies."""
import re
import tkinter as tk
import webbrowser
from urllib.parse import urlsplit

INLINE = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)|\*\*(.+?)\*\*|`([^`\n]+)`")
HEADING = re.compile(r"^\s*(#{1,6})\s+(.+)|^\s*\*\*([^*]+)\*\*\s*$")
BULLET = re.compile(r"^\s*[-*+]\s+")
FONT = "Microsoft YaHei UI"


def cells(line):
    return [v.strip() for v in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def blocks(source):
    lines = source.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line.strip():
            continue
        if line.lstrip().startswith("```"):
            start = i
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                i += 1
            yield "code", "\n".join(lines[start:i])
            i += 1
            continue
        if "|" in line and i < len(lines):
            head, rule = cells(line), cells(lines[i])
            if len(head) == len(rule) > 1 and all(re.fullmatch(":?-+:?", x) for x in rule):
                i += 1
                rows = [head]
                while i < len(lines) and "|" in lines[i]:
                    row = cells(lines[i])
                    if len(row) != len(head):
                        break
                    rows.append(row)
                    i += 1
                yield "table", rows
                continue
        title = HEADING.match(line)
        if title:
            yield "title", title[2] or title[3]
        else:
            yield "body", BULLET.sub("•  ", line, count=1)


class Reply(tk.Frame):
    def __init__(self, parent, source, width, menu, load_picture=None):
        super().__init__(parent, bg="white", padx=15, pady=9)
        self.source = source
        self.menu = menu
        self.ruler = tk.Frame(self, height=1, width=width, bg="white")
        self.ruler.pack()
        self.bind("<Button-3>", self.popup)
        index = 0
        for part in getattr(source, "parts", [source]):
            if isinstance(part, str):
                self.markdown(part)
            else:
                index += 1
                self.card(part, index, load_picture)

    def card(self, item, index, load_picture):
        if index > 1:
            tk.Frame(self, height=1, bg="#e2e8f0").pack(fill="x", pady=5)
        row = tk.Frame(self, bg="white")
        row.pack(fill="x", pady=9)
        pic = item["image"]
        if pic and load_picture:
            preview = tk.Label(row, bg="#f2f5fa", fg="#64748b", text="加载中…",
                               cursor="hand2", bd=0, padx=0, pady=0)
            preview.pack(side="left", anchor="n", padx=(0, 14))
            preview.bind("<Button-1>", lambda e: webbrowser.open(pic["url"]))
        body = tk.Frame(row, bg="white")
        body.pack(side="left", fill="x", expand=True)
        self.paragraph(body, f"{index}. {item['title']}", "title").pack(fill="x")
        self.paragraph(body, item["summary"], "body").pack(fill="x", pady=4)
        footer = tk.Frame(body, bg="white")
        footer.pack(fill="x")
        link = tk.Label(footer, text=item["host"], bg="white", fg="#1d60cf",
                        font=(FONT, 9, "underline"), cursor="hand2", padx=0, pady=0)
        link.pack(side="left")
        link.bind("<Button-1>", lambda e: webbrowser.open(item["url"]))
        if pic:
            preview.caption = tk.Label(footer, text="网页配图" if pic.get("source") else "相关示意图",
                                       bg="white", fg="#64748b", font=(FONT, 9))
            preview.caption.pack(side="left", padx=8)
            load_picture(preview, pic)

    def markdown(self, source):
        for kind, value in blocks(source):
            if kind == "table":
                self.table(value)
            else:
                box = self.paragraph(self, value, kind)
                box.pack(fill="x", pady=(7 if kind == "title" else 3, 3))

    def resize(self, width):
        self.ruler.configure(width=width)

    def popup(self, event):
        self.menu(event, self.source)
        return "break"

    def paragraph(self, parent, value, kind, background="white"):
        title = kind == "title"
        code = kind == "code"
        header = kind == "header"
        size = 12 if title else 10 if kind in ("cell", "header", "code") else 11
        box = tk.Text(parent, width=1, height=1, wrap="char", relief="flat",
                      bg="#f2f5fa" if code else background, bd=0, highlightthickness=0,
                      padx=6 if code else 0, pady=5 if code else 0, spacing1=2, spacing3=2,
                      fg="#184787" if header or title else "#20324b",
                      font=("Consolas" if code else FONT, size, "bold" if title or header else "normal"),
                      cursor="xterm", takefocus=False)
        box.tag_configure("strong", font=(FONT, size, "bold"), foreground="#153e75")
        box.tag_configure("rank", font=(FONT, size, "bold"), foreground="#2563eb")
        box.tag_configure("mono", font=("Consolas", size), background="#eef3fa")
        box.tag_configure("link", foreground="#1d60cf", underline=True)
        last = 0
        if not code:
            number = re.match(r"^(\d+[.、])\s*", value) if kind == "body" else None
            if number:
                box.insert("end", number[1] + "  ", "rank")
                last = number.end()
            for m in INLINE.finditer(value, last):
                box.insert("end", value[last:m.start()], ())
                if m[2]:
                    try:
                        url = urlsplit(m[2])
                        valid = url.hostname and not url.username and "\\" not in m[2]
                    except ValueError:
                        valid = False
                    if valid:
                        tag = "url" + str(m.start())
                        box.insert("end", m[1], ("link", tag))
                        box.tag_bind(tag, "<Button-1>", lambda e, target=m[2]: webbrowser.open(target))
                    else:
                        box.insert("end", m[0], ())
                else:
                    box.insert("end", m[3] or m[4], ("strong" if m[3] else "mono",))
                last = m.end()
        box.insert("end", value[last:], ())
        box.configure(state="disabled")
        box.tag_bind("link", "<Enter>", lambda e: box.configure(cursor="hand2"))
        box.tag_bind("link", "<Leave>", lambda e: box.configure(cursor="xterm"))
        box.bind("<Button-3>", self.popup)
        box.bind("<Configure>", self.fit)
        return box

    @staticmethod
    def fit(event):
        box = event.widget
        if event.width < 2:
            return
        lines = (box.count("1.0", "end-1c", "displaylines") or (0,))[0] + 1
        if lines != int(box["height"]):
            box.configure(height=lines)

    def table(self, rows):
        grid = tk.Frame(self, bg="#dce5f1", padx=1, pady=1)
        grid.pack(fill="x", pady=(4, 7))
        numeric = set()
        for col, values in enumerate(zip(*rows)):
            plain = [v.replace("**", "") for v in values]
            if col and len(plain) > 1 and all(re.fullmatch(
                    r"[~≈+-]?[\d,.]+\s*(?:[KMGT]?B(?:/s)?|%)?", v, re.I) for v in plain[1:]):
                numeric.add(col)
            weight = max(6, min(15, max(len(v) for v in plain)))
            grid.columnconfigure(col, weight=weight, uniform="columns")
        for r, row in enumerate(rows):
            bg = "#e7f0fd" if not r else ("white" if r % 2 else "#f6f9fd")
            total = r and row[0].strip("* ：:") in ("总计", "合计", "总流量")
            if total:
                bg = "#e4f5ef"
            for col, value in enumerate(row):
                cell = tk.Frame(grid, bg=bg, padx=7, pady=5)
                cell.grid(row=r, column=col, sticky="nsew", padx=(int(col > 0), 0), pady=(int(r > 0), 0))
                cell.bind("<Button-3>", self.popup)
                box = self.paragraph(cell, value, "cell" if r and not total else "header", bg)
                if col in numeric:
                    box.tag_configure("amount", justify="right")
                    box.tag_add("amount", "1.0", "end")
                box.pack(fill="x", expand=True)
