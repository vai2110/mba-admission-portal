from pathlib import Path
import re
import json
import subprocess
from datetime import datetime, timezone
from xml.sax.saxutils import escape
from html.parser import HTMLParser

BASE_URL = "https://collegedecoded.in"
ROOT = Path(__file__).resolve().parents[1]

def staged_trailing_slash_enabled():
    # Only switch sitemap URL formatting after the candidate migration map is
    # generated. Earlier build stages must validate the legacy canonicals.
    candidate = ROOT / "url-migration" / "vercel.json.candidate"
    if not candidate.is_file():
        return False
    try:
        return json.loads(candidate.read_text(encoding="utf-8")).get("trailingSlash") is True
    except Exception:
        return False

TRAILING_SLASH = staged_trailing_slash_enabled()

def normalize_public_url(url):
    if url in {BASE_URL, BASE_URL + "/"}:
        return BASE_URL + "/" if TRAILING_SLASH else url
    return url.rstrip("/") + "/" if TRAILING_SLASH else url.rstrip("/")


# Internal/test pages that must never be included in the public sitemap.
EXCLUDED_PATHS = {
    "college-page-audit-dashboard.html",
    "content-audit.html",
    "github-direct-edit-test.html",
    "irma-deploy-trigger.html",
    "github-direct-edit-test.html",
    # Legacy dynamic IIM Ahmedabad route; canonical entity URL is /iim-ahmedabad.
    "college.html",
    # Legacy .html alias is redirected by Vercel cleanUrls; never advertise it in sitemap.
    "iim-ahmedabad.html",
    # Legacy JMI placement alias; permanently redirected to the descriptive canonical route.
    "jmi-placements.html",
}

# URL -> latest source modification date.
url_dates = {}
url_signatures = {}

# Do not use a fixed word-count threshold to decide sitemap eligibility.
# Every public, canonical, indexable page may be included; thin pages should be
# improved editorially rather than silently omitted from the sitemap.

class _TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0
    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"script", "style", "noscript", "svg"}:
            self.skip += 1
    def handle_endtag(self, tag):
        if tag.lower() in {"script", "style", "noscript", "svg"} and self.skip:
            self.skip -= 1
    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

class _RobotsParser(HTMLParser):
    """Read robots directives regardless of HTML attribute order."""
    def __init__(self):
        super().__init__()
        self.noindex = False
    def handle_starttag(self, tag, attrs):
        if tag.lower() != "meta":
            return
        values = dict(attrs)
        name = (values.get("name") or "").strip().lower()
        content = (values.get("content") or "").strip().lower()
        if name in {"robots", "googlebot"} and re.search(r"\bnoindex\b", content):
            self.noindex = True

def has_noindex_directive(html):
    parser = _RobotsParser()
    parser.feed(html)
    return parser.noindex


def visible_word_count(html):
    parser = _TextParser()
    parser.feed(html)
    return len(re.sub(r"\s+", " ", " ".join(parser.parts)).strip().split())


def file_lastmod(path: Path) -> str:
    """Return the latest Git commit date for a file, with mtime fallback."""
    try:
        result = subprocess.run(
            ["git", "log", "-1", "--format=%cI", "--", str(path.relative_to(ROOT))],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        value = result.stdout.strip()
        if value:
            return value[:10]
    except Exception:
        pass

    try:
        return datetime.fromtimestamp(
            path.stat().st_mtime, tz=timezone.utc
        ).date().isoformat()
    except Exception:
        return datetime.now(timezone.utc).date().isoformat()


# Find all HTML pages in the repository.
for html_file in ROOT.rglob("*.html"):

    # Ignore technical/system folders.
    if any(part in {".git", "node_modules", ".github"} for part in html_file.parts):
        continue

    # Ignore known internal/test pages.
    if html_file.name.lower() in EXCLUDED_PATHS:
        continue

    try:
        content = html_file.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue

    # Skip pages explicitly marked noindex. Parse attributes instead of
    # relying on name-before-content ordering; CMS and repaired legacy heads
    # use both valid attribute orders.
    if has_noindex_directive(content):
        continue

    # Look for canonical URL.
    canonical_match = re.search(
        r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']',
        content,
        re.IGNORECASE,
    )

    if not canonical_match:
        canonical_match = re.search(
            r'<link[^>]+href=["\']([^"\']+)["\'][^>]+rel=["\']canonical["\']',
            content,
            re.IGNORECASE,
        )

    if canonical_match:
        url = canonical_match.group(1).strip()

        # Only include CollegeDecoded canonical URLs.
        if url == BASE_URL or url.startswith(BASE_URL + "/"):
            url = normalize_public_url(url)
        else:
            continue

    else:
        # Fallback: convert HTML filename to clean URL.
        relative = html_file.relative_to(ROOT)

        if relative.name.lower() == "index.html":
            url = BASE_URL + "/"
        else:
            path_without_extension = relative.with_suffix("")
            url = BASE_URL + "/" + str(path_without_extension).replace("\\", "/")
            if TRAILING_SLASH:
                url = url.rstrip("/") + "/"

    # Use the page's canonical URL when one is declared.
    # This prevents legacy /overview and other implementation filenames from
    # leaking into the sitemap when the page canonicals to a clean URL.
    if canonical_match:
        canonical_url = canonical_match.group(1).strip()
        if canonical_url == BASE_URL or canonical_url == BASE_URL + "/":
            # Preserve the exact homepage canonical URL. The homepage declares
            # https://collegedecoded.in/, so the sitemap must use that same URL.
            url = canonical_url
        elif canonical_url.startswith(BASE_URL + "/"):
            url = normalize_public_url(canonical_url)
        else:
            continue
    else:
        relative = html_file.relative_to(ROOT)
        if relative.name.lower() == "index.html":
            url = BASE_URL
        else:
            url = BASE_URL + "/" + str(relative.with_suffix("")).replace("\\", "/")
            if TRAILING_SLASH:
                url = url.rstrip("/") + "/"

    # Never advertise a legacy .html URL in the sitemap, even if a stale canonical tag exists.
    if re.search(r"\.html(?:$|[?#])", url, re.IGNORECASE):
        continue

    # Keep only clean HTTPS URLs on the canonical origin, without query or fragment variants.
    if not url.startswith(BASE_URL) or "?" in url or "#" in url:
        continue

    lastmod = file_lastmod(html_file)
    url_dates[url] = max(url_dates.get(url, ""), lastmod)

# Explicitly include the IIM Ahmedabad clean canonical URL.
# Its only source file is the legacy .html filename, intentionally excluded
# above. Publish the canonical clean URL once, but never the legacy URL.
iima_source = ROOT / "iim-ahmedabad.html"
iima_url = BASE_URL + "/iim-ahmedabad"
if iima_source.is_file():
    try:
        iima_html = iima_source.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        iima_html = ""
    # The source page declares this exact clean canonical URL. Check both
    # supported quote styles and allow either attribute order without complex
    # quote-sensitive regexes in the build script.
    has_clean_canonical = (
        ('rel="canonical"' in iima_html.lower() or "rel='canonical'" in iima_html.lower())
        and iima_url.lower() in iima_html.lower()
    )
    is_indexable = "noindex" not in iima_html.lower()
    if has_clean_canonical and is_indexable:
        url_dates[iima_url] = max(url_dates.get(iima_url, ""), file_lastmod(iima_source))

# Sort URLs for a stable sitemap.
urls = sorted(url_dates)

# Build XML.
xml_lines = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
]

for url in urls:
    xml_lines.extend(
        [
            "  <url>",
            f"    <loc>{escape(url)}</loc>",
            f"    <lastmod>{escape(url_dates[url])}</lastmod>",
            "  </url>",
        ]
    )

xml_lines.append("</urlset>")

# Write sitemap.
sitemap_path = ROOT / "sitemap.xml"
sitemap_path.write_text(
    "\n".join(xml_lines) + "\n",
    encoding="utf-8",
)

print(f"Sitemap generated successfully with {len(urls)} canonical, indexable URLs and lastmod dates.")
