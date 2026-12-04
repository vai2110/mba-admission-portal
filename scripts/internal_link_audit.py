# Sitewide SEO gate: internal links must resolve and important pages must remain discoverable.
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "internal-link-audit.json"
EXCLUDED = {
    "404.html", "content-audit.html", "college-page-audit-dashboard.html",
    "github-direct-edit-test.html", "irma-deploy-trigger.html", "college.html"
}
BENCHMARKS = {"iim-ahmedabad.html", "sibm-pune.html"}
HELPER_PAGES = {
    "welingkar-mumbai-links.html",
    "welingkar-mumbai-programmes-note.html",
    "welingkar-mumbai-programmes.html",
}


class AnchorParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "a":
            return
        for key, value in attrs:
            if key.lower() == "href" and value is not None:
                self.hrefs.append(value)
                break


def extract_hrefs(html: str):
    parser = AnchorParser()
    parser.feed(html)
    parser.close()
    return parser.hrefs


def route_config():
    candidate = ROOT / "url-migration" / "vercel.json.candidate"
    source = candidate if candidate.is_file() else ROOT / "vercel.json"
    try:
        return json.loads(source.read_text(encoding="utf-8"))
    except Exception:
        return {}

def normalize_route(path: str):
    path = (path or "/").split("?", 1)[0].split("#", 1)[0]
    path = re.sub(r"\.html$", "", path, flags=re.I)
    return path.rstrip("/") or "/"

ROUTE_CONFIG = route_config()
MIGRATION_ACTIVE = (ROOT / "url-migration" / "vercel.json.candidate").is_file()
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

def resolve_rewrite(path: str):
    destination = REWRITE_MAP.get(normalize_route(path))
    if not destination:
        return None
    target = urlsplit(destination).path.lstrip("/")
    file = ROOT / target
    if file.is_file():
        return file.relative_to(ROOT).as_posix()
    if file.is_dir() and (file / "index.html").is_file():
        return (file / "index.html").relative_to(ROOT).as_posix()
    return None

def local_target(href: str):
    """Resolve relative, legacy, and hierarchical URLs to source HTML files."""
    href = href.strip()
    if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
        return None
    parsed = urlsplit(href)
    if parsed.scheme or parsed.netloc:
        if parsed.scheme.lower() not in {"http", "https"} or (parsed.netloc or "").lower() not in {
            "collegedecoded.in", "www.collegedecoded.in"
        }:
            return None
        path = parsed.path or "/"
    else:
        path = parsed.path or href
        if not path.startswith("/"):
            path = "/" + path
    if normalize_route(path) == "/":
        return "index.html"

    resolved = resolve_rewrite(path)
    if resolved:
        return resolved

    # Follow one legacy redirect to the final hierarchical rewrite. This keeps
    # old links resolvable for diagnostics while still reporting them as redirects.
    redirected = REDIRECT_MAP.get(normalize_route(path))
    if redirected:
        redirected_path = urlsplit(redirected).path
        resolved = resolve_rewrite(redirected_path)
        if resolved:
            return resolved

    raw = path.lstrip("/").rstrip("/")
    if not raw:
        return "index.html"
    candidates = [raw]
    if raw.lower().endswith(".html"):
        candidates.append(raw[:-5])
    else:
        candidates.extend([raw + ".html", raw + "/index.html"])
    for candidate in candidates:
        target = ROOT / candidate
        if target.is_file():
            return target.relative_to(ROOT).as_posix()
    return None


def page_role(name: str):
    stem = Path(name).stem
    if stem.endswith("-placements"):
        return "placement"
    return "programme"


def build_clusters(pages):
    names = set(pages)
    cluster_pages = names - HELPER_PAGES
    clusters = {}
    for placement in sorted(n for n in cluster_pages if n.endswith("-placements.html")):
        base = placement[:-len("-placements.html")] + ".html"
        if base not in cluster_pages:
            continue
        programme = []
        prefix = base[:-5]
        for name in cluster_pages:
            if name == base or name == placement:
                continue
            if name.startswith(prefix + "-"):
                programme.append(name)
        clusters[base] = {"overview": base, "placement": placement, "programmes": sorted(programme)}
    return clusters


def main():
    pages = sorted(p.name for p in ROOT.glob("*.html") if p.name not in EXCLUDED)
    page_set = set(pages)
    outgoing = defaultdict(list)
    broken = []
    benchmark_broken = []
    href_count = Counter()
    redirecting_internal_links = []

    for name in pages:
        html = (ROOT / name).read_text(encoding="utf-8")
        for href in extract_hrefs(html):
            href = href.strip()
            target = local_target(href)
            if target is None:
                continue
            href_count[name] += 1
            outgoing[name].append(target)
            parsed = urlsplit(href)
            raw_path = parsed.path or ""
            is_own_domain = (
                parsed.scheme in {"http", "https"}
                and (parsed.netloc or "").lower() in {"collegedecoded.in", "www.collegedecoded.in"}
            )
            normalized_raw_path = normalize_route(raw_path)
            physical_html_alias = (
                raw_path.lower().endswith(".html")
                and (ROOT / raw_path.lstrip("/")).is_file()
            )
            is_redirecting = physical_html_alias
            if MIGRATION_ACTIVE and normalized_raw_path in REDIRECT_MAP:
                is_redirecting = True
            if is_redirecting and not parsed.query and (not parsed.scheme or is_own_domain):
                redirecting_internal_links.append({
                    "source": name, "href": href, "target": normalized_raw_path
                })
            # This audit's cluster/orphan analysis intentionally covers only root-level
            # portal pages. Generated routes (for example /news and /news/<slug>) live
            # under subdirectories, so they are valid when the resolved HTML file exists
            # even though they are not members of the root-level page_set.
            if target not in page_set and not (ROOT / target).is_file():
                item = {"source": name, "href": href, "target": target}
                if name in BENCHMARKS:
                    benchmark_broken.append(item)
                else:
                    broken.append(item)

    incoming = Counter(t for targets in outgoing.values() for t in targets if t in page_set)
    clusters = build_clusters(pages)
    cluster_results = []
    missing_reciprocal = []

    for overview, cluster in clusters.items():
        members = [cluster["overview"], cluster["placement"], *cluster["programmes"]]
        members = [m for m in members if m in page_set]
        for source in members:
            targets = set(outgoing.get(source, []))
            expected = []
            if source == cluster["overview"]:
                expected = [cluster["placement"], *cluster["programmes"]]
            elif source == cluster["placement"]:
                expected = [cluster["overview"], *cluster["programmes"]]
            else:
                expected = [cluster["overview"], cluster["placement"]]
            missing = [x for x in expected if x in page_set and x not in targets]
            if missing:
                missing_reciprocal.append({"source": source, "missing": missing})
        cluster_results.append({
            "overview": cluster["overview"],
            "placement": cluster["placement"],
            "programme_count": len(cluster["programmes"]),
            "programmes": cluster["programmes"],
        })

    orphan_candidates = [
        {"page": p, "role": page_role(p), "incoming_internal_links": incoming[p]}
        for p in pages
        if incoming[p] == 0 and p not in BENCHMARKS and p not in HELPER_PAGES
    ]

    role_counts = Counter()
    for p in pages:
        if p.endswith("-placements.html"):
            role_counts["placement"] += 1
        elif any(x in p for x in ("-mba", "-pgdm", "-btech", "-bba", "-bca", "-bcom", "-pgp", "-epgp", "-executive", "-mms")):
            role_counts["programme"] += 1
        else:
            role_counts["overview_or_hub"] += 1

    report = {
        "scope": "Root-level HTML portal pages; benchmark pages are audited but never modified by this workflow.",
        "summary": {
            "pages_checked": len(pages),
            "pages_with_internal_links": sum(1 for p in pages if outgoing.get(p)),
            "broken_local_links": len(broken),
            "redirecting_internal_links": len(redirecting_internal_links),
            "benchmark_legacy_broken_links": len(benchmark_broken),
            "college_clusters_detected": len(clusters),
            "cluster_reciprocal_gaps": len(missing_reciprocal),
            "zero_incoming_pages": len(orphan_candidates),
            "role_counts": dict(role_counts),
        },
        "college_clusters": cluster_results,
        "reciprocal_link_gaps": missing_reciprocal,
        "broken_local_links": broken,
        "redirecting_internal_links": redirecting_internal_links,
        "benchmark_legacy_broken_links": benchmark_broken,
        "zero_incoming_pages": orphan_candidates,
        "incoming_link_counts": dict(sorted(incoming.items())),
        "outgoing_internal_link_counts": dict(sorted(href_count.items())),
        "benchmarks": sorted(BENCHMARKS),
        "helper_pages_excluded_from_clusters": sorted(HELPER_PAGES),
        "rules": [
            "Overview pages should link to their placement page and every existing dedicated programme page.",
            "Programme pages should link back to the overview and placement page.",
            "Placement pages should link back to the overview and existing programme pages.",
            "Missing pages are not created by this audit; only existing destinations are evaluated.",
            "Benchmark pages are never modified by the Phase 3 automation.",
            "Welingkar helper/hub pages are excluded from reciprocal college clusters because they are navigation utilities, not dedicated programme pages.",
            "Broken links originating from benchmark pages are reported separately and are never modified by the Phase 3 automation."
        ]
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    if broken:
        print("BROKEN LOCAL LINKS:")
        for item in broken:
            print(f"- {item['source']} -> {item['href']}")
    if benchmark_broken:
        print("BENCHMARK LEGACY BROKEN LINKS (NOT MODIFIED):")
        for item in benchmark_broken:
            print(f"- {item['source']} -> {item['href']}")


if __name__ == "__main__":
    main()
