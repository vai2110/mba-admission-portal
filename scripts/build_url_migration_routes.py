#!/usr/bin/env python3
"""Generate a reviewable Vercel route candidate from the URL audit.

This script writes url-migration/route-map.json and
url-migration/vercel.json.candidate. It NEVER overwrites vercel.json.
Only high/medium-confidence, indexable, sitemap-listed routes are proposed.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "url-migration" / "route-audit.json"
VERCEL = ROOT / "vercel.json"
OUT = ROOT / "url-migration"
MAX_REDIRECTS = 1024
MAX_REWRITES = 1024

def source_key(value: str) -> str:
    value = (value or "").strip()
    if value != "/" and value.endswith("/"):
        value = value.rstrip("/")
    return value or "/"

def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))

def main():
    if not AUDIT.is_file():
        raise SystemExit("ROUTE MAP FAILED: run scripts/audit_url_architecture.py first")
    audit = load_json(AUDIT)
    config = load_json(VERCEL)
    existing_redirects = list(config.get("redirects", []))
    existing_rewrites = list(config.get("rewrites", []))

    eligible = []
    excluded = []
    target_counts = Counter(
        row["proposed_path"] for row in audit
        if row.get("proposed_path") and not row.get("noindex")
    )

    for row in audit:
        base = {
            "source_file": row.get("source_file", ""),
            "old_url": row.get("old_url", ""),
            "old_path": row.get("old_path", ""),
            "new_path": row.get("proposed_path", ""),
            "page_type": row.get("page_type", ""),
            "confidence": row.get("confidence", ""),
            "in_sitemap": bool(row.get("in_sitemap")),
            "noindex": bool(row.get("noindex")),
            "inlinks": int(row.get("inlinks") or 0),
        }
        if base["noindex"]:
            base["status"] = "excluded_noindex"
        elif base["confidence"] == "exclude":
            base["status"] = "excluded_internal_or_legacy"
        elif base["confidence"] in {"review", "collision-review", "low", "sitemap-review"} or not base["new_path"]:
            base["status"] = "manual_review"
        elif not base["in_sitemap"]:
            base["status"] = "not_in_sitemap"
        elif base["old_path"] == "/":
            base["status"] = "homepage_unchanged"
        elif target_counts[base["new_path"]] > 1:
            base["status"] = "target_collision"
        else:
            base["status"] = "ready"
            eligible.append(base)
        excluded.append(base)

    # Identify source rules that can be replaced by the migration. Preserve all
    # unrelated redirects/rewrites, including intentionally retired 410 routes.
    mapped_old = set()
    mapped_new = set()
    for row in eligible:
        mapped_old.add(source_key(row["old_path"]))
        mapped_new.add(source_key(row["new_path"]))

    def old_source_match(source: str) -> bool:
        key = source_key(source)
        if key in mapped_old:
            return True
        if key.endswith(".html") and source_key(key[:-5]) in mapped_old:
            return True
        return False

    def new_source_match(source: str) -> bool:
        key = source_key(source)
        return key in mapped_new

    # A pre-existing redirect on a destination path would redirect the new
    # canonical route away. Do not silently overwrite it.
    destination_conflicts = []
    for row in eligible:
        target = source_key(row["new_path"])
        for rule in existing_redirects:
            if source_key(rule.get("source", "")) == target:
                destination = source_key(rule.get("destination", ""))
                if destination != target:
                    destination_conflicts.append({
                        "new_path": row["new_path"],
                        "existing_source": rule.get("source"),
                        "existing_destination": rule.get("destination"),
                        "source_file": row["source_file"],
                    })

    if destination_conflicts:
        blocked = {x["source_file"] for x in destination_conflicts}
        for row in eligible:
            if row["source_file"] in blocked:
                row["status"] = "existing_destination_conflict"
        eligible = [row for row in eligible if row["status"] == "ready"]
        mapped_old = {source_key(row["old_path"]) for row in eligible}
        mapped_new = {source_key(row["new_path"]) for row in eligible}

    old_to_new = {source_key(row["old_path"]): row["new_path"] for row in eligible}

    def remap_destination(destination: str) -> str:
        parts = urlsplit(destination or "")
        if parts.scheme and parts.netloc.lower() not in {"collegedecoded.in", "www.collegedecoded.in"}:
            return destination
        key = source_key(parts.path)
        if key.endswith(".html"):
            key = source_key(key[:-5])
        target = old_to_new.get(key)
        if not target:
            return destination
        return urlunsplit((parts.scheme, parts.netloc, target, parts.query, parts.fragment))

    kept_redirects = []
    redirect_chain_repairs = []
    for rule in existing_redirects:
        source = rule.get("source", "")
        if old_source_match(source) or new_source_match(source):
            continue
        updated = dict(rule)
        original_destination = updated.get("destination", "")
        new_destination = remap_destination(original_destination)
        if new_destination != original_destination:
            redirect_chain_repairs.append({
                "source": source,
                "old_destination": original_destination,
                "new_destination": new_destination,
            })
            updated["destination"] = new_destination
        kept_redirects.append(updated)

    kept_rewrites = [
        rule for rule in existing_rewrites
        if not old_source_match(rule.get("source", ""))
        and not new_source_match(rule.get("source", ""))
    ]

    redirects = list(kept_redirects)
    rewrites = list(kept_rewrites)
    for row in eligible:
        old_path = row["old_path"]
        new_path = row["new_path"]
        redirects.append({
            "source": old_path,
            "destination": new_path,
            "permanent": True,
        })
        # Preserve a direct .html redirect only when one already exists. For
        # other .html aliases, cleanUrls performs the legacy .html cleanup and
        # the clean path redirect then sends users to the new hierarchy.
        if any(source_key(rule.get("source", "")) == source_key(old_path + ".html") for rule in existing_redirects):
            redirects.append({
                "source": old_path + ".html",
                "destination": new_path,
                "permanent": True,
            })
        rewrites.append({
            "source": new_path,
            "destination": "/" + row["source_file"].lstrip("/"),
        })

    redirect_sources = [source_key(x.get("source", "")) for x in redirects]
    rewrite_sources = [source_key(x.get("source", "")) for x in rewrites]
    duplicate_redirect_sources = sorted(k for k, n in Counter(redirect_sources).items() if n > 1)
    duplicate_rewrite_sources = sorted(k for k, n in Counter(rewrite_sources).items() if n > 1)
    redirect_map = {source_key(x.get("source", "")): x.get("destination", "") for x in redirects}
    redirect_chains = []
    for rule in redirects:
        destination_path = source_key(urlsplit(rule.get("destination", "")).path)
        source_path = source_key(rule.get("source", ""))
        if destination_path in redirect_map and destination_path != source_path:
            redirect_chains.append({
                "source": rule.get("source"),
                "destination": rule.get("destination"),
                "next_destination": redirect_map[destination_path],
            })
    if duplicate_redirect_sources or duplicate_rewrite_sources:
        raise SystemExit(
            "ROUTE MAP FAILED: duplicate Vercel sources: "
            + repr({"redirects": duplicate_redirect_sources[:20], "rewrites": duplicate_rewrite_sources[:20]})
        )
    if len(redirects) > MAX_REDIRECTS or len(rewrites) > MAX_REWRITES:
        raise SystemExit(
            f"ROUTE MAP FAILED: Vercel route limits exceeded ({len(redirects)} redirects, {len(rewrites)} rewrites)"
        )

    candidate = dict(config)
    candidate["trailingSlash"] = True
    candidate["redirects"] = redirects
    candidate["rewrites"] = rewrites

    ready_sources = {row["source_file"] for row in eligible}
    for row in excluded:
        if row["status"] == "ready" and row["source_file"] not in ready_sources:
            row["status"] = "blocked_by_existing_destination_conflict"

    summary = {
        "audit_pages": len(audit),
        "ready_routes": len(eligible),
        "manual_review_routes": sum(1 for x in excluded if x["status"] in {"manual_review", "target_collision", "existing_destination_conflict", "blocked_by_existing_destination_conflict"}),
        "noindex_excluded": sum(1 for x in excluded if x["status"] == "excluded_noindex"),
        "internal_excluded": sum(1 for x in excluded if x["status"] == "excluded_internal_or_legacy"),
        "redirects_after_merge": len(redirects),
        "rewrites_after_merge": len(rewrites),
        "existing_destination_conflicts": destination_conflicts,
        "redirect_chain_repairs": redirect_chain_repairs,
        "redirect_chains_after_merge": redirect_chains,
        "duplicate_redirect_sources": duplicate_redirect_sources,
        "duplicate_rewrite_sources": duplicate_rewrite_sources,
        "production_config_modified": False,
    }
    (OUT / "route-map.json").write_text(
        json.dumps({"summary": summary, "routes": excluded}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (OUT / "vercel.json.candidate").write_text(
        json.dumps(candidate, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print("VERCEL ROUTE CANDIDATE GENERATED (not applied)")
    print(json.dumps(summary, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
