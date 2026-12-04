#!/usr/bin/env python3
"""Read-only URL architecture audit for the CollegeDecoded staging build.

This script does not move files, change canonicals, edit links, create redirects,
or alter the sitemap. It inventories the current public site and proposes
hierarchical destinations for human review before migration rules are applied.
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://collegedecoded.in"
OUT = ROOT / "url-migration"
EXCLUDED_DIRS = {".git", ".github", ".vercel", "node_modules"}
EXCLUDED_FILES = {
    "404.html", "content-audit.html", "college-page-audit-dashboard.html",
    "github-direct-edit-test.html", "irma-deploy-trigger.html",
}
EXAM_SLUGS = {"cat", "xat", "gmat", "cmat", "mat", "nmat", "snap"}
HUBS = {
    "colleges": "/mba-colleges/",
    "mba-colleges-by-location": "/mba-colleges/city/",
    "mba-colleges-by-exam": "/mba-colleges/exam/",
    "mba-colleges-under-10-lakhs": "/mba-colleges/budget/under-10-lakhs/",
    "mba-colleges-under-15-lakhs": "/mba-colleges/budget/under-15-lakhs/",
    "mba-colleges-best-roi": "/rankings/roi/",
    "mba-colleges-without-cat": "/mba-colleges/exam/without-cat/",
    "mba-colleges-accepting-cat": "/mba-colleges/exam/cat/",
    "mba-colleges-accepting-xat": "/mba-colleges/exam/xat/",
    "mba-colleges-accepting-cmat": "/mba-colleges/exam/cmat/",
    "mba-colleges-accepting-mat": "/mba-colleges/exam/mat/",
    "mba-colleges-accepting-snap": "/mba-colleges/exam/snap/",
    "mba-colleges-in-delhi-ncr": "/mba-colleges/city/delhi-ncr/",
    "mba-colleges-in-mumbai": "/mba-colleges/city/mumbai/",
    "mba-cutoff": "/rankings/cutoff/",
    "mba-college-fees": "/rankings/fees/",
    "mba-college-placements": "/rankings/placements/",
    "mba-college-comparison": "/tools/compare/",
    "college-guides": "/guides/",
    "mba-admission-guide": "/guides/admission-timeline/",
    "top-mba-colleges-in-india": "/rankings/nirf/",
    "exams": "/exams/",
    "collegedecoded-team": "/about/team/",
    "contact": "/contact/",
    "privacy": "/privacy/",
    "terms": "/terms/",
}
SECTION_TAILS = {
    "placements": "placements", "fees": "fees", "cutoff": "cutoff",
    "admission": "admission", "hostel": "hostel", "campus": "campus",
    "courses": "courses", "scholarships": "scholarships",
    "rankings": "rankings", "reviews": "reviews",
}
# Existing institutions whose child-page slugs use a short brand/legacy prefix
# rather than the exact profile slug. These aliases are reviewed against the
# repository's existing profile files and are used only to propose destinations.
COLLEGE_PREFIX_ALIASES = {
    "amu-": "amu-aligarh",
    "bhu-": "banaras-hindu-university",
    "bbau-": "bbau-lucknow",
    "cusat-": "cusat-kochi",
    "muj-": "muj-jaipur",
    "kiit-": "kiit-bhubaneswar",
    "srmist-": "srm-institute-science-technology",
    "thapar-institute-": "thapar-institute-of-engineering-technology",
    "soa-": "soa-university-bhubaneswar",
    "jamia-hamdard-": "jamia-hamdard",
    "tsm-": "tsm-madurai",
    "xim-university-": "xim-university-bhubaneswar",
    "indian-institute-of-management-nagpur-": "iim-nagpur",
    "ndim-": "ndim-delhi",
    "jaipuria-lucknow-": "jaipuria-institute-of-management-lucknow",
    "indian-institute-of-management-visakhapatnam-": "iim-visakhapatnam",
    "indian-institute-of-technology-roorkee-": "iit-roorkee",
}
EXTRA_MBA_PROFILES = {"iim-visakhapatnam"}
PROFILE_ALIASES = {
    # Two existing Jaipuria Noida files have the same H1/content intent.
    # Keep both visible in the audit but propose the established directory URL.
    "jaipuria-institute-management-noida": "jaipuria-noida",
}
EXPLICIT_ROUTES = {
    # IIT Roorkee's older long-form pages are separate admission/placement/course
    # intents, not additional college profiles.
    "indian-institute-of-technology-roorkee": ("/mba-colleges/iit-roorkee/admission/", "college-admission", "medium"),
    "indian-institute-of-technology-roorkee-placements": ("/mba-colleges/iit-roorkee/placements/2025/", "college-placement-year", "medium"),
    "indian-institute-of-technology-roorkee-executive-mba": ("/mba-colleges/iit-roorkee/programmes/executive-mba/fees-curriculum/", "mba-programme-detail", "medium"),
    # IIT Kanpur's current registry profile slug is itself an M.Tech programme.
    # The three programme pages need a parent institute profile before routing.
    "iit-kanpur-management-sciences-m-tech": ("", "manual-review", "review"),
    "iit-kanpur-management-sciences-phd": ("", "manual-review", "review"),
    "indian-institute-of-technology-kanpur-mba-programme": ("", "manual-review", "review"),
}
CHILD_PREFIXES = (
    "placements", "admission", "fees", "cutoff", "courses", "course",
    "mba", "pgdm", "pgp", "pgpx", "pgpba", "epgp", "executive",
    "btech", "bba", "bca", "bcom", "mca", "mtech", "msc", "mbbs",
    "law", "llb", "barch", "ipm", "fpm", "hostel", "campus",
    "scholarships", "rankings", "reviews", "programmes", "program",
)

class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = []
        self.h1 = []
        self.hrefs = []
        self.robots = []
        self._title = False
        self._h1 = False
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        tag = tag.lower()
        if tag == "title":
            self._title = True
        elif tag == "h1":
            self._h1 = True
        elif tag == "a" and a.get("href"):
            self.hrefs.append(a["href"].strip())
        elif tag == "meta" and a.get("name", "").lower() in {"robots", "googlebot"}:
            self.robots.append(a.get("content", "").lower())
    def handle_endtag(self, tag):
        if tag.lower() == "title":
            self._title = False
        elif tag.lower() == "h1":
            self._h1 = False
    def handle_data(self, data):
        if self._title:
            self.title.append(data)
        if self._h1:
            self.h1.append(data)

def canonical_from(html: str, rel: Path) -> str:
    m = re.search(r'<link\b(?=[^>]*\brel=["\'][^"\']*canonical[^"\']*["\'])(?=[^>]*\bhref=["\']([^"\']+)["\'])[^>]*>', html, re.I)
    if not m:
        m = re.search(r'<link\b(?=[^>]*\bhref=["\']([^"\']+)["\'])(?=[^>]*\brel=["\'][^"\']*canonical[^"\']*["\'])[^>]*>', html, re.I)
    if m:
        return m.group(1).strip()
    if rel.name == "index.html":
        return BASE + ("/" if rel.parent == Path(".") else "/" + rel.parent.as_posix().strip("/") + "/")
    return BASE + "/" + rel.with_suffix("").as_posix()

def clean_path(url: str) -> str:
    p = urlsplit(url).path or "/"
    p = re.sub(r"\.html$", "", p, flags=re.I)
    return p.rstrip("/") or "/"

def read_management_slugs() -> set[str]:
    path = ROOT / "data" / "management-live-colleges.json"
    if not path.exists():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return set()
    result = set()
    for _, url in data.get("colleges", []):
        if url.startswith(BASE + "/"):
            result.add(urlsplit(url).path.strip("/"))
    return result

def page_files() -> list[Path]:
    files = []
    for p in ROOT.rglob("*.html"):
        rel = p.relative_to(ROOT)
        if any(part in EXCLUDED_DIRS for part in rel.parts):
            continue
        if p.name in EXCLUDED_FILES or rel.as_posix().startswith("url-migration/"):
            continue
        files.append(p)
    return sorted(files)

def profile_roots(files: list[Path], management: set[str]) -> set[str]:
    stems = {p.stem for p in files if p.parent == ROOT and p.name != "index.html"}
    candidates = set(management) | EXTRA_MBA_PROFILES | set(COLLEGE_PREFIX_ALIASES.values())
    for stem in stems:
        prefix = stem + "-"
        children = [s[len(prefix):] for s in stems if s.startswith(prefix)]
        if any(any(tail == x or tail.startswith(x + "-") for x in CHILD_PREFIXES) for tail in children):
            candidates.add(stem)
    # Do not mistake a course/section page for an institution root when a
    # shorter institution root already owns it.
    roots = set(candidates)
    for candidate in candidates:
        if candidate in management:
            continue
        if any(candidate.startswith(parent + "-") for parent in candidates if parent != candidate):
            roots.discard(candidate)
    return roots

def target_for(rel: Path, management: set[str], roots: set[str]) -> tuple[str, str, str]:
    if rel.as_posix() == "index.html":
        return "/", "homepage", "high"
    if rel.parts[:2] == ("college-cms", "content") and rel.name == "overview.html":
        slug = rel.parts[2]
        return (f"/mba-colleges/{slug}/" if slug in management else f"/colleges/{slug}/"), "college-profile", "medium"
    if rel.name == "index.html":
        parts = rel.parts
        if parts[0] == "news":
            return f"/news/{rel.parent.name}/", "news", "medium"
        if parts[0] == "amity-university-kolkata":
            slug = parts[0]
            if len(parts) == 2:
                return f"/colleges/{slug}/", "college-profile", "medium"
            if parts[1] == "courses":
                return f"/colleges/{slug}/courses/{rel.parent.name}/", "college-course", "medium"
            return f"/colleges/{slug}/{parts[1]}/", f"college-{parts[1]}", "medium"
        if parts[0] == "iim-ahmedabad":
            if len(parts) == 2:
                return "/mba-colleges/iim-ahmedabad/", "college-profile", "high"
            return "/mba-colleges/iim-ahmedabad/fees/", "college-fees", "medium"
        return "/" + rel.parent.as_posix().strip("/") + "/", "nested-page", "review"
    stem = rel.stem
    if stem in EXPLICIT_ROUTES:
        return EXPLICIT_ROUTES[stem]
    if stem in HUBS:
        return HUBS[stem], "hub", "high"
    if stem in EXAM_SLUGS:
        return f"/exams/{stem}/", "exam", "high"
    if stem.startswith("compare-") and "-vs-" in stem:
        return f"/compare/{stem.removeprefix('compare-')}/", "comparison", "medium"
    if stem.startswith("news-"):
        return f"/news/{stem[5:]}/", "news", "medium"

    alias_prefix = next((prefix for prefix in sorted(COLLEGE_PREFIX_ALIASES, key=len, reverse=True) if stem.startswith(prefix)), None)
    parent = COLLEGE_PREFIX_ALIASES[alias_prefix] if alias_prefix else next((r for r in sorted(roots, key=len) if stem.startswith(r + "-")), None)
    if stem in PROFILE_ALIASES:
        alias_target = PROFILE_ALIASES[stem]
        return f"/mba-colleges/{alias_target}/", "duplicate-profile-alias", "collision-review"
    if stem in roots:
        section = "mba-colleges" if stem in management or stem in EXTRA_MBA_PROFILES else "colleges"
        return f"/{section}/{stem}/", "college-profile", "high" if stem in management else "medium"
    if parent:
        tail = stem[len(alias_prefix):].strip("-") if alias_prefix else stem[len(parent) + 1:]
        section = "mba-colleges" if parent in management or parent in EXTRA_MBA_PROFILES else "colleges"
        if tail == "placements":
            return f"/{section}/{parent}/placements/", "college-placement", "high"
        if tail.startswith("placements-"):
            return f"/{section}/{parent}/placements/{tail.split('-', 1)[1]}/", "college-placement-year", "medium"
        if tail == "fees":
            return f"/{section}/{parent}/fees/", "college-fees", "high"
        if tail.startswith("fees-"):
            return f"/{section}/{parent}/fees/{tail.split('-', 1)[1]}/", "college-fees-detail", "medium"
        if tail == "hostel-campus":
            return f"/{section}/{parent}/campus/hostel/", "college-hostel", "medium"
        if tail == "hostel":
            return f"/{section}/{parent}/hostel/", "college-hostel", "high"
        if tail == "admission":
            return f"/{section}/{parent}/admission/", "college-admission", "high"
        if tail.startswith("admission-"):
            return f"/{section}/{parent}/admission/{tail.split('-', 1)[1]}/", "college-admission-cycle", "medium"
        first = tail.split("-", 1)[0]
        if first in SECTION_TAILS:
            rest = tail[len(first):].strip("-")
            suffix = ("/" + rest + "/") if rest else "/"
            return f"/{section}/{parent}/{SECTION_TAILS[first]}{suffix}", f"college-{first}", "medium"
        if parent in management or parent in EXTRA_MBA_PROFILES:
            return f"/mba-colleges/{parent}/programmes/{tail}/", "mba-programme", "medium"
        return f"/colleges/{parent}/courses/{tail}/", "college-course", "medium"

    if stem in {"college", "college-page-audit-dashboard"}:
        return "", "legacy-or-internal", "exclude"
    if "guide" in stem or stem.endswith("-admission"):
        return f"/guides/{stem}/", "guide", "low"
    if stem.startswith("mba-colleges-"):
        return f"/mba-colleges/{stem.removeprefix('mba-colleges-')}/", "mba-directory", "low"
    return f"/resources/{stem}/", "unclassified-resource", "review"

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    files = page_files()
    management = read_management_slugs()
    roots = profile_roots(files, management)
    sitemap_path = ROOT / "sitemap.xml"
    sitemap_urls = set(re.findall(r"<loc>\s*(.*?)\s*</loc>", sitemap_path.read_text(encoding="utf-8", errors="ignore"))) if sitemap_path.exists() else set()

    pages = []
    canonical_to_source = {}
    for p in files:
        rel = p.relative_to(ROOT)
        html = p.read_text(encoding="utf-8", errors="replace")
        parser = PageParser()
        try:
            parser.feed(html)
        except Exception:
            pass
        canonical = canonical_from(html, rel)
        cpath = clean_path(canonical)
        noindex = any("noindex" in x for x in parser.robots)
        proposed, kind, confidence = target_for(rel, management, roots)
        pages.append({
            "source_file": rel.as_posix(),
            "old_url": canonical,
            "old_path": cpath,
            "title": re.sub(r"\s+", " ", "".join(parser.title)).strip(),
            "h1": re.sub(r"\s+", " ", "".join(parser.h1)).strip(),
            "proposed_path": proposed,
            "page_type": kind,
            "confidence": confidence,
            "noindex": noindex,
            "in_sitemap": canonical in sitemap_urls and not noindex,
            "internal_outlinks": len([h for h in parser.hrefs if h and not re.match(r"^(?:#|mailto:|tel:|javascript:|data:)", h, re.I)]),
            "inlinks": 0,
        })
        if not noindex and canonical.startswith(BASE):
            canonical_to_source[cpath] = rel.as_posix()

    # Count links to canonical internal page paths to identify orphan candidates.
    inlinks = Counter()
    broken = []
    for row in pages:
        p = ROOT / row["source_file"]
        html = p.read_text(encoding="utf-8", errors="replace")
        parser = PageParser()
        try:
            parser.feed(html)
        except Exception:
            pass
        base_url = row["old_url"] if row["old_url"].startswith(BASE) else BASE + row["old_path"]
        for href in parser.hrefs:
            if not href or re.match(r"^(?:#|mailto:|tel:|javascript:|data:)", href, re.I):
                continue
            resolved = urljoin(base_url, href)
            parts = urlsplit(resolved)
            if parts.netloc and parts.netloc.lower() not in {"collegedecoded.in", "www.collegedecoded.in"}:
                continue
            path = clean_path(resolved)
            if path in canonical_to_source:
                inlinks[path] += 1
    for row in pages:
        row["inlinks"] = inlinks[row["old_path"]]

    eligible = [p for p in pages if not p["noindex"]]
    target_counts = Counter(p["proposed_path"] for p in eligible if p["proposed_path"])
    for p in eligible:
        if p["proposed_path"] and target_counts[p["proposed_path"]] > 1:
            p["confidence"] = "collision-review"
        if not p["in_sitemap"]:
            p["confidence"] = "sitemap-review" if p["confidence"] != "exclude" else p["confidence"]

    rows = sorted(pages, key=lambda p: (p["page_type"], p["old_path"]))
    with (OUT / "route-audit.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else [])
        if rows:
            writer.writeheader()
            writer.writerows(rows)
    (OUT / "route-audit.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    counts = Counter(p["page_type"] for p in rows)
    canonical_counts = Counter(p["old_path"] for p in rows if p["old_url"].startswith(BASE) and not p["noindex"])
    duplicate_canonicals = sum(1 for count in canonical_counts.values() if count > 1)
    sitemap_count = len(sitemap_urls)
    orphan_count = sum(1 for p in eligible if p["inlinks"] == 0 and p["old_path"] != "/")
    collisions = sum(1 for p in eligible if p["confidence"] == "collision-review")
    missing_sitemap = sum(1 for p in eligible if not p["in_sitemap"] and p["confidence"] != "exclude")
    manual_review = sum(1 for p in eligible if p["confidence"] == "review")
    unclassified = sum(1 for p in eligible if p["page_type"] == "unclassified-resource")
    h1_counts = Counter(p["h1"].strip().casefold() for p in eligible if p["h1"].strip())
    duplicate_h1_groups = sum(1 for count in h1_counts.values() if count > 1)
    report = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>CollegeDecoded URL Architecture Audit — Staging</title>
<style>body{{font:14px/1.55 Arial,sans-serif;color:#172b4d;margin:0;background:#f5f8fc}}main{{max-width:1180px;margin:36px auto;padding:0 20px}}h1{{font-size:28px}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}}.card{{background:white;border:1px solid #dbe4f0;border-radius:12px;padding:16px}}.num{{font-size:27px;font-weight:800;color:#1458c8}}table{{width:100%;border-collapse:collapse;background:white;margin-top:20px}}th,td{{padding:9px;border-bottom:1px solid #e5ebf3;text-align:left;vertical-align:top}}th{{background:#edf3fb}}code{{overflow-wrap:anywhere}}.note{{padding:14px;background:#fff7e8;border:1px solid #f5d7a5;border-radius:10px}}</style></head>
<body><main><h1>CollegeDecoded URL Architecture Audit</h1>
<p>Generated from the staging build. Read-only audit: no routes, canonicals, links or production settings were changed.</p>
<div class="grid">
<div class="card"><div class="num">{len(rows)}</div>Total HTML files inventoried</div>
<div class="card"><div class="num">{sitemap_count}</div>URLs in current XML sitemap</div>
<div class="card"><div class="num">{len(eligible)}</div>Indexable HTML pages</div>
<div class="card"><div class="num">{orphan_count}</div>Potential orphan pages</div>
<div class="card"><div class="num">{collisions}</div>Proposed route collisions</div>
<div class="card"><div class="num">{missing_sitemap}</div>Indexable pages missing from sitemap</div>
<div class="card"><div class="num">{duplicate_canonicals}</div>Duplicate canonical source paths</div>
<div class="card"><div class="num">{manual_review}</div>Pages requiring manual routing</div>
<div class="card"><div class="num">{unclassified}</div>Unclassified pages</div>
<div class="card"><div class="num">{duplicate_h1_groups}</div>Duplicate H1 groups</div>
</div>
<p class="note"><strong>Migration safety:</strong> Proposed destinations are recommendations, not redirects. Review route-audit.csv and route-audit.json before applying any URL changes. Pages with review/collision/sitemap-review confidence require manual classification.</p>
<h2>Page-type inventory</h2><table><thead><tr><th>Page type</th><th>Count</th></tr></thead><tbody>
{''.join(f'<tr><td>{k}</td><td>{v}</td></tr>' for k,v in sorted(counts.items()))}
</tbody></table>
<h2>Sample route mapping</h2><table><thead><tr><th>Current URL</th><th>Proposed URL</th><th>Type</th><th>Confidence</th><th>Inlinks</th></tr></thead><tbody>
{''.join('<tr><td><code>'+p['old_path']+'</code></td><td><code>'+p['proposed_path']+'</code></td><td>'+p['page_type']+'</td><td>'+p['confidence']+'</td><td>'+str(p['inlinks'])+'</td></tr>' for p in rows[:120])}
</tbody></table><p>Full inventory: <a href="route-audit.csv">CSV</a> · <a href="route-audit.json">JSON</a></p></main></body></html>"""
    (OUT / "audit.html").write_text(report, encoding="utf-8")
    print("URL ARCHITECTURE AUDIT COMPLETE")
    print(f"HTML files: {len(rows)} | Sitemap URLs: {sitemap_count} | Indexable pages: {len(eligible)}")
    print(f"Potential orphans: {orphan_count} | Route collisions: {collisions} | Manual review: {manual_review} | Unclassified: {unclassified} | Duplicate H1 groups: {duplicate_h1_groups} | Duplicate canonical source paths: {duplicate_canonicals} | Missing sitemap: {missing_sitemap}")
    print("Reports: url-migration/audit.html, route-audit.csv, route-audit.json")

if __name__ == "__main__":
    main()
