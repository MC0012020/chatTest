"""Adapt DeepSeek Chat Completions source metadata without guessing source numbers."""
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
import re

from cards import MARKER
from web_content import public_url, web_fetch


KINDS = {"search": "网页搜索", "deep_search": "深度网页搜索",
         "image_search": "图片搜索", "deep_image_search": "深度图片搜索",
         "read_link": "读取网页"}


def valid(url):
    try:
        public_url(url)
        return True
    except (ValueError, TypeError):
        return False


class NativeSources:
    def __init__(self):
        self.items = {}
        self.pictures = {}

    def collect(self, call):
        if call.get("status") != "completed":
            return
        sources = call.get("sources") or []
        for item in [*sources, call.get("page")]:
            if not isinstance(item, dict) or not valid(item.get("url")):
                continue
            url = item["url"]
            self.items[url] = item
            if valid(item.get("image_url")):
                self.pictures[url] = dict(source=url, url=item["image_url"],
                                          title=item.get("title") or urlsplit(url).hostname)

    def prepare(self, answer, annotations, research, catalog):
        spans, cited = [], []
        for entry in annotations:
            cite = entry.get("url_citation") if isinstance(entry, dict) else None
            if not isinstance(cite, dict) or not valid(cite.get("url")):
                continue
            url = cite["url"]
            cited.append(url)
            self.items.setdefault(url, cite)
            start, end = cite.get("start_index"), cite.get("end_index")
            if type(start) is int and type(end) is int and 0 <= start < end <= len(answer):
                spans.append((start, end, url))
        wanted = not research.no_images and (research.news or research.want_images)
        if not wanted:
            return "\n".join(MARKER.sub("", line) for line in answer.splitlines()), []

        # Resolve annotation offsets against unmodified text before merging lines.
        lines, refs, pos = [], [], 0
        for raw in answer.splitlines(keepends=True):
            line = raw.rstrip("\r\n")
            urls = [url for a, b, url in spans if a < pos + len(line) and b > pos]
            urls.extend(u for u in re.findall(r"\]\((https?://[^\s)]+)\)", line) if u in self.items)
            refs.append(list(dict.fromkeys(urls)))
            lines.append(line)
            pos += len(raw)

        prefix = r"^\s*(?:[-*]\s+|\d+[.、]\s*)?"
        heading = re.compile(prefix + r"(?:#{1,6}\s+(.+?)|\*\*(.+?)\*\*)\s*$")
        inline = re.compile(prefix + r"\*\*(.+?)\*\*\s*[:：—-]?\s*(.+)$")
        candidates = []
        in_code = False
        for i, raw in enumerate(lines):
            if raw.strip().startswith(chr(96)*3):
                in_code = not in_code
            if in_code or not raw.strip() or raw.lstrip().startswith("|"):
                continue
            marker = MARKER.match(raw)
            line = MARKER.sub("", raw)
            lines[i] = line
            head = heading.match(line)
            bold = inline.match(line)
            end = i
            if head:
                end += 1
                while end < len(lines) and not lines[end].strip():
                    end += 1
                if end >= len(lines) or heading.match(lines[end]) or re.match(
                        r"^\s*(?:[-*+]\s+|\d+[.、]\s*|\||---|\[\[卡片:|#{1,6}\s)", lines[end]):
                    continue
                title = (head[1] or head[2]).strip(" *")
                summary = lines[end].strip()
            elif bold:
                title, summary = bold[1], bold[2].lstrip("| ")
            elif marker or " | " in line:
                title, _, summary = line.partition("|")
            else:
                continue
            urls = list(dict.fromkeys(refs[end] + refs[i]))
            if urls and title.strip() and summary.strip():
                candidates.append((i, end, title.strip(), summary.strip(), urls))
                if end != i:
                    lines[end] = ""

        # Give each story one chance to obtain a cover before trying other pages.
        primary = [urls[0] for *_, urls in candidates if not any(u in self.pictures for u in urls)]
        targets = list(dict.fromkeys(primary + cited))
        missing = [url for url in targets if url not in self.pictures][:3]

        def cover(url):
            try:
                page = research.fetch(url, web_fetch)
                for pic in page.get("images", []):
                    if valid(pic.get("url")):
                        return dict(pic, source=url, title=page.get("title") or urlsplit(url).hostname)
            except Exception:
                return None

        if missing:
            with ThreadPoolExecutor(max_workers=3) as pool:
                for url, picture in zip(missing, pool.map(cover, missing)):
                    if picture:
                        self.pictures[url] = picture
        mapped, used = [], set()
        for i, end, title, summary, urls in candidates:
            url = next((u for u in urls if u in self.pictures and self.pictures[u]["url"] not in used), urls[0])
            if url in self.pictures:
                used.add(self.pictures[url]["url"])
            n = catalog.sources.setdefault(url, len(catalog.sources)+1)
            lines[i] = f"[[卡片:{n}]] {title} | {summary}"
            mapped.append(url)
        pics = [self.pictures[u] for u in dict.fromkeys(mapped) if u in self.pictures]
        catalog.register({"images": pics})
        seen = {pic["url"] for pic in pics}
        if pics:
            return "\n".join(lines), []
        extra = []
        for url in dict.fromkeys(targets + list(self.pictures)):
            pic = self.pictures.get(url)
            if pic and pic["url"] not in seen:
                seen.add(pic["url"])
                extra.append(dict(pic, native_gallery=True))
                if len(extra) == 3:
                    break
        return "\n".join(lines), extra
