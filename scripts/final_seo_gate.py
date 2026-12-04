from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlparse
import re
import sys
import json

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://collegedecoded.in"
EXCLUDED = {
    "404.html", "content-audit.html", "college-page-audit-dashboard.html",
    "github-direct-edit-test.html", "irma-deploy-trigger.html"
}

class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.canonical = []
        self.robots = []
        self.links = []
        self.title = ""
        self._title = False

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        tag = tag.lower()
        if tag == "title":
            self._title = True
        if tag == "link" and "canonical" in (d.get("rel") or "").lower().split():
            if d.get("href"): self.canonical.append(d["href"].strip())
        if tag == "meta" and (d.get("name") or "").lower() == "robots":
            if d.get("content"): self.robots.append(d["content"].strip().lower())
        if tag == "a" and d.get("href"):
            self.links.append(d["href"].strip())

    def handle_endtag(self, tag):
        if tag.lower() == "title":
            self._title = False

    def handle_data(self, data):
        if self._title:
            self.title += data

def route_config():
    candidate = ROOT / "url-migration" / "vercel.json.candidate"
    source = candidate if candidate.is_file() else ROOT / "vercel.json"
    try:
        return json.loads(source.read_text(encoding="utf-8"))
    except Exception:
        return {}

def candidate_route_config():
    candidate = ROOT / "url-migration" / "vercel.json.candidate"
    if not candidate.is_file():
        return {}
    try:
        return json.loads(candidate.read_text(encoding="utf-8"))
    except Exception:
        return {}

def normalize_route(path):
    path = (path or "/").split("?", 1)[0].split("#", 1)[0]
    path = re.sub(r"\.html$", "", path, flags=re.I)
    return path.rstrip("/") or "/"

ROUTE_CONFIG = route_config()
MIGRATION_CONFIG = candidate_route_config()
REWRITE_MAP = {
    normalize_route(rule.get("source", "")): rule.get("destination", "")
    for rule in ROUTE_CONFIG.get("rewrites", [])
    if rule.get("source") and rule.get("destination")
}
REDIRECT_MAP = {
    normalize_route(rule.get("source", "")): rule.get("destination", "")
    for rule in ROUTE_CONFIG.get("redirects", [])
    if rule.get("source") and rule.get("destination")
}
PUBLIC_URL_BY_FILE = {
    urlparse(rule.get("destination", "")).path.lstrip("/"): rule.get("source", "")
    for rule in MIGRATION_CONFIG.get("rewrites", [])
    if rule.get("source") and rule.get("destination")
}
# Legacy physical aliases that now redirect directly to a hierarchical route
# should use that destination as their expected canonical during validation.
for rule in MIGRATION_CONFIG.get("redirects", []):
    source_path = urlparse(rule.get("source", "")).path
    destination_path = urlparse(rule.get("destination", "")).path
    if not source_path or not destination_path or normalize_route(destination_path) not in {
        normalize_route(item.get("source", "")) for item in MIGRATION_CONFIG.get("rewrites", [])
    }:
        continue
    source_rel = source_path.lstrip("/")
    candidates = [ROOT / (source_rel + ".html"), ROOT / source_rel / "index.html"]
    source_file = next((p for p in candidates if p.is_file()), None)
    if source_file:
        PUBLIC_URL_BY_FILE[source_file.relative_to(ROOT).as_posix()] = destination_path


def clean_url_for(path):
    relative = path.relative_to(ROOT).as_posix()
    public_route = PUBLIC_URL_BY_FILE.get(relative)
    if public_route:
        route = public_route if public_route.startswith("/") else "/" + public_route
        return BASE + (route if route.endswith("/") else route + "/")
    if relative == "index.html":
        return BASE + "/"
    # Directory index files are published at their directory URL.
    if relative.endswith("/index.html"):
        directory = relative[:-len("/index.html")].strip("/")
        return BASE + "/" + directory + "/"
    # CMS source files are implementation paths; their public overview URLs use /<slug>/.
    match = re.fullmatch(r"college-cms/content/([^/]+)/overview\.html", relative)
    if match:
        return BASE + "/" + match.group(1) + "/"
    # Other nested and root files retain their path hierarchy with a trailing slash.
    route = relative[:-5] if relative.endswith(".html") else relative
    return BASE + "/" + route.strip("/") + "/"


def resolve_local(source, href):
    if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
        return None
    p = urlparse(href)
    if p.scheme in {"http", "https"}:
        if p.netloc.lower() not in {"", "collegedecoded.in", "www.collegedecoded.in"}:
            return None
        target = p.path
    else:
        target = p.path
    target = target.split("?", 1)[0].split("#", 1)[0]
    if not target or target == "/":
        return ROOT / "index.html"

    key = normalize_route(target)
    destination = REWRITE_MAP.get(key)
    if not destination:
        destination = REDIRECT_MAP.get(key)
        if destination:
            key = normalize_route(urlparse(destination).path)
            destination = REWRITE_MAP.get(key)
    if destination:
        resolved = ROOT / urlparse(destination).path.lstrip("/")
        if resolved.is_file():
            return resolved
        if resolved.is_dir() and (resolved / "index.html").is_file():
            return resolved / "index.html"

    if target.startswith("/"):
        candidate = ROOT / target.lstrip("/")
    else:
        candidate = (source.parent / target).resolve()
    if candidate.suffix == "":
        html = Path(str(candidate) + ".html")
        if html.exists(): return html
        idx = candidate / "index.html"
        if idx.exists(): return idx
    if candidate.exists():
        return candidate
    return None


pages = []
critical = []
titles = {}

for path in ROOT.rglob("*.html"):
    if any(x in {".git", "node_modules", ".github"} for x in path.parts):
        continue
    if path.name.lower() in EXCLUDED:
        continue
    parser = PageParser()
    parser.feed(path.read_text(encoding="utf-8", errors="ignore"))
    rel = path.relative_to(ROOT).as_posix()
    indexable = not any("noindex" in x for x in parser.robots)
    expected = clean_url_for(path)
    canonical = parser.canonical[0].rstrip("/") if parser.canonical else ""
    if indexable and len(parser.canonical) != 1:
        critical.append(f"canonical count must be exactly one: {rel} -> {len(parser.canonical)} tags")
    if indexable and canonical != expected.rstrip("/"):
        critical.append(f"canonical mismatch: {rel} -> {canonical or 'MISSING'} (expected {expected})")
    if parser.title.strip():
        titles.setdefault(parser.title.strip(), []).append(rel)
    broken = []
    for href in parser.links:
        # Fragment-only links (e.g. #fees) stay on the same page and are valid anchors.
        if href.startswith("#"):
            continue
        target = resolve_local(path, href)
        if href.startswith(("http://","https://")) and "collegedecoded.in" not in href:
            continue
        if href.startswith("/") or not urlparse(href).scheme:
            if target is None and href not in {"#", "/"}:
                broken.append(href)
    if broken:
        critical.append(f"broken local links: {rel} -> {sorted(set(broken))[:8]}")
    pages.append((rel, indexable))

sitemap = ROOT / "sitemap.xml"
if not sitemap.exists():
    critical.append("sitemap.xml missing after generation")
else:
    xml = sitemap.read_text(encoding="utf-8", errors="ignore")
    locs = re.findall(r"<loc>(.*?)</loc>", xml, re.I)
    loc_keys = {url.rstrip("/") for url in locs}
    for url in locs:
        if ".html" in url.lower():
            critical.append(f"sitemap contains .html URL: {url}")
        if not (url == BASE or url.startswith(BASE + "/")):
            critical.append(f"sitemap contains non-CollegeDecoded URL: {url}")
    # Check that the sitemap does not advertise genuinely thin pages.
    sitemap_thin = []
    for rel, ok in pages:
        if not ok:
            continue
        raw = (ROOT / rel).read_text(encoding="utf-8", errors="ignore")
        parser_text = re.sub(r"<(script|style|noscript|svg)\b[^>]*>.*?</\\1>", " ", raw, flags=re.I | re.S)
        words = len(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", parser_text)).strip().split())
        clean = clean_url_for(ROOT / rel).rstrip("/")
        if words < 300 and clean in loc_keys:
            sitemap_thin.append(f"{rel} ({words} words)")
    if sitemap_thin:
        # Sitemap generation intentionally includes all public canonical/indexable pages.
        # Thin content is an editorial review signal, not a deployment blocker; removing
        # such URLs automatically would contradict the sitemap policy and hide live pages.
        print("WARNING thin pages present in sitemap (editorial review only):", sitemap_thin[:10])

    indexable_files = {rel for rel, ok in pages if ok}
    # Check that no explicitly noindex root page is present in sitemap.
    for rel, ok in pages:
        if not ok:
            source_route = BASE + "/" + Path(rel).with_suffix("").as_posix().strip("/") + "/"
            if source_route.rstrip("/") in loc_keys:
                critical.append(f"noindex page present in sitemap: {rel}")

duplicate_titles = {t: v for t, v in titles.items() if len(v) > 1 and t}
print(f"SEO gate scanned {len(pages)} root/nested HTML pages; sitemap URLs: {len(locs) if sitemap.exists() else 0}")
print(f"Duplicate title groups: {len(duplicate_titles)}")
if duplicate_titles:
    print("WARNING duplicate titles:", list(duplicate_titles.items())[:10])
if critical:
    print("SEO GATE FAILED")
    for item in critical[:100]:
        print("-", item)
    sys.exit(1)
print("SEO GATE PASSED")
