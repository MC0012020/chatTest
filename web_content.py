"""Read public HTTP(S) documents and thumbnails without forwarding credentials."""
import io
import ipaddress
import re
import socket
import time
from html.parser import HTMLParser
from http.client import HTTPConnection, HTTPSConnection, HTTPException
from urllib.parse import quote, urljoin, urlsplit


def public_url(url):
    if not isinstance(url, str) or not 1 <= len(url) <= 2048 or re.search(r"[\s\\\x00-\x1f]", url):
        raise ValueError("invalid URL")
    p = urlsplit(url)
    if (p.scheme not in ("https", "http") or not p.hostname or p.username is not None
            or "%" in p.hostname or p.port not in (None, 443 if p.scheme == "https" else 80)):
        raise ValueError("invalid origin")
    return p


def public_connection(p, timeout):
    host = p.hostname.encode("idna").decode()
    if "." not in host or host.rstrip(".").lower().endswith((".local", ".localhost", ".internal", ".lan", ".home", ".arpa")):
        raise ValueError("not a public hostname")
    port = 443 if p.scheme == "https" else 80
    ips = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for _, _, _, _, address in ips:
        ip = ipaddress.ip_address(address[0])
        # Mihomo Fake-IP maps DNS names to a benchmark range. Only accept it for
        # HTTPS with certificate validation and a DNS name, never for literal IPs.
        if (port == 443 and ip in ipaddress.ip_network("198.18.0.0/15")
                and re.search(r"\.[a-zA-Z]{2,}$", host)):
            continue
        if not ip.is_global or ip.is_multicast or ip.is_reserved or getattr(ip, "ipv4_mapped", None):
            raise ValueError("not public")
    # Connect to a validated address, keeping the original Host and TLS server name.
    conn = (HTTPSConnection if port == 443 else HTTPConnection)(host, port, timeout=timeout)
    addr = next((a[4] for a in ips if a[0] == socket.AF_INET), ips[0][4])
    conn._create_connection = lambda _, seconds, source: socket.create_connection(addr[:2], seconds, source)
    return conn


def download(url, image=False):
    limit = 4_000_000 if image else 2_000_000
    deadline = time.monotonic() + (6 if image else 12)
    for _ in range(4):
        p = public_url(url)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        try:
            conn = public_connection(p, remaining)
        except ValueError:
            if p.scheme != "http" or p.port is not None:
                raise
            url = p._replace(scheme="https").geturl()
            continue
        try:
            path = quote(p.path or "/", safe="/%:;@,=+~!$&'()*-._")
            if p.query:
                path += "?" + quote(p.query, safe="/%:;@,=+~!$&'()*-._?")
            conn.request("GET", path, headers={"User-Agent": "chatTest/1.0", "Connection": "close"})
            with conn.getresponse() as response:
                if response.status in (301, 302, 303, 307, 308):
                    url = urljoin(url, response.getheader("Location") or "")
                    continue
                mime = response.headers.get_content_type()
                if response.status != 200 or (not image and mime not in
                        ("text/html", "text/plain", "application/xhtml+xml")) or (image and not mime.startswith("image/")):
                    raise ValueError("unsupported response")
                body = bytearray()
                while len(body) <= limit:
                    if time.monotonic() > deadline:
                        raise TimeoutError
                    chunk = response.read1(65536)
                    if not chunk:
                        return url, bytes(body), response.headers.get_content_charset(), mime
                    body.extend(chunk)
                raise ValueError("too large")
        finally:
            conn.close()
    raise ValueError("redirect limit")


class Article(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = None
        self.section = None
        self.title = []
        self.full = []
        self.article = []
        self.published = ""
        self.cover = ""
        self.photos = []

    def metadata(self, final):
        images = []
        for src, caption in [*self.photos, (self.cover, "")]:
            if not src or re.search(r"logo|icon|avatar|qrcode|banner|placeholder|badge|shields\.io|\.svg(?:$|[?#])", src, re.I):
                continue
            try:
                link = urljoin(final, src)
                origin = public_url(link)
                # GitHub proxies README badges through camo, often as SVG.
                if origin.hostname == "camo.githubusercontent.com":
                    continue
            except ValueError:
                continue
            images.append({"url": link, "description": caption[:120], "source": final})
            break
        return {"published": self.published, "images": images}

    def handle_starttag(self, tag, attrs):
        if self.skip:
            return
        if tag in ("meta", "img", "time"):
            a = {k: v or "" for k, v in attrs}
            key = (a.get("property") or a.get("name") or a.get("itemprop", "")).lower()
            if tag == "meta" and key in ("article:published_time", "datepublished", "pubdate", "publishdate", "publish_time", "publication_date"):
                self.published = a.get("content", "")[:80]
            elif tag == "time" and a.get("itemprop", "").lower() == "datepublished":
                self.published = a.get("datetime", "")[:80]
            elif key in ("og:image", "twitter:image") and not self.cover:
                self.cover = a.get("content", "")
            elif tag == "img" and self.section in ("article", "main") and len(self.photos) < 12:
                if not any(a.get(k, "").isdigit() and int(a[k][:5]) < 80 for k in ("width", "height")):
                    self.photos.append((a.get("data-src") or a.get("data-original") or a.get("src"), a.get("alt", "")))
        if tag in ("script", "style", "nav", "footer", "aside", "svg", "form", "noscript", "template"):
            self.skip = tag
        elif tag == "title":
            self.section = tag
        elif tag in ("article", "main") and not self.section:
            self.section = tag
        elif tag in ("p", "br", "div", "li", "h1", "h2", "h3", "tr"):
            self.handle_data("\n")

    def handle_endtag(self, tag):
        if tag == self.skip:
            self.skip = None
        elif tag == self.section:
            self.section = None
        elif tag in ("p", "div", "li", "h1", "h2", "h3"):
            self.handle_data("\n")

    def handle_data(self, data):
        if self.skip:
            return
        if self.section == "title":
            self.title.append(data)
            return
        self.full.append(data)
        if self.section:
            self.article.append(data)


def web_fetch(url):
    try:
        final, raw, charset, mime = download(url)
        match = re.search(rb'charset\s*=\s*["\x27]?([\w-]+)', raw[:4096], re.I)
        encoding = charset or (match[1].decode("ascii") if match else "utf-8")
        try:
            text = raw.decode(encoding)
        except (UnicodeError, LookupError):
            text = raw.decode("gb18030", errors="replace")
        title = ""
        if mime != "text/plain":
            doc = Article()
            doc.feed(text)
            doc.close()
            title = "".join(doc.title).strip()[:200]
            text = "".join(doc.article).strip() or "".join(doc.full)
            if not doc.published:
                stamp = re.search(r"(?:发布时间|发布日期|发布于|Published)\s*[:：]?\s*(\d{4}[年/-]\d{1,2}[月/-]\d{1,2})",
                                  "".join(doc.full)[:2000], re.I)
                if stamp:
                    doc.published = stamp[1]
        text = "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())
        if len(text) < 40 or (mime != "text/plain" and not any(
                len(line) >= 40 for line in text.splitlines())):
            raise ValueError("no article")
        return {"ok": True, "url": final, "title": title, "text": text[:4500],
                "truncated": len(text) > 4500, **(doc.metadata(final) if mime != "text/plain" else {})}
    except (OSError, HTTPException, ValueError, UnicodeError, LookupError, AssertionError):
        return {"ok": False, "error": "未能读取公开网页正文，可能受限、超时或需要动态加载。请尝试其他来源。"}


def thumbnail(url):
    try:
        from PIL import Image, ImageOps
        _, raw, _, _ = download(url, image=True)
        with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG", "WEBP", "GIF"]) as img:
            if img.width * img.height > 16_000_000:
                return None
            img.thumbnail((184, 120))
            buf = io.BytesIO()
            ImageOps.exif_transpose(img).convert("RGBA").save(buf, format="PNG")
            return buf.getvalue()
    except Exception:
        # Individual expired URLs or unsupported formats must not break the answer.
        return None
