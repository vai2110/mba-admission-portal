const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..");
const EXCLUDED = new Set(["404.html", "jmi-placements.html"]);

// Legacy/alternate slugs that are used by older hub pages but have a
// canonical CollegeDecoded destination.
const ROUTE_ALIASES = {
  "/bml-munjal-university-mba": "/bml-munjal-university",
  "/imt-ghaziabad": null,
  "/xim-university": "/xim-university-bhubaneswar",
  "/great-lakes-institute-of-management": "/glim-chennai",
  "/indian-institute-of-management-amritsar": "/iim-amritsar",
  "/indian-institute-of-management-bodh-gaya": "/iim-bodhgaya",
  "/indian-institute-of-management-jammu": "/iim-jammu",
  "/indian-institute-of-management-sambalpur": "/iim-sambalpur",
  "/institute-of-management-technology-nagpur": "/imt-nagpur",
  "/kalinga-institute-of-industrial-technology": "/kiit-bhubaneswar",
  "/loyola-institute-of-business-administration": "/loyola-institute-business-administration",
  "/lpu": "/lovely-professional-university",
  "/new-delhi-institute-of-management": "/ndim-delhi",
  "/fore-school-of-management": "/fore-school-management",
  "/goa-institute-of-management": "/goa-institute-management",
  "/t-a-pai-management-institute-manipal": "/tapmi-manipal",
  "/iit-kanpur": null,
  "/department-management-studies-nit-trichy": "/dms-nit-trichy",
  "/department-management-studies-nit-trichy-mba": "/dms-nit-trichy-mba",
  "/indian-institute-of-technology-roorkee-executive-mba": "/iit-roorkee-executive-mba",
  "/indian-institute-of-technology-roorkee-placements": "/iit-roorkee-placements",
  "/jaipuria-institute-management-noida": "/jaipuria-noida",
  "/iim-ahmedabad-mba-pgpx": "/iim-ahmedabad-pgpx",
  "/icfai-university-hyderabad-mba": "/ibs-hyderabad",
  "/tsm-campus-hostel-life": "/tsm-campus-hostel"
};

function applyRouteAlias(target) {
  if (Object.prototype.hasOwnProperty.call(ROUTE_ALIASES, target)) {
    return ROUTE_ALIASES[target];
  }
  return target;
}

function cleanUrlForFile(name) {
  return name === "index.html" ? "/" : "/" + name.replace(/\.html$/i, "");
}

function isExternalUrl(href) {
  return /^(?:https?:)?\/\//i.test(href);
}

function normalizeHref(href, sourceName) {
  if (!href || href.startsWith("#") || /^(?:mailto|tel|javascript|data):/i.test(href)) return href;

  if (isExternalUrl(href)) {
    try {
      const absolute = new URL(href, "https://collegedecoded.in");
      if (!/(^|\.)collegedecoded\.in$/i.test(absolute.hostname)) return href;
      let pathname = absolute.pathname.replace(/\.html$/i, "");
      pathname = applyRouteAlias(pathname);
      if (pathname === null) return "";
      absolute.hostname = "collegedecoded.in";
      absolute.protocol = "https:";
      absolute.pathname = pathname;
      return absolute.toString();
    } catch (_) {
      return href;
    }
  }

  const raw = href.trim();
  const hashIndex = raw.indexOf("#");
  const queryIndex = raw.indexOf("?");
  const cut = Math.min(...[hashIndex, queryIndex].filter(x => x >= 0), raw.length);
  const pathPart = raw.slice(0, cut);
  const suffix = raw.slice(cut);
  let target;

  if (!pathPart) return href;

  if (pathPart.startsWith("/")) {
    target = pathPart.replace(/^\/+/, "");
  } else {
    const resolved = path.posix.normalize(
      path.posix.join(path.posix.dirname(sourceName), pathPart)
    );
    target = resolved.replace(/^\.\//, "");
  }

  if (target.endsWith(".html")) target = target.slice(0, -5);
  if (target === "index") target = "";
  target = applyRouteAlias("/" + target);
  if (target === null) return "";
  // CMS overview files live under college-cms/content/<slug>/overview.html,
  // but their public canonical URL is /<slug>.
  const overviewMatch = target.match(/^\/([^/]+)\/overview$/);
  if (overviewMatch && fs.existsSync(path.join(ROOT, "college-cms", "content", overviewMatch[1], "overview.html"))) {
    target = "/" + overviewMatch[1];
  }
  return target + suffix;
}

function addOrReplaceCanonical(html, sourceName) {
  const canonical = "https://collegedecoded.in" + cleanUrlForFile(sourceName);
  const tag = '<link rel="canonical" href="' + canonical + '">';
  // Remove every existing canonical declaration, regardless of attribute order,
  // then write exactly one canonical for the preferred clean public URL.
  const canonicalTagRe = /<link\b(?=[^>]*\brel=["'][^"']*canonical[^"']*["'])(?=[^>]*\bhref=["'][^"']+["'])[^>]*>/gi;
  if (canonicalTagRe.test(html)) {
    canonicalTagRe.lastIndex = 0;
    return html.replace(canonicalTagRe, tag);
  }
  return html.replace(/<head\b[^>]*>/i, m => m + "\n" + tag);
}
function internalTargetExists(href, sourceName) {
  if (!href || href.startsWith("#") || /^(?:mailto|tel|javascript|data):/i.test(href)) return true;

  if (isExternalUrl(href)) {
    const isOwnDomain = /^(?:https?:)?\/\/(?:www\.)?collegedecoded\.in\b/i.test(href);
    if (!isOwnDomain) return true;
    return internalTargetExists(
      href.replace(/^https?:\/\/(?:www\.)?collegedecoded\.in/i, ""),
      sourceName
    );
  }

  const raw = href.split(/[?#]/, 1)[0];
  if (!raw || raw === "/") return true;

  let target = raw.startsWith("/")
    ? raw.slice(1)
    : path.posix.normalize(path.posix.join(path.posix.dirname(sourceName), raw));

  target = target.replace(/^\.\//, "").replace(/\/$/, "");

  if (target.endsWith(".html")) return fs.existsSync(path.join(ROOT, target));

  if (fs.existsSync(path.join(ROOT, target + ".html")) ||
      fs.existsSync(path.join(ROOT, target, "index.html"))) {
    return true;
  }

  // CMS college profiles expose their clean canonical URL at /<slug>.
  const cleanSlug = target.replace(/^\/+/, "");
  return fs.existsSync(path.join(ROOT, "college-cms", "content", cleanSlug, "overview.html"));
}

function normalizeFile(html, sourceName) {
  let value = html;

  // Remove links that point to pages intentionally retired with HTTP 410.
  // Keep visible label/content, but do not leave dead internal anchors.
  const goneSlugs = [
    "welingkar-mumbai-links", "mba-colleges-in-kolkata",
    "mba-colleges-in-ahmedabad", "mba-colleges-in-hyderabad",
    "mba-colleges-in-pune", "mba-colleges-in-bengaluru",
    "indian-institute-of-technology-roorkee-mba", "mba-colleges-in-chennai"
  ];
  const gonePath = goneSlugs.join("|");
  const goneAnchor = new RegExp(
    "<a\\b(?=[^>]*\\bhref=[\\\"'](?:https?:\\/\\/(?:www\\.)?collegedecoded\\.in)?\\/?(?:" + gonePath + ")(?:\\.html)?(?:[?#][^\\\"']*)?[\\\"'])[^>]*>([\\s\\S]*?)<\\/a\\s*>",
    "gi"
  );
  value = value.replace(goneAnchor, "$1");

  // Site-wide design rule: never show an eyebrow/breadcrumb label immediately
  // above the primary H1. Inject into every root-level HTML page at build time,
  // including pages with their own inline hero styles.
  const preH1LabelStyle = '<style id="hide-pre-h1-eyebrows">.eyebrow:has(+ h1),.crumb:has(+ h1),.breadcrumb:has(+ h1),.hero-eyebrow:has(+ h1),.hero-kicker:has(+ h1),.hero-label:has(+ h1){display:none!important}</style>';
  if (!/id=["']hide-pre-h1-eyebrows["']/i.test(value)) {
    value = value.replace(/<head\b[^>]*>/i, match => match + '\n' + preH1LabelStyle);
  }

  // Repair malformed legacy redirect wrappers before HTML/SEO parsing.
  value = value.replace(
    new RegExp("<script data-collegedecoded-legacy-redirect>\\s*<script>\\s*", "gi"),
    "<script data-collegedecoded-legacy-redirect>\n"
  );
  value = value.replace(
    new RegExp("</script>\\s*</script>", "gi"),
    "</script>"
  );

  value = value.replace(/(<a\b[^>]*\bhref=["'])([^"']+)(["'])/gi, (m, pre, href, post) => {
    const normalized = normalizeHref(href, sourceName);

    if (!normalized) {
      return m.replace(/\s*href=["'][^"']+["']/i, "");
    }

    if (!internalTargetExists(normalized, sourceName)) {
      return m.replace(/\s*href=["'][^"']+["']/i, "");
    }

    return pre + normalized + post;
  });

  // Apply a shared mobile-only safety layer after page-specific styles.
  // The stylesheet contains only small-screen media queries and does not
  // replace or redesign any page template.
  if (!/href=[\"'][^\\"']*mobile-responsive\.css/i.test(value)) {
    value = value.replace(
      /<\/head>/i,
      '<link rel="stylesheet" href="/assets/mobile-responsive.css" media="(max-width: 767px)">\n</head>'
    );
  }

  value = addOrReplaceCanonical(value, sourceName);
  return value;
}


function parseCsvLine(line) {
  const values = [];
  let value = "";
  let quoted = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      if (quoted && line[i + 1] === '"') { value += '"'; i++; }
      else quoted = !quoted;
    } else if (ch === "," && !quoted) {
      values.push(value);
      value = "";
    } else {
      value += ch;
    }
  }
  values.push(value);
  return values;
}

function buildCrawlableCollegeDirectory() {
  const pagePath = path.join(ROOT, "colleges.html");
  const registryPath = path.join(ROOT, "data", "management-live-colleges.json");
  if (!fs.existsSync(pagePath) || !fs.existsSync(registryPath)) return false;

  let registry;
  try {
    registry = JSON.parse(fs.readFileSync(registryPath, "utf8"));
  } catch (err) {
    console.error("Could not read management-live-colleges.json:", err.message);
    return false;
  }

  const colleges = Array.isArray(registry.colleges) ? registry.colleges : [];
  const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({
    "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#039;"
  }[ch]));

  const cards = colleges
    .filter(row => Array.isArray(row) && row[0] && row[1])
    .map(row => {
      const name = row[0];
      let href = String(row[1])
        .replace(/^https?:\/\/collegedecoded\.in/i, "https://collegedecoded.in")
        .replace(/\.html(?=([?#]|$))/i, "");

      // Registry may contain CMS overview routes such as /<slug>/overview.
      // Public CollegeDecoded profile URL is /<slug>.
      href = href.replace(
        /^(https:\/\/collegedecoded\.in\/[^/]+)\/overview(?=([?#]|$))/i,
        "$1"
      );
      // Normalize legacy registry aliases to their real public routes.
      const parsedHref = new URL(href);
      const hrefPath = parsedHref.pathname;
      const hrefSuffix = parsedHref.search + parsedHref.hash;
      const aliasedPath = applyRouteAlias(hrefPath);
      if (aliasedPath === null) return "";
      href = "https://collegedecoded.in" + aliasedPath + hrefSuffix;
      return '<article class="college-card">' +
        '<div class="college-name"><a href="' + esc(href) + '">' + esc(name) + '</a></div>' +
        '<a href="' + esc(href) + '" class="college-profile-button">View College →</a>' +
        '</article>';
    }).filter(Boolean).join("\n");

  const html = fs.readFileSync(pagePath, "utf8");
  const startMarker = "<!-- CRAWLABLE_COLLEGE_DIRECTORY -->";
  const endMarker = "<!-- /CRAWLABLE_COLLEGE_DIRECTORY -->";
  const start = html.indexOf(startMarker);
  const end = html.indexOf(endMarker);
  if (start === -1 || end === -1 || end < start) return false;

  const replacement = startMarker + "\n" + cards + "\n" + endMarker;
  let updated = html.slice(0, start) + replacement + html.slice(end + endMarker.length);

  // colleges.html is regenerated after the main normalization loop, so ensure
  // its canonical survives the directory rebuild as well.
  updated = addOrReplaceCanonical(updated, "colleges.html");

  // Keep the server-rendered directory count accurate and avoid a misleading
  // "Loading colleges..." state before client-side CSV code runs.
  updated = updated.replace(
    /(id="collegeCount"[^>]*>)\s*Loading colleges\.\.\.\s*(<\/div>)/i,
    "$1" + colleges.length + " colleges$2"
  );
  if (updated === html) return false;
  fs.writeFileSync(pagePath, updated, "utf8");
  return true;
}


function buildRelatedCollegeLinks() {
  // Disable the related-college footer site-wide. Remove existing blocks from
  // all root-level HTML pages during the build and do not generate new ones.
  let removed = 0;
  for (const name of fs.readdirSync(ROOT)) {
    if (!name.endsWith(".html") || EXCLUDED.has(name)) continue;
    const pagePath = path.join(ROOT, name);
    const html = fs.readFileSync(pagePath, "utf8");
    const cleaned = html.replace(/<!-- RELATED_COLLEGES_INTERNAL_LINKS -->[\s\S]*?<!-- \/RELATED_COLLEGES_INTERNAL_LINKS -->/gi, "");
    if (cleaned !== html) {
      fs.writeFileSync(pagePath, cleaned, "utf8");
      removed++;
    }
  }
  return removed;
  
  const csvPath = path.join(ROOT, "colleges.csv");
  if (!fs.existsSync(csvPath)) return 0;
  const lines = fs.readFileSync(csvPath, "utf8").replace(/^\uFEFF/, "").trim().split(/\r?\n/);
  if (lines.length < 2) return 0;
  const headers = parseCsvLine(lines[0]).map(x => x.trim());
  const rows = lines.slice(1).map(parseCsvLine).filter(row => row.some(Boolean));
  const idx = Object.fromEntries(headers.map((h, i) => [h, i]));
  const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({
    "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#039;"
  }[ch]));

  let changed = 0;
  for (const row of rows) {
    const slug = row[idx.profile_slug] || "";
    const state = row[idx.state] || "";
    const name = row[idx.college_name] || "College";
    if (!slug || !state) continue;
    const pagePath = path.join(ROOT, slug + ".html");
    if (!fs.existsSync(pagePath)) continue;

    let html = fs.readFileSync(pagePath, "utf8");
    const startMarker = "<!-- RELATED_COLLEGES_INTERNAL_LINKS -->";
    const endMarker = "<!-- /RELATED_COLLEGES_INTERNAL_LINKS -->";
    if (html.includes(startMarker)) continue;

    const related = rows
      .filter(other => (other[idx.state] || "") === state && (other[idx.profile_slug] || "") && (other[idx.profile_slug] || "") !== slug)
      .sort((a,b) => Number(a[idx.nirf_management_rank_2025] || 9999) - Number(b[idx.nirf_management_rank_2025] || 9999))
      .filter(other => fs.existsSync(path.join(ROOT, (other[idx.profile_slug] || "") + ".html")))
      .slice(0, 4);

    if (!related.length) continue;

    const links = related.map(other => {
      const otherSlug = other[idx.profile_slug];
      return '<li><a href="/' + esc(otherSlug) + '">' + esc(other[idx.college_name] || "College") + '</a></li>';
    }).join("");

    const block = startMarker +
      '<section class="related-colleges-internal-links" aria-labelledby="related-colleges-title" style="margin:32px auto;padding:22px;max-width:1100px;border:1px solid #dbe7f5;border-radius:14px;background:#f8fbff">' +
      '<h2 id="related-colleges-title" style="margin:0 0 8px;color:#123d85;font-size:22px">Related MBA Colleges in ' + esc(state) + '</h2>' +
      '<p style="margin:0 0 12px;color:#5d718d;font-size:13px">Explore other MBA colleges from the same state.</p>' +
      '<ul style="display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:8px 20px;margin:0;padding-left:20px">' + links + '</ul>' +
      '<p style="margin:14px 0 0"><a href="/colleges" style="font-weight:800;color:#0868f5">View all MBA colleges →</a></p>' +
      '</section>' +
      endMarker;

    const bodyIndex = html.toLowerCase().lastIndexOf("</body>");
    if (bodyIndex === -1) continue;
    html = html.slice(0, bodyIndex) + block + "\n" + html.slice(bodyIndex);
    fs.writeFileSync(pagePath, html, "utf8");
    changed++;
  }
  return changed;
}

let changed = 0;

for (const name of fs.readdirSync(ROOT)) {
  if (!name.endsWith(".html") || EXCLUDED.has(name)) continue;
  const file = path.join(ROOT, name);
  const html = fs.readFileSync(file, "utf8");
  const normalized = normalizeFile(html, name);
  if (normalized !== html) {
    fs.writeFileSync(file, normalized, "utf8");
    changed++;
  }
}
const directoryChanged = buildCrawlableCollegeDirectory();
const relatedLinksChanged = buildRelatedCollegeLinks();
console.log("Clean URL normalization complete. Pages updated:", changed, "Crawlable college directory:", directoryChanged, "Related college link blocks:", relatedLinksChanged);
