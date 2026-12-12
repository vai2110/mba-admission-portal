(() => {
  const loginPanel = document.getElementById("login-panel");
  const workspace = document.getElementById("workspace");
  const form = document.getElementById("login-form");
  const password = document.getElementById("admin-password");
  const error = document.getElementById("login-error");
  const loginButton = document.getElementById("login-button");
  const logoutButton = document.getElementById("logout-button");
  const endpoint = "/api/seo-agent/session";
  const crawlEndpoint = "/api/seo-agent/crawl";
  const runButton = document.getElementById("run-crawl");
  const downloadButton = document.getElementById("download-report");
  const crawlStatus = document.getElementById("crawl-status");
  const progressWrap = document.getElementById("crawl-progress-wrap");
  const progress = document.getElementById("crawl-progress");
  const progressLabel = document.getElementById("crawl-progress-label");
  const resultsPanel = document.getElementById("crawl-results");
  const rows = document.getElementById("crawl-rows");
  let latestReport = null;

  async function request(action, value) {
    const response = await fetch(endpoint, {
      method: action === "status" ? "GET" : "POST",
      credentials: "same-origin",
      headers: action === "status" ? {} : { "Content-Type": "application/json" },
      body: action === "status" ? undefined : JSON.stringify(action === "login" ? { action, password: value } : { action })
    });
    let data = {};
    try { data = await response.json(); } catch (_) {}
    if (!response.ok) throw new Error(data.error || "Request failed. Please try again.");
    return data;
  }
  async function crawlRequest(payload) {
    const response = await fetch(crawlEndpoint, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    let data = {};
    try { data = await response.json(); } catch (_) {}
    if (!response.ok) throw new Error(data.error || "Crawler request failed (" + response.status + ").");
    return data;
  }
  function show(authenticated) {
    loginPanel.hidden = authenticated;
    workspace.hidden = !authenticated;
    if (!authenticated) password.focus();
  }
  function escapeHtml(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c]));
  }
  function renderReport(report) {
    const allIssues = report.results.flatMap(page => (page.issues || []).map(issue => Object.assign({ url: page.url }, issue)));
    document.getElementById("latest-crawl").textContent = "Complete";
    document.getElementById("crawl-time").textContent = new Date(report.completedAt).toLocaleString();
    document.getElementById("open-issues").textContent = String(allIssues.length);
    document.getElementById("issue-summary").textContent = "Across " + report.results.length + " inspected pages";
    document.getElementById("discovered-pages").textContent = String(report.totalDiscovered);
    document.getElementById("crawl-summary").innerHTML =
      "<span><strong>" + report.totalDiscovered + "</strong> discovered</span>" +
      "<span><strong>" + report.results.length + "</strong> inspected</span>" +
      "<span><strong>" + allIssues.length + "</strong> findings</span>" +
      "<span><strong>" + report.results.filter(x => x.status >= 400 || x.status === 0).length + "</strong> fetch/HTTP errors</span>";
    rows.innerHTML = report.results.map(page => {
      const issueCount = (page.issues || []).length;
      return "<tr><td><a href='" + escapeHtml(page.url) + "' target='_blank' rel='noopener noreferrer'>" + escapeHtml(new URL(page.url).pathname || "/") + "</a></td>" +
        "<td>" + escapeHtml(page.status || "—") + "</td><td>" + escapeHtml(page.title || page.error || "—") + "</td>" +
        "<td>" + escapeHtml(page.canonical ? new URL(page.canonical, page.url).pathname : "Missing") + "</td><td>" + issueCount + "</td></tr>";
    }).join("");
    resultsPanel.hidden = false;
    downloadButton.disabled = false;
  }
  async function runCrawl() {
    runButton.disabled = true;
    downloadButton.disabled = true;
    latestReport = null;
    resultsPanel.hidden = true;
    progressWrap.hidden = false;
    progress.style.width = "0%";
    progressLabel.textContent = "Preparing crawl…";
    const startedAt = new Date().toISOString();
    crawlStatus.textContent = "Discovering homepage, robots.txt and nested XML sitemaps…";
    try {
      const discovery = await crawlRequest({ action: "discover" });
      const seen = new Set();
      const queue = [];
      const seedUrls = [...(discovery.urls || [])].sort((a, b) => {
        const priority = item => item.sources && item.sources.includes("homepage") ? 0 :
          item.sources && item.sources.includes("internalLink") ? 1 : 2;
        return priority(a) - priority(b);
      });
      seedUrls.forEach(item => {
        if (item.url && !seen.has(item.url)) {
          seen.add(item.url);
          if (item.robotsAllowed !== false) queue.push({ url: item.url, robotsAllowed: true, sources: item.sources || [] });
        }
      });
      const results = [];
      const MAX_PAGES = 500;
      let cursor = 0;
      while (cursor < queue.length && results.length < MAX_PAGES) {
        const batch = queue.slice(cursor, Math.min(cursor + 10, MAX_PAGES));
        cursor += batch.length;
        crawlStatus.textContent = "Recursively inspecting " + results.length + " pages; " + queue.length + " URLs discovered so far…";
        const response = await crawlRequest({ action: "inspect", urls: batch });
        for (const page of response.results || []) {
          results.push(page);
          for (const link of page.discoveredLinks || []) {
            if (!seen.has(link) && seen.size < 5000) {
              seen.add(link);
              queue.push({ url: link, sources: ["internalLink"] });
            }
          }
        }
        const done = results.length;
        const percent = Math.min(100, Math.round(done / MAX_PAGES * 100));
        progress.style.width = percent + "%";
        progressLabel.textContent = done + " inspected · " + queue.length + " discovered · cap " + MAX_PAGES;
      }
      const allIssues = results.flatMap(page => (page.issues || []).map(issue => Object.assign({ url: page.url }, issue)));
      latestReport = {
        site: "https://collegedecoded.in",
        startedAt,
        completedAt: new Date().toISOString(),
        totalDiscovered: Math.max(discovery.totalDiscovered || 0, seen.size),
        discoveredDuringRecursiveCrawl: Math.max(0, seen.size - (discovery.urls || []).length),
        truncated: !!discovery.truncated || cursor < queue.length || seen.size >= 5000,
        discoveryComplete: !!discovery.discoveryComplete && cursor >= queue.length,
        crawlPageLimit: MAX_PAGES,
        crawlLimitReached: results.length >= MAX_PAGES && cursor < queue.length,
        sitemapErrors: discovery.sitemapErrors || 0,
        sourceCounts: discovery.sourceCounts || {},
        discoveredUrls: [...seen],
        inspectedCount: results.length,
        results
      };
      renderReport(latestReport);
      const suffix = latestReport.crawlLimitReached ? " Crawl limit reached; run another pass for remaining URLs." : " All URLs reachable within the configured discovery scope were processed.";
      crawlStatus.textContent = "Audit finished: " + seen.size + " URLs discovered; " + results.length + " inspected; " + allIssues.length + " findings." + suffix;
      progressLabel.textContent = results.length + " inspected · " + seen.size + " discovered";
      progress.style.width = "100%";
    } catch (err) {
      crawlStatus.textContent = "Crawler stopped: " + err.message + ". You can retry; no website files were changed.";
    } finally {
      runButton.disabled = false;
    }
  }
  function downloadReport() {
    if (!latestReport) return;
    const blob = new Blob([JSON.stringify(latestReport, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "collegedecoded-seo-crawl-" + new Date().toISOString().slice(0, 10) + ".json";
    document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
  }
  form.addEventListener("submit", async event => {
    event.preventDefault(); error.textContent = ""; loginButton.disabled = true; loginButton.textContent = "Verifying…";
    try {
      const result = await request("login", password.value);
      if (!result.authenticated) throw new Error("Sign-in could not be verified.");
      password.value = ""; show(true);
    } catch (err) { error.textContent = err.message; password.select(); }
    finally { loginButton.disabled = false; loginButton.textContent = "Sign in securely"; }
  });
  logoutButton.addEventListener("click", async () => {
    logoutButton.disabled = true;
    try { await request("logout"); show(false); }
    catch (_) { window.location.reload(); }
    finally { logoutButton.disabled = false; }
  });
  runButton.addEventListener("click", runCrawl);
  downloadButton.addEventListener("click", downloadReport);
  async function initialise() {
    try { const state = await request("status"); show(state.authenticated === true); }
    catch (_) { show(false); error.textContent = "Admin access is temporarily unavailable. Please sign in again."; }
  }
  initialise();
})();