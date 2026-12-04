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

# The established build now runs the route audit, builds the candidate,
# applies approved canonicals/internal links, rebuilds the sitemap and runs
# the strict post-migration internal-link and SEO gates.
export COLLEGEDECODED_URL_MIGRATION_STAGING=1
bash scripts/vercel-build.sh

# The workflow also commits this candidate to the staging branch. Copying it
# here ensures this deployment's output includes the approved route config.
test -s url-migration/vercel.json.candidate
cp url-migration/vercel.json.candidate vercel.json
python3 scripts/validate_sitemap_routes.py
python3 scripts/final_seo_gate.py

echo "STAGING URL MIGRATION BUILD PASSED."
