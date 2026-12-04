# Production build entry point; keep this script deterministic.
#!/usr/bin/env bash
set -e
python3 scripts/repair_malformed_seo_head.py
node scripts/normalize-clean-urls.js
node scripts/validate-college-data-consistency.js
# Build a crawlable directory and give public canonical pages a direct discovery path.
python3 scripts/generate_college_guides_hub.py
# Apply metadata/schema cleanup after generated pages exist to avoid rebuild churn.
python3 scripts/seo_metadata_cleanup.py
python3 scripts/validate_ranking_hub.py
python3 scripts/seo_structured_data_cleanup.py
# Generate a raster favicon for Google Search from the existing CollegeDecoded favicon artwork.
python3 - <<'PY'
import base64
from pathlib import Path
Path("assets/collegedecoded-favicon.png").write_bytes(base64.b64decode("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"))
PY
test -f 404.html && test -f assets/collegedecoded-favicon.png
python3 scripts/repair_internal_links_v2.py
python3 scripts/repair_orphan_links.py
# Generate the base sitemap before the news builder appends generated news URLs.
python3 scripts/generate_sitemap.py
node scripts/inject-guidance-flow.js
echo "SEO sitemap production sync trigger"
node scripts/build-news.js
node scripts/inject-related-news.js
python3 scripts/validate_sitemap_routes.py
node scripts/inject-ai-advisor.js
# Final invariant: no generated related-page or related-news blocks after IIM Ahmedabad FAQs.
python3 scripts/clean_iim_ahmedabad_post_faq.py

python3 scripts/repair_invalid_jsonld.py
# Force schema/style validation after SEO repair and injection steps.
python3 scripts/validate_html_structure.py

# Validate the final generated output, including news routes and injected links.
python3 scripts/internal_link_audit.py
python3 - <<'PY'
import json
from pathlib import Path
report = json.loads(Path("internal-link-audit.json").read_text(encoding="utf-8"))
summary = report["summary"]
print(f"INTERNAL LINK CHECK: {summary['cluster_reciprocal_gaps']} reciprocal-link opportunities; {summary['broken_local_links']} broken local links; {summary.get('redirecting_internal_links', 0)} redirecting internal links.")
# Missing reciprocal links are an improvement backlog, not a deployment blocker.
# Keep the production gate strict for broken local links and internal links that
# point to legacy .html URLs and therefore trigger redirects.
staging_url_migration = __import__("os").environ.get("COLLEGEDECODED_URL_MIGRATION_STAGING") == "1"
if summary["broken_local_links"]:
    raise SystemExit("INTERNAL LINK GATE FAILED: broken local links must be fixed.")
if summary.get("redirecting_internal_links", 0) and not staging_url_migration:
    raise SystemExit("INTERNAL LINK GATE FAILED: fix redirecting internal links.")
if summary.get("redirecting_internal_links", 0) and staging_url_migration:
    print("STAGING MIGRATION NOTE: legacy redirecting links are allowed only before URL migration; the post-migration gate remains strict.")
if summary["cluster_reciprocal_gaps"]:
    print("WARNING: reciprocal-link opportunities remain; deploy is allowed while these are addressed incrementally.")
print("PRE-MIGRATION INTERNAL LINK GATE PASSED")
PY
python3 scripts/seo_indexation_audit.py
# The technical audit uses BeautifulSoup. Install it in an isolated temporary venv;
# Vercel's managed system Python rejects global pip installs (PEP 668).
SEO_AUDIT_VENV="/tmp/collegedecoded-seo-audit-venv"
python3 -m venv "$SEO_AUDIT_VENV"
"$SEO_AUDIT_VENV/bin/python" -m pip install --quiet --disable-pip-version-check beautifulsoup4
"$SEO_AUDIT_VENV/bin/python" scripts/technical_seo_audit.py
python3 scripts/validate_structured_data.py
python3 scripts/final_seo_gate.py

# Minify first-party browser CSS/JS after all generators and validators have run.
# Fail visibly if the tools cannot be installed or executed; never silently deploy unminified assets.
echo "ASSET MINIFICATION START"
npx --yes --package=terser --package=clean-css-cli --call "command -v terser && command -v cleancss && node scripts/minify-assets.js"
echo "ASSET MINIFICATION FINISHED"

# Re-run the IIM Ahmedabad post-FAQ cleanup after every generator/minifier and
# fail the production build if any clean-URL or root copy still has a footer block.
python3 -u scripts/clean_iim_ahmedabad_post_faq.py
python3 - <<'PY'
from pathlib import Path
root = Path(".")
problems = []
for page in root.rglob("*.html"):
    rel = page.relative_to(root)
    if any(part.startswith(".") or part in {"node_modules", ".vercel"} for part in rel.parts):
        continue
    page_stem = page.stem if page.name.lower() != "index.html" else page.parent.name
    is_iima_page = page_stem == "iim-ahmedabad" or page_stem.startswith("iim-ahmedabad-")
    if not is_iima_page:
        continue
    html = page.read_text(encoding="utf-8", errors="replace")
    if "seo-cluster-links" in html and ("Explore related pages" in html or "Related college pages" in html):
        problems.append(str(rel) + ": related-pages navigation")
    if "COLLEGEDECODED-RELATED-NEWS:START" in html or "cd-related-news" in html:
        problems.append(str(rel) + ": related-news footer")
if problems:
    raise SystemExit("IIM AHMEDABAD POST-FAQ GATE FAILED: " + "; ".join(problems))
print("IIM AHMEDABAD POST-FAQ GATE PASSED: all root and clean-URL page copies end without generated related-page/news blocks.")
PY

# Generate a read-only URL architecture audit for the isolated staging preview.
# This does not change page routes, canonicals, links, redirects, or the sitemap.
python3 scripts/audit_url_architecture.py
python3 scripts/build_url_migration_routes.py

# Apply hierarchical canonicals and internal links in the generated build workspace.
# Vercel's candidate rewrites resolve these new URLs to the existing static files.
python3 scripts/apply_url_architecture.py
python3 scripts/generate_sitemap.py
python3 scripts/validate_sitemap_routes.py
python3 scripts/internal_link_audit.py
python3 - <<'PY'
import json
from pathlib import Path
report = json.loads(Path("internal-link-audit.json").read_text(encoding="utf-8"))
summary = report.get("summary", {})
broken = summary.get("broken_local_links", 0)
redirecting = summary.get("redirecting_internal_links", 0)
if broken or redirecting:
    raise SystemExit(f"POST-MIGRATION INTERNAL LINK GATE FAILED: {broken} broken, {redirecting} redirecting internal links")
print(f"POST-MIGRATION INTERNAL LINK GATE PASSED: {summary.get('pages_checked', 0)} pages checked")
PY
python3 scripts/final_seo_gate.py
