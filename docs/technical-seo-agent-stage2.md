# CollegeDecoded Technical SEO Agent — Stage 2

## Scope

Stage 2 adds an authenticated, read-only crawler to the existing admin workspace.

- Dashboard: `/admin/seo-agent`
- Session API: `/api/seo-agent/session`
- Crawler API: `/api/seo-agent/crawl`

## Discovery sources

The discovery action collects same-host HTTPS URLs from:

1. The canonical homepage.
2. `/robots.txt` sitemap declarations.
3. The default `/sitemap.xml` and sitemap locations declared in robots.txt.
4. Same-host links found on the homepage.

Discovery is capped at 5,000 URLs in the response. The initial dashboard run inspects up to 100 discovered URLs in batches of 10. This is an initial bounded crawl, not yet a full recursive site crawl. URLs discovered through deeper internal-link paths are not guaranteed to be included unless they also appear in the sitemap or homepage links.

## Checks performed

For inspected URLs the crawler records:

- HTTP status and final URL after redirects.
- Response content type and redirect information.
- HTML title and meta description.
- Canonical URL.
- Robots/googlebot meta directives.
- H1 count and internal-link count.
- Basic findings for HTTP errors, missing/long title, missing/long description, missing/mismatched canonical, noindex and missing/multiple H1.

The crawler normalises URLs to HTTPS on `collegedecoded.in`, removes query strings and fragments, and ignores off-site links. It reads robots.txt disallow rules before inspecting URLs found in the discovery response.

## Authentication and safety

- Every crawler request requires the existing HMAC-signed admin session cookie.
- Mutating HTTP methods are not supported; crawler actions are POST requests that only read public pages.
- The crawler cannot edit site files, write to GitHub, create pull requests, merge code or deploy.
- No production website content is modified.

## Current limitations

- The crawler currently discovers from sitemap sources and homepage links; it is not yet a recursive graph crawler.
- Each dashboard run inspects at most 100 URLs to keep serverless execution bounded.
- Findings are held in the browser during the session and can be downloaded as JSON. No durable database has been connected, so results are not retained server-side after the browser session.
- Search Console, Core Web Vitals field data, AI diagnosis and remediation workflows are not connected.
- Robots.txt parsing covers basic user-agent, allow and disallow directives; it is not a complete implementation of every crawler-specific robots extension.

## Preview verification checklist

1. Sign in to the admin workspace.
2. Run URL discovery and verify discovered URL count and source counts.
3. Confirm robots-disallowed URLs are skipped.
4. Inspect a small set of pages and compare status/title/canonical with the live pages.
5. Download the JSON report and verify it contains discovery and inspection timestamps.
6. Confirm crawler requests are read-only and no site files are modified.
7. Keep the work on `feature/technical-seo-agent-stage2`; do not merge or deploy production without explicit approval.
