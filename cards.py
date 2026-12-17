"""Resolve per-turn references locally. Never load model-supplied image URLs."""
import re
from urllib.parse import urlsplit

MARKER = re.compile(r"^\s*(?:[-*]\s+|\d+[.、]\s*)?\[\[卡片:(\d{1,3})(?::(\d{1,3}))?\]\]\s*")
LINK = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)")


class CardAnswer(str):
    """Markdown for copying, structured parts for the desktop."""
    def __new__(cls, parts):
        text = "\n\n".join(p if isinstance(p, str) else
                           f"**{p['title']}**\n{p['summary']}\n[{p['host']}]({p['url']})"
                           for p in parts)
        answer = super().__new__(cls, text)
        answer.parts = parts
        return answer


class Catalog:
    def __init__(self):
        self.sources = {}
        self.images = {}

    def register(self, result):
        for row in result.get("results", []):
            url = row["url"]
            row["source_id"] = self.sources.setdefault(url, len(self.sources) + 1)
        for pic in result.get("images", []):
            number = len(self.images) + 1
            pic["number"] = number
            self.images[number] = pic
        for row in result.get("results", []):
            row.pop("picture", None)
            for n, pic in self.images.items():
                if pic.get("source") == row["url"]:
                    row["picture"] = n
                    break

    def render(self, answer):
        if not self.sources:
            return answer
        urls = {v: k for k, v in self.sources.items()}
        by_source = {p["source"]: p for p in self.images.values() if p.get("source")}
        parts, lines, used = [], [], set()
        code = False

        def flush():
            block = "\n".join(lines).strip()
            if block:
                parts.append(block)
            lines.clear()

        for line in answer.splitlines():
            if line.strip().startswith("```"):
                code = not code
            if code:
                lines.append(line)
                continue
            marker = MARKER.match(line)
            pic = None
            if marker:
                url = urls.get(int(marker[1]))
                content = line[marker.end():]
                title, sep, summary = content.partition("|")
                if not url or not sep or not title.strip() or not summary.strip():
                    lines.append(content + (f" [{urlsplit(url).hostname}]({url})" if url else ""))
                    continue
                if marker[2]:
                    pic = self.images.get(int(marker[2]))
                    if pic and pic.get("source") not in (None, url):
                        pic = None
            else:
                links = list(LINK.finditer(line))
                if len(links) != 1 or links[0][2] not in by_source or line.lstrip().startswith("|"):
                    lines.append(line)
                    continue
                link = links[0]
                url = link[2]
                body = re.sub(r"^\s*(?:[-*]\s+|\d+[.、]\s*)", "", line.replace(link[0], "")).strip()
                strong = re.match(r"\*\*(.+?)\*\*", body)
                title = strong[1] if strong else by_source[url].get("title") or link[1]
                summary = body[strong.end():].lstrip(" ：:—-") if strong else body
                if not summary:
                    lines.append(line)
                    continue
            pic = by_source.get(url) or pic
            if pic and pic["url"] in used:
                pic = None
            if pic:
                used.add(pic["url"])
            flush()
            parts.append(dict(title=title.strip(" *"), summary=summary.strip(), url=url,
                              host=urlsplit(url).hostname, image=pic))
        flush()
        if not any(isinstance(p, dict) for p in parts):
            return "\n\n".join(parts) if "[[卡片:" in answer else answer
        return CardAnswer(parts)
