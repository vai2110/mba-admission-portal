# CollegeDecoded URL architecture migration

## Scope and guardrails

This migration covers every public section of CollegeDecoded, not only MBA pages. The source URL tree supplied for this task defines the MBA hierarchy; the additional `/colleges/`, `/news/`, and utility routes below preserve the wider live site's non-MBA and editorial content without forcing unrelated pages into MBA paths.

- Work only on `architecture/url-structure-staging`.
- Use Vercel Preview only. Never assign `collegedecoded.in` or `www.collegedecoded.in` to a preview.
- Do not change `main`, production aliases, DNS, Search Console settings, or production redirects.
- Do not apply redirects until every indexable current URL has a reviewed one-to-one destination.
- Preserve distinct college, programme, placement, and admission search intents. Do not collapse programme pages into a college overview.
- Keep search results/query URLs noindex and out of XML sitemaps.

## Target hierarchy

```text
/
├── /mba-colleges/
│   ├── /mba-colleges/{college-slug}/
│   │   ├── /cutoff/
│   │   ├── /fees/
│   │   ├── /placements/
│   │   ├── /programmes/{programme-slug}/
│   │   ├── /roi/
│   │   └── /reviews/
│   ├── /city/{city-slug}/
│   ├── /budget/{amount-slug}/
│   ├── /exam/{exam-slug}/
│   └── /specialization/{spec-slug}/
├── /colleges/
│   └── /colleges/{college-slug}/
│       ├── /admission/
│       ├── /fees/
│       ├── /placements/
│       ├── /courses/{course-slug}/
│       └── /campus/
├── /exams/
│   └── /exams/{exam-slug}/
│       ├── /cutoff/
│       └── /colleges-accepting/
├── /rankings/
│   ├── /nirf/
│   ├── /roi/
│   ├── /placements/
│   ├── /government/
│   └── /cutoff/
├── /tools/
│   ├── /predictor/
│   ├── /roi-calculator/
│   ├── /compare/
│   └── /shortlist/
├── /compare/{college-a}-vs-{college-b}/
├── /guides/
│   ├── /admission-timeline/
│   └── /{guide-slug}/
├── /news/{article-slug}/
├── /about/team/
├── /contact/
├── /privacy/
├── /terms/
└── /search?q= (noindex; excluded from sitemap)
```

## Route policy

1. College overview pages are parent entities. Course/programme pages and placements remain child URLs.
2. MBA institution pages belong under `/mba-colleges/`; other universities/institutions belong under `/colleges/`.
3. MBA programme variants use `/mba-colleges/{college}/programmes/{programme}/`. Non-MBA courses use `/colleges/{college}/courses/{course}/`.
4. Exam detail pages use `/exams/{exam}/`; exam-specific cutoff and accepting-college content stays below that exam.
5. Ranking/listing pages use a stable taxonomy, not ad hoc flat slugs.
6. Every old indexable URL must map to one relevant final URL with a single permanent redirect. No chains, loops, or unrelated homepage redirects.
7. Canonical tags, internal links, breadcrumbs, Open Graph URLs, JSON-LD URLs, sitemap entries, and navigation must all use the final URL.
8. Sitemap must include only canonical, indexable, successful pages. Query-based search and utility states are excluded.
9. Trailing slash is the target convention for hierarchical content URLs. Root remains `/`.
10. Pages without a defensible destination are marked for manual review; do not guess or silently discard them.

## Audit outputs

The staging build generates:

- `url-migration/audit.html` — human-readable summary.
- `url-migration/route-audit.csv` — row-level old-to-proposed URL inventory.
- `url-migration/route-audit.json` — machine-readable audit inventory.

These outputs are noindex and are not production migration instructions. The audit script is read-only.
