"""Bounded, anonymous GET audit of explicitly configured public site paths."""
import json
import time
from html.parser import HTMLParser
from urllib.parse import urlsplit, urljoin
from xml.etree import ElementTree
from django.conf import settings
from django.urls import reverse
from apps.website.sitemaps import SITEMAPS
from apps.platform_admin.models import TechnicalSEOScan
from apps.platform_admin.google_reporting import configured, property_for, session, post

LIMIT = 100
MAX_BYTES = 1024 * 1024

def origin():
    raw = settings.BEAUTYOS_SEO_ORIGIN.strip().rstrip("/")
    p = urlsplit(raw)
    if p.scheme != "https" or not p.hostname or p.username or p.password or p.path or p.query or p.fragment:
        raise ValueError("Configure a trusted public HTTPS origin")
    return raw

class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self.in_title = False
        self.description = ""
        self.canonical = ""
        self.robots = ""
        self.h1 = 0
        self.missing_alt = 0
        self.links = set()
        self.in_json = False
        self.json_text = ""
        self.bad_json = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self.in_title = True
        if tag == "h1":
            self.h1 += 1
        if tag == "meta":
            if (a.get("name") or "").lower() == "description":
                self.description = a.get("content") or ""
            if (a.get("name") or "").lower() == "robots":
                self.robots += " " + (a.get("content") or "")
        if tag == "link" and "canonical" in (a.get("rel") or "").lower().split():
            self.canonical = a.get("href") or ""
        if tag == "img" and "alt" not in a:
            self.missing_alt += 1
        if tag == "a" and a.get("href") and len(self.links) < 500:
            self.links.add(a["href"])
        if tag == "script" and a.get("type") == "application/ld+json":
            self.in_json = True
            self.json_text = ""

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if self.in_json:
            self.json_text += data

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag == "script" and self.in_json:
            try:
                json.loads(self.json_text)
            except ValueError:
                self.bad_json += 1
            self.in_json = False

def inventory(limit):
    paths = [reverse("website:" + name) for name in ("robots", "sitemap")]
    for key in ("pages", "blog", "landings", "salons"):
        sitemap = SITEMAPS[key]()
        for item in sitemap.items()[:limit]:
            path = sitemap.location(item)
            if path.startswith("/") and not path.startswith("//") and not urlsplit(path).query:
                paths.append(path)
    return list(dict.fromkeys(paths))[:limit]

def check(client, base, path):
    import requests
    row = {"path": path, "status": None, "ms": None, "issues": [], "title": "", "description": "", "links": [], "index": None}
    started = time.monotonic()
    try:
        with client.get(base + path, timeout=(4, 8), allow_redirects=False, stream=True) as response:
            row["status"] = response.status_code
            row["ms"] = round((time.monotonic() - started) * 1000)
            if response.status_code != 200:
                row["issues"].append("http_error" if response.status_code >= 400 else "redirect")
                return row
            data = bytearray()
            for chunk in response.iter_content(16384):
                data.extend(chunk)
                if len(data) > MAX_BYTES:
                    row["issues"].append("body_limit")
                    return row
            if path == reverse("website:sitemap"):
                try:
                    root = ElementTree.fromstring(data)
                    if root.tag.split("}")[-1] not in ("urlset", "sitemapindex"):
                        raise ValueError
                    row["entries"] = len(root)
                except (ValueError, ElementTree.ParseError):
                    row["issues"].append("invalid_sitemap")
            elif path == reverse("website:robots"):
                body = data.decode("utf-8", errors="replace")
                if "user-agent:" not in body.lower():
                    row["issues"].append("invalid_robots")
                row["entries"] = sum(line.lower().strip().startswith("disallow:") for line in body.splitlines())
            elif "text/html" in response.headers.get("Content-Type", "").lower():
                p = PageParser()
                p.feed(data.decode(response.encoding or "utf-8", errors="replace"))
                row["title"], row["description"] = p.title.strip()[:500], p.description.strip()[:500]
                for missing, key in [(not row["title"], "missing_title"), (not row["description"], "missing_meta"),
                                     (p.h1 != 1, "h1"), (not p.canonical, "missing_canonical"),
                                     (p.missing_alt, "missing_alt"), (p.bad_json, "invalid_jsonld"),
                                     ("noindex" in (p.robots + " " + response.headers.get("X-Robots-Tag", "")).lower(), "noindex")]:
                    if missing:
                        row["issues"].append(key)
                if p.canonical and urlsplit(urljoin(base + path, p.canonical)).netloc != urlsplit(base).netloc:
                    row["issues"].append("external_canonical")
                row["links"] = sorted({urlsplit(urljoin(base + path, link)).path for link in p.links
                    if urlsplit(urljoin(base + path, link)).netloc == urlsplit(base).netloc})[:500]
            else:
                row["issues"].append("unexpected_content")
    except (requests.RequestException, ValueError, LookupError):
        row["issues"].append("fetch_failed")
    return row

def run_scan(limit=30, inspect_limit=0):
    import requests
    if not 1 <= limit <= LIMIT or not 0 <= inspect_limit <= 20:
        raise ValueError("Invalid scan limit")
    base = origin()
    paths = inventory(limit)
    with requests.Session() as client:
        client.trust_env = False
        client.headers["User-Agent"] = "BeautyOS-TechnicalAudit/1.0"
        rows = [check(client, base, path) for path in paths]
    broken = {r["path"] for r in rows if r["status"] in (404, 410)}
    for row in rows:
        row["broken"] = sorted(broken.intersection(row.pop("links")))
        if row["broken"]:
            row["issues"].append("broken_link")
        for field in ("title", "description"):
            if row[field] and sum(other[field] == row[field] for other in rows) > 1:
                row["issues"].append("duplicate_" + field)
    if inspect_limit and configured("gsc"):
        try:
            with session() as client:
                for row in [r for r in rows if r["status"] == 200 and r["title"]][:inspect_limit]:
                    try:
                        result = post(client, "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect",
                            {"inspectionUrl": base + row["path"], "siteUrl": property_for("gsc")})
                        info = result.get("inspectionResult", {}).get("indexStatusResult", {})
                        row["index"] = {key: info.get(key) for key in ("verdict", "coverageState", "lastCrawlTime", "googleCanonical", "userCanonical")}
                    except Exception:
                        row["index_error"] = True
                        break
        except Exception:
            for row in rows:
                row["index_error"] = True
    return TechnicalSEOScan.objects.create(origin=base, results=rows, coverage=len(rows))
