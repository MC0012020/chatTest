"""Per-session cache and bounded processing for public web tools."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit, urlunsplit
import re

from context_manager import terms, clip
from web_content import public_url


def day(value):
    if not value:
        return ""
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        try:
            stamp = parsedate_to_datetime(value)
        except (ValueError, TypeError, OverflowError):
            match = re.match(r"(\d{4})[年/-](\d{1,2})[月/-](\d{1,2})", value)
            if match:
                try:
                    return date(*map(int, match.groups())).isoformat()
                except ValueError:
                    pass
            return ""
    try:
        return (stamp.astimezone() if stamp.tzinfo else stamp).date().isoformat()
    except (ValueError, OverflowError, OSError):
        return ""


def excerpt(text, query):
    chunks = [line[i:i+300] for line in text.splitlines() for i in range(0, len(line), 300)]
    keys = terms(query)
    best = sorted(range(1, len(chunks)), key=lambda i: len(keys & terms(chunks[i])), reverse=True)
    return clip("\n".join(chunks[i] for i in sorted([0, *best[:3]])), 780) if chunks else ""


class Research:
    def __init__(self):
        self.cache = {}
        self.lock = Lock()
        self.begin("")

    def begin(self, question, vision=False):
        self.question = question
        self.no_images = bool(re.search("不要图|不用图|无需图|不要配图|不用配图|无需配图|纯文字", question))
        self.news = bool(re.search("新闻|要闻|快讯", question))
        self.want_images = vision or bool(re.search("配图|小图|图片|图文|照片|插图|带图|有图|没图|附图|来张图", question))
        self.counts = dict(search=0, pages=0, hits=0, duplicates=0, filtered=0, failed=0)
        self.shown = {}

    def cached(self, kind, key, fn):
        k = kind, key
        with self.lock:
            if k in self.cache and self.cache[k][0] > monotonic():
                self.counts["hits"] += 1
                return self.cache[k][1]
            if self.counts[kind] >= (10 if kind == "pages" else 4):
                return {"ok": False, "error": "本轮联网额度已用完，请根据已有资料回答"}
            self.counts[kind] += 1
        result = fn()
        with self.lock:
            if result.get("ok"):
                if len(self.cache) >= 64:
                    self.cache.pop(next(iter(self.cache)))
                self.cache[k] = monotonic() + (120 if kind == "search" else 300), result
            elif kind == "pages":
                self.counts["failed"] += 1
        return result

    def fetch(self, url, reader):
        return self.cached("pages", url, lambda: reader(url))

    def enrich(self, result, args, reader, secrets):
        query = args.get("query", self.question)
        news = bool(re.search(r"新闻|要闻|快讯|\bnews\b", self.question, re.I))
        images = not self.no_images and (self.want_images or news or args.get("images", False))
        target = args.get("published_on", "")
        if news and re.search("今天|今日", self.question):
            target = date.today().isoformat()
        rows, seen, domains = [], set(), set()
        for raw in result["results"]:
            url = raw["url"]
            if any(s and s in url for s in secrets):
                continue
            try:
                p = public_url(url)
            except ValueError:
                continue
            params = "&".join(x for x in p.query.split("&")
                              if not re.match(r"(utm_\w+|fbclid|gclid)=", x, re.I))
            clean = urlunsplit((p.scheme, p.netloc.lower(), p.path or "/", params, ""))
            if clean in seen:
                self.counts["duplicates"] += 1
                continue
            seen.add(clean)
            rows.append(dict(raw, source=p.hostname))
        # Give distinct publishers the first batch slots.
        first, rest = [], []
        for row in rows:
            (rest if row["source"] in domains else first).append(row)
            domains.add(row["source"])
        rows = first + rest
        batch = [r for r in rows if images or target or args.get("read") or news or
                 (r.get("title") and (not (r.get("summary") or r.get("snippet")) or
                  (len(r.get("summary") or r.get("snippet", "")) < 100 and
                   re.search("详情|详细|原文|具体|全文|分析|对比", self.question))))][:5]
        with ThreadPoolExecutor(max_workers=5) as pool:
            pages = list(pool.map(lambda r: self.fetch(r["url"], reader), batch))
        by_url = {r["url"]: page for r, page in zip(batch, pages)}
        output, pics, texts = [], [], set()
        for row in rows:
            page = by_url.get(row["url"], {})
            published = day(page.get("published")) or day(row.get("date"))
            if target and published and published != target:
                self.counts["filtered"] += 1
                continue
            if target or published:
                row["published"] = published or "日期未核实"
            if page.get("ok"):
                text = page["text"]
                if text in texts:
                    self.counts["duplicates"] += 1
                    continue
                texts.add(text)
                row.pop("snippet", None)
                row.pop("summary", None)
                row.update(title=page.get("title") or row.get("title", ""), text=excerpt(text, query),
                           source=urlsplit(page["url"]).hostname, url=page["url"], read=True)
                if images and (not target or published == target):
                    for pic in page.get("images", []):
                        if pic["url"] not in self.shown and not any(s and s in pic["url"] for s in secrets):
                            self.shown[pic["url"]] = len(self.shown) + 1
                            row["picture"] = len(self.shown)
                            pics.append(dict(pic, title=row["title"], number=row["picture"]))
                        elif pic["url"] in self.shown:
                            row["picture"] = self.shown[pic["url"]]
            elif page:
                row["read"] = False
            output.append(row)
        # Search images are topical illustrations, never attribute them to a page.
        if images and not pics and not self.shown:
            for pic in result.get("images", []):
                if not any(s and s in pic["url"] for s in secrets):
                    self.shown[pic["url"]] = len(self.shown) + 1
                    pics.append(pic)
        return dict(result, results=output, images=pics, images_requested=images,
                    **({"published_on": target} if target else {}))
