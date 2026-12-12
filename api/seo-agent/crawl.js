"use strict";

const crypto = require("crypto");
const SITE = "https://collegedecoded.in";
const HOST = "collegedecoded.in";
const COOKIE = "__Host-cdseo_session";
const MAX_DISCOVERED = 5000;
const MAX_BATCH = 10;

function send(res, status, body) {
  res.status(status);
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.setHeader("Cache-Control", "no-store, private");
  res.setHeader("X-Content-Type-Options", "nosniff");
  return res.end(JSON.stringify(body));
}
function getCookie(req) {
  const raw = String(req.headers.cookie || "");
  for (const part of raw.split(";")) {
    const i = part.indexOf("=");
    if (i >= 0 && part.slice(0, i).trim() === COOKIE) return part.slice(i + 1).trim();
  }
  return "";
}
function authenticated(req) {
  const secret = process.env.SEO_AGENT_SESSION_SECRET;
  if (typeof secret !== "string" || secret.length < 32) return false;
  const token = getCookie(req);
  const i = token.indexOf(".");
  if (i < 1) return false;
  const expiry = token.slice(0, i), supplied = token.slice(i + 1);
  if (!/^\d{10,13}$/.test(expiry) || Number(expiry) <= Date.now()) return false;
  const expected = crypto.createHmac("sha256", secret).update(expiry).digest("base64url");
  const a = Buffer.from(supplied), b = Buffer.from(expected);
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}
function sameOrigin(req) {
  try {
    const origin = new URL(req.headers.origin || "");
    return origin.protocol === "https:" && origin.host.toLowerCase() === String(req.headers.host || "").toLowerCase();
  } catch (_) { return false; }
}
function normalise(value, base = SITE) {
  try {
    const u = new URL(value, base);
    if (u.protocol !== "https:" || ![HOST, "www." + HOST].includes(u.hostname.toLowerCase())) return null;
    u.hostname = HOST;
    u.hash = "";
    u.search = "";
    if (u.pathname.length > 1) u.pathname = u.pathname.replace(/\/+$/, "");
    return u.href;
  } catch (_) { return null; }
}
async function fetchText(url, timeout = 4500) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(url, {
      redirect: "follow",
      signal: controller.signal,
      headers: { "User-Agent": "CollegeDecodedTechnicalSEOAgent/1.0 (+https://collegedecoded.in)" }
    });
    const finalUrl = normalise(response.url || url);
    const text = await response.text();
    return { response, finalUrl, text: text.slice(0, 1500000) };
  } finally { clearTimeout(timer); }
}
function extractLocs(xml) {
  return [...xml.matchAll(/<loc[^>]*>\s*([^<]+?)\s*<\/loc>/gi)].map(m => m[1].trim().replace(/&amp;/g, "&"));
}
function robotsAllowed(path, rules) {
  let allowed = true, best = -1;
  for (const rule of rules) {
    if (!rule.path) continue;
    const pattern = rule.path.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\\\*/g, ".*").replace(/\\\$/g, "$");
    try {
      const re = new RegExp("^" + pattern);
      if (re.test(path) && rule.path.length >= best) {
        best = rule.path.length;
        allowed = rule.allow;
      }
    } catch (_) {}
  }
  return allowed;
}
function parseRobots(text) {
  const rules = [];
  let applies = false;
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.split("#")[0].trim();
    const m = line.match(/^([^:]+):\s*(.*)$/);
    if (!m) continue;
    const key = m[1].toLowerCase(), value = m[2].trim();
    if (key === "user-agent") applies = value === "*" || /collegedecodedtechnicalseoagent/i.test(value);
    if (applies && (key === "allow" || key === "disallow") && value) rules.push({ allow: key === "allow", path: value });
  }
  return rules;
}
async function discover() {
  const discovered = new Map();
  const add = (url, source, base = SITE) => {
    const clean = normalise(url, base);
    if (!clean) return;
    if (!discovered.has(clean)) discovered.set(clean, new Set());
    discovered.get(clean).add(source);
  };
  add(SITE, "homepage");
  let robotsText = "";
  try { const r = await fetchText(SITE + "/robots.txt", 5000); if (r.response.ok) robotsText = r.text; } catch (_) {}
  const sitemapQueue = [], queued = new Set();
  const queueSitemap = value => {
    try {
      const u = new URL(value, SITE);
      if (u.protocol !== "https:" || ![HOST, "www." + HOST].includes(u.hostname.toLowerCase())) return;
      if (!queued.has(u.href) && queued.size < 50) { queued.add(u.href); sitemapQueue.push(u.href); }
    } catch (_) {}
  };
  queueSitemap(SITE + "/sitemap.xml");
  for (const line of robotsText.split(/\r?\n/)) {
    const m = line.match(/^\s*sitemap:\s*(\S+)/i);
    if (m) queueSitemap(m[1]);
  }
  let sitemapErrors = 0, cursor = 0;
  while (cursor < sitemapQueue.length && cursor < 50 && discovered.size < MAX_DISCOVERED) {
    const sitemapUrl = sitemapQueue[cursor++];
    try {
      const r = await fetchText(sitemapUrl, 5000);
      if (!r.response.ok) { sitemapErrors++; continue; }
      const locs = [...r.text.matchAll(/<loc\b[^>]*>\s*([\s\S]*?)\s*<\/loc>/gi)].map(m => m[1].trim().replace(/&amp;/g, "&"));
      for (const loc of locs) {
        if (/\.xml(?:\.gz)?(?:$|\?)/i.test(loc)) queueSitemap(loc);
        else add(loc, "sitemap");
        if (discovered.size >= MAX_DISCOVERED) break;
      }
    } catch (_) { sitemapErrors++; }
  }
  const sourceCounts = {
    homepage: 1,
    sitemap: [...discovered.values()].filter(s => s.has("sitemap")).length,
    internalLinks: 0,
    robotsSitemaps: queued.size
  };
  try {
    const home = await fetchText(SITE, 5000);
    if (home.response.ok) {
      const hrefs = [...home.text.matchAll(/<a\b[^>]*href\s*=\s*["']([^"']+)["']/gi)].map(m => m[1]);
      for (const href of hrefs) {
        const before = discovered.size;
        add(href, "internalLink", home.finalUrl || SITE);
        if (discovered.size > before) sourceCounts.internalLinks++;
      }
    }
  } catch (_) {}
  const robotsRules = parseRobots(robotsText);
  const urls = [...discovered.entries()].slice(0, MAX_DISCOVERED).map(([url, sources]) => ({
    url, sources: [...sources], robotsAllowed: robotsAllowed(new URL(url).pathname, robotsRules)
  }));
  return {
    urls, totalDiscovered: discovered.size, truncated: discovered.size > MAX_DISCOVERED,
    sourceCounts, sitemapErrors, sitemapCount: queued.size,
    discoveryComplete: cursor >= sitemapQueue.length && discovered.size < MAX_DISCOVERED
  };
}
function getMeta(html, name) {
  const tags = html.match(/<meta\b[^>]*>/gi) || [];
  for (const tag of tags) {
    const attrs = {};
    for (const match of tag.matchAll(/([a-zA-Z:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/g)) {
      attrs[match[1].toLowerCase()] = match[2] ?? match[3] ?? match[4] ?? "";
    }
    if (String(attrs.name || attrs.property || "").toLowerCase() === name.toLowerCase()) {
      return String(attrs.content || "").replace(/&amp;/g, "&").trim();
    }
  }
  return "";
}
function inspectHtml(html, requestedUrl, finalUrl, status) {
  const title = ((html.match(/<title[^>]*>([\s\S]*?)<\/title>/i) || [])[1] || "").replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim();
  const description = getMeta(html, "description");
  const canonicalRaw = ((html.match(/<link\b[^>]*rel=["'][^"']*canonical[^"']*["'][^>]*href=["']([^"']+)["']/i) || [])[1] ||
    (html.match(/<link\b[^>]*href=["']([^"']+)["'][^>]*rel=["'][^"']*canonical/i) || [])[1] || "");
  const canonical = canonicalRaw ? normalise(canonicalRaw, finalUrl) || canonicalRaw : "";
  const robots = getMeta(html, "robots") || getMeta(html, "googlebot");
  const h1Count = (html.match(/<h1\b/gi) || []).length;
  const links = [...html.matchAll(/<a\b[^>]*href=["']([^"'#]+)["']/gi)].map(m => normalise(m[1], finalUrl)).filter(Boolean);
  const issues = [];
  if (status >= 400) issues.push({ code: "http_error", severity: status >= 500 ? "high" : "medium", detail: "Page returned HTTP " + status });
  if (!title) issues.push({ code: "missing_title", severity: "medium", detail: "Title tag is missing" });
  else if (title.length > 60) issues.push({ code: "long_title", severity: "low", detail: "Title is " + title.length + " characters" });
  if (!description) issues.push({ code: "missing_meta_description", severity: "medium", detail: "Meta description is missing" });
  else if (description.length > 160) issues.push({ code: "long_meta_description", severity: "low", detail: "Meta description is " + description.length + " characters" });
  if (!canonical) issues.push({ code: "missing_canonical", severity: "high", detail: "Canonical link is missing" });
  else if (canonical !== requestedUrl) issues.push({ code: "canonical_mismatch", severity: "medium", detail: "Canonical points to a different URL" });
  if (/noindex/i.test(robots)) issues.push({ code: "noindex", severity: "high", detail: "Robots meta contains noindex" });
  if (h1Count === 0) issues.push({ code: "missing_h1", severity: "low", detail: "No H1 heading found" });
  if (h1Count > 1) issues.push({ code: "multiple_h1", severity: "low", detail: h1Count + " H1 headings found" });
  return { title, description, canonical, robots, h1Count, internalLinks: links.length, discoveredLinks: [...new Set(links)], issues };
}
let robotsRulesPromise;
async function getRobotsRules() {
  if (!robotsRulesPromise) {
    robotsRulesPromise = (async () => {
      try { const r = await fetchText(SITE + "/robots.txt", 4000); return r.response.ok ? parseRobots(r.text) : []; }
      catch (_) { return []; }
    })();
  }
  return robotsRulesPromise;
}
async function inspectOne(item) {
  const url = normalise(item.url);
  if (!url) return { url: String(item.url || ""), status: 0, error: "URL is outside the allowed site host." };
  try {
    const rules = await getRobotsRules();
    if (item.robotsAllowed === false || !robotsAllowed(new URL(url).pathname, rules)) return { url, status: 0, skipped: true, error: "Disallowed by robots.txt" };
    const r = await fetchText(url);
    const finalUrl = r.finalUrl || url;
    const contentType = r.response.headers.get("content-type") || "";
    const result = {
      url, finalUrl, status: r.response.status,
      contentType, redirected: r.response.redirected,
      redirectTarget: r.response.redirected ? finalUrl : "",
      checkedAt: new Date().toISOString()
    };
    if (!r.response.ok) {
      result.issues = [{ code: "http_error", severity: r.response.status >= 500 ? "high" : "medium", detail: "Page returned HTTP " + r.response.status }];
      return result;
    }
    if (!/text\/html/i.test(contentType)) {
      result.issues = [];
      result.note = "Non-HTML response; metadata checks skipped.";
      return result;
    }
    return Object.assign(result, inspectHtml(r.text, url, finalUrl, r.response.status));
  } catch (e) {
    return { url, status: 0, error: e && e.name === "AbortError" ? "Request timed out" : "Fetch failed", issues: [{ code: "fetch_failed", severity: "medium", detail: "Page could not be fetched from the crawler runtime" }] };
  }
}
module.exports = async function handler(req, res) {
  if (req.method !== "POST") { res.setHeader("Allow", "POST"); return send(res, 405, { error: "Method not allowed" }); }
  if (!sameOrigin(req)) return send(res, 403, { error: "Request origin not allowed" });
  if (!authenticated(req)) return send(res, 401, { error: "Admin session required" });
  const body = typeof req.body === "string" ? (() => { try { return JSON.parse(req.body); } catch (_) { return null; } })() : req.body;
  if (!body || !["discover", "inspect"].includes(body.action)) return send(res, 400, { error: "Invalid crawler action" });
  if (body.action === "discover") {
    try { return send(res, 200, Object.assign({ ok: true, action: "discover" }, await discover())); }
    catch (_) { return send(res, 502, { error: "URL discovery failed. Check site availability and try again." }); }
  }
  if (!Array.isArray(body.urls) || body.urls.length > MAX_BATCH) return send(res, 400, { error: "A maximum of " + MAX_BATCH + " URLs can be inspected per batch." });
  const results = await Promise.all(body.urls.map(inspectOne));
  return send(res, 200, { ok: true, action: "inspect", results });
};
