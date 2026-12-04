#!/usr/bin/env bash
# Isolated URL architecture migration build. This script is only valid for the
# dedicated Vercel Preview deployment of architecture/url-structure-staging.
set -euo pipefail

EXPECTED_BRANCH="architecture/url-structure-staging"
if [[ "${VERCEL_ENV:-}" != "preview" ]]; then
  echo "REFUSING URL migration build: VERCEL_ENV must be preview."
  exit 1
fi
if [[ "${VERCEL_GIT_COMMIT_REF:-}" != "$EXPECTED_BRANCH" ]]; then
  echo "REFUSING URL migration build: expected branch $EXPECTED_BRANCH; got ${VERCEL_GIT_COMMIT_REF:-<unset>}."
  exit 1
fi

echo "STAGING URL MIGRATION BUILD — branch=$EXPECTED_BRANCH; environment=preview"
echo "Production domains, DNS, main branch and Search Console are outside this build."

# Run the established site build and its read-only route audit first.
bash scripts/vercel-build.sh

# Apply only routes that passed the existing confidence, sitemap, and collision
# gates. The script edits the ephemeral Vercel build workspace, not Git history.
python3 scripts/apply_url_architecture.py

# Activate the generated route candidate only inside this Preview build.
test -s url-migration/vercel.json.candidate
cp url-migration/vercel.json.candidate vercel.json

# Rebuild the sitemap against the migrated canonicals and validate every route.
python3 scripts/generate_sitemap.py
python3 scripts/validate_sitemap_routes.py

# Fail closed on redirect loops/chains or duplicate route declarations.
python3 - <<'PY'
import json
from pathlib import Path
p = Path("url-migration/route-map.json")
data = json.loads(p.read_text(encoding="utf-8"))
summary = data.get("summary", {})
checks = {
    "ready_routes": summary.get("ready_routes", 0),
    "redirect_chains_after_merge": summary.get("redirect_chains_after_merge", []),
    "duplicate_redirect_sources": summary.get("duplicate_redirect_sources", []),
    "duplicate_rewrite_sources": summary.get("duplicate_rewrite_sources", []),
}
print("STAGING ROUTE SAFETY CHECK:", json.dumps(checks, ensure_ascii=False))
if not checks["ready_routes"]:
    raise SystemExit("No approved routes were eligible for staging.")
for key in ("redirect_chains_after_merge", "duplicate_redirect_sources", "duplicate_rewrite_sources"):
    if checks[key]:
        raise SystemExit(f"Unsafe route configuration: {key} is not empty.")
print("STAGING URL MIGRATION BUILD PASSED.")
PY
