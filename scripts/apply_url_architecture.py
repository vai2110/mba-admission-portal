#!/usr/bin/env python3
"""Apply the reviewed hierarchical URL map to generated HTML output only.

The source HTML files remain in their existing repository locations. Vercel
rewrites in url-migration/vercel.json.candidate serve each new public path from
its existing static file. This script updates canonical/social/structured-data
URLs and internal hrefs in the build workspace; it does not edit vercel.json.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://collegedecoded.in"
ROUTE_MAP = ROOT / "url-migration" / "route-map.json"
REPORT = ROOT / "url-migration" / "post-migration-validation.json"
SKIP_DIRS = {".git", ".github", ".vercel", "node_modules"}

def clean_path(path: str) -> str:
    path = path or "/"
    path = re.sub(r"\.html$", "", path, flags=re.I)
    return path.rstrip("/") or "/"

def page_base_url(path: Path, html: str) -> str:
    m = re.search(
        r'<link\b(?=[^>]*\brel=["\'][^"\']*canonical[^"\']*["\'])(?=[^>]*\bhref=["\']([^"\']+)["\'])[^>]*>',
        html, re.I
    )
    if not m:
        m = re.search(
            r'<link\b(?=[^>]*\bhref=["\']([^"\']+)["\'])(?=[^>]*\brel=["\'][^"\']*canonical[^"\']*["\'])[^>]*>',
            html, re.I
        )
    if m:
        return m.group(1).strip()
    rel = path.relative_to(ROOT).as_posix()
    if rel == "index.html":
        return BASE + "/"
    if rel.endswith("/index.html"):
        return BASE + "/" + rel[:-len("/index.html")].strip("/") + "/"
    return BASE + "/" + rel[:-5] if rel.endswith(".html") else BASE + "/" + rel

def load_routes():
    data = json.loads(ROUTE_MAP.read_text(encoding="utf-8"))
    mapping = {}
    for row in data.get("routes", []):
        if row.get("status") != "ready":
            continue
        old_path = clean_path(row.get("old_path", ""))
        new_path = row.get("new_path", "")
        if old_path != "/" and new_path:
            mapping[old_path] = new_path
    return mapping

def load_redirects():
    candidate = ROOT / "url-migration" / "vercel.json.candidate"
    if not candidate.is_file():
        return {}
    config = json.loads(candidate.read_text(encoding="utf-8"))
    rewrite_sources = {
        clean_path(rule.get("source", ""))
        for rule in config.get("rewrites", [])
        if rule.get("source")
    }
    redirects = {}
    for rule in config.get("redirects", []):
        source = clean_path(rule.get("source", ""))
        destination = urlsplit(rule.get("destination", "")).path
        if source != "/" and destination and clean_path(destination) in rewrite_sources:
            redirects[source] = destination
    return redirects

def rewrite_href(value: str, base_url: str, mapping: dict[str, str], redirects: dict[str, str]) -> tuple[str, bool]:
    value = value.strip()
    if not value or value.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
        return value, False
    parts = urlsplit(value)
    absolute = bool(parts.scheme or parts.netloc)
    if absolute and (parts.netloc or "").lower() not in {"collegedecoded.in", "www.collegedecoded.in"}:
        return value, False
    resolved = urlsplit(urljoin(base_url, value))
    key = clean_path(resolved.path)
    new_path = mapping.get(key) or redirects.get(key)
    # For manual-review routes that stay at their current clean URL, still
    # remove .html from internal links so cleanUrls/trailingSlash do not add
    # avoidable redirects.
    if not new_path:
        physical = ROOT / resolved.path.lstrip("/")
        if resolved.path.lower().endswith(".html") and physical.is_file():
            new_path = key + "/"
        elif not resolved.path.endswith("/"):
            html_file = ROOT / (resolved.path.lstrip("/") + ".html")
            directory_index = ROOT / resolved.path.lstrip("/") / "index.html"
            if html_file.is_file() or directory_index.is_file():
                new_path = key + "/"
    if not new_path:
        return value, False
    if absolute:
        return urlunsplit(("https", "collegedecoded.in", new_path, parts.query, parts.fragment)), True
    return urlunsplit(("", "", new_path, parts.query, parts.fragment)), True

def build_absolute_url_pattern(mapping: dict[str, str]):
    if not mapping:
        return None
    alternatives = "|".join(
        re.escape(path) for path in sorted(mapping, key=len, reverse=True)
    )
    pattern = (
        r'(?P<host>(?:https?:)?//(?:www\.)?collegedecoded\.in)'
        r'(?P<old_path>' + alternatives + r')'
        r'(?:\.html)?/?(?=[?#"\'\s]|$)'
    )
    return re.compile(pattern, re.I)

def rewrite_html(
    html: str,
    page: Path,
    mapping: dict[str, str],
    redirects: dict[str, str],
    absolute_pattern,
    absolute_mapping: dict[str, str],
) -> tuple[str, int]:
    base_url = page_base_url(page, html)
    changed_hrefs = 0
    href_pattern = re.compile(r'(?P<prefix>\bhref\s*=\s*)(?P<quote>["\'])(?P<value>.*?)(?P=quote)', re.I)

    def href_repl(match):
        nonlocal changed_hrefs
        updated, changed = rewrite_href(match.group("value"), base_url, mapping, redirects)
        if changed:
            changed_hrefs += 1
        return match.group("prefix") + match.group("quote") + updated + match.group("quote")

    html = href_pattern.sub(href_repl, html)

    if absolute_pattern:
        def absolute_repl(match):
            old_path = clean_path(match.group("old_path").lower())
            new_path = absolute_mapping.get(old_path)
            return BASE + new_path if new_path else match.group(0)
        html = absolute_pattern.sub(absolute_repl, html)
    return html, changed_hrefs


def main():
    if not ROUTE_MAP.is_file():
        raise SystemExit("URL APPLY FAILED: missing url-migration/route-map.json")
    mapping = load_routes()
    redirects = load_redirects()
    if not mapping:
        raise SystemExit("URL APPLY FAILED: route map contains no ready routes")

    absolute_mapping = {**redirects, **mapping}
    absolute_pattern = build_absolute_url_pattern(absolute_mapping)
    changed_files = 0
    hrefs_updated = 0
    html_pages = []
    for directory, subdirs, filenames in os.walk(ROOT):
        subdirs[:] = [name for name in subdirs if name not in SKIP_DIRS and name != "url-migration"]
        for filename in filenames:
            if filename.lower().endswith(".html"):
                html_pages.append(Path(directory) / filename)

    for page in sorted(html_pages):
        original = page.read_text(encoding="utf-8", errors="replace")
        updated, count = rewrite_html(original, page, mapping, redirects, absolute_pattern, absolute_mapping)
        if updated != original:
            page.write_text(updated, encoding="utf-8")
            changed_files += 1
            hrefs_updated += count

    # Verify that every ready route now has its new canonical URL on its source
    # page, and count any residual old-path references in href attributes.
    legacy_paths = set(mapping) | set(redirects)
    legacy_exact = {path.lower(): path for path in legacy_paths}
    legacy_html = {(path + ".html").lower(): path for path in legacy_paths}
    missing_canonical = []
    residual_old_hrefs = []
    for row in json.loads(ROUTE_MAP.read_text(encoding="utf-8")).get("routes", []):
        if row.get("status") != "ready":
            continue
        source = ROOT / row["source_file"]
        if not source.is_file():
            missing_canonical.append(row["source_file"] + " (source file missing)")
            continue
        html = source.read_text(encoding="utf-8", errors="replace")
        canonical = re.search(
            r'<link\b(?=[^>]*\brel=["\'][^"\']*canonical[^"\']*["\'])(?=[^>]*\bhref=["\']([^"\']+)["\'])[^>]*>',
            html, re.I
        )
        if not canonical:
            canonical = re.search(
                r'<link\b(?=[^>]*\bhref=["\']([^"\']+)["\'])(?=[^>]*\brel=["\'][^"\']*canonical[^"\']*["\'])[^>]*>',
                html, re.I
            )
        if not canonical or canonical.group(1).rstrip("/") != (BASE + row["new_path"]).rstrip("/"):
            missing_canonical.append(row["source_file"])
        for match in re.finditer(r'\bhref\s*=\s*["\']([^"\']+)["\']', html, re.I):
            href = match.group(1)
            parsed_href = urlsplit(href)
            if parsed_href.scheme and (parsed_href.netloc or "").lower() not in {"collegedecoded.in", "www.collegedecoded.in"}:
                continue
            raw_path = parsed_href.path
            if not raw_path.startswith("/"):
                continue
            legacy_match = legacy_exact.get(raw_path.lower()) or legacy_html.get(raw_path.lower())
            if legacy_match:
                residual_old_hrefs.append({
                    "source_file": row["source_file"],
                    "old_path": legacy_match,
                    "href": href,
                })


    report = {
        "ready_routes": len(mapping),
        "html_files_changed": changed_files,
        "internal_href_values_updated": hrefs_updated,
        "missing_or_wrong_canonicals": missing_canonical,
        "residual_legacy_hrefs": residual_old_hrefs[:100],
        "residual_legacy_href_count": len(residual_old_hrefs),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("URL ARCHITECTURE HTML TRANSFORM COMPLETE")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if missing_canonical:
        raise SystemExit("URL APPLY FAILED: one or more canonical tags do not match the new route map")

if __name__ == "__main__":
    main()
