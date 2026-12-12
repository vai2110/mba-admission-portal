# CollegeDecoded Technical SEO Agent — Stage 2

## Scope

Stage 2 provides an authenticated, read-only crawler in the admin workspace.

- Dashboard: `/admin/seo-agent`
- Session API: `/api/seo-agent/session`
- Crawler API: `/api/seo-agent/crawl`

## Discovery and crawl flow

1. Start with the canonical homepage.
2. Read `robots.txt` and collect its sitemap declarations plus `/sitemap.xml`.
3. Process sitemap locations through a bounded queue, including nested sitemap indexes (up to 50 sitemap documents).
4. Collect same-host HTTPS page URLs (up to 5,000 discovery URLs).
5. Inspect URLs in batches of 10. Extract same-host links from every inspected HTML page and add unseen links to the crawl queue.
6. Prioritise homepage and homepage-linked URLs before sitemap-only URLs.

The dashboard performs a bounded crawl of up to 500 pages per run. It reports discovered URLs, inspected pages, sitemap errors, whether the discovery/crawl limits were reached, and exports the crawl data as JSON. This is a bounded link-graph crawl, not a guarantee that every URL on the public internet or every orphan URL has been found. Pages absent from sitemaps and unreachable through crawled internal links require another source (for example a verified URL inventory or Search Console export).

## URL and crawl safety

- Only HTTPS URLs on `collegedecoded.in` and `www.collegedecoded.in` are eligible.
- URL fragments are removed. Common tracking parameters (`utm_*`, `gclid`, `fbclid`, `msclkid`, `_ga`) are removed; other query parameters are retained and sorted.
- Off-site links are ignored. Off-site redirect destinations are reported but never fetched.
- Robots rules are checked for sitemap-discovered and recursively discovered URLs.
- Per-request batches are limited to 10 URLs; each fetch has a timeout and response-body cap.
- The crawler makes read-only public-page requests and does not edit site files, GitHub, or production data.

## Checks performed

For inspected pages:

- HTTP status, final URL, redirect information and redirect chain.
- Response content type.
- Title and meta description.
- Canonical URL.
- Robots/googlebot meta directives.
- H1 count and internal-link count.
- Basic findings for HTTP errors, missing/long title, missing/long description, missing/mismatched canonical, noindex and missing/multiple H1.
- Fetch failures and external redirects.

## Known limitations

- Discovery is bounded to 50 sitemap documents, 5,000 discovered URLs and 500 inspected pages per dashboard run.
- Sitemap gzip files are not decompressed by this implementation.
- Robots parsing supports basic user-agent, allow and disallow directives; it is not a complete implementation of every robots.txt extension or edge case.
- HTML parsing uses lightweight regular expressions, not a full browser DOM. JavaScript-rendered links are not discovered.
- Crawl reports are held in the browser session and can be downloaded as JSON. Persistent database storage, Search Console, Core Web Vitals field data, AI diagnosis and remediation are not connected.
- A completed run means the configured crawl queue was processed, not that all possible live or orphan URLs have been proven discoverable.

## Preview verification checklist

1. Sign in to the admin workspace.
2. Run discovery and check sitemap count, discovered URL count and sitemap errors.
3. Confirm homepage-linked and deeper internal URLs are included.
4. Confirm robots-disallowed URLs are skipped, including links discovered recursively.
5. Compare representative page status, title and canonical with the live page.
6. Check redirect chains and ensure off-site redirect destinations are not crawled.
7. Download the JSON report and inspect timestamps, discovery limits and inspection results.
8. Confirm the live website and repository production branch remain unchanged.
9. Keep work on `feature/seo-agent-stage2-recursive-crawler`; do not merge or deploy production without explicit approval.
