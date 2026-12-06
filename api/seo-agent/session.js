const crypto = require("crypto");

const COOKIE_NAME = "__Host-cdseo_session";
const SESSION_SECONDS = 8 * 60 * 60;

function send(res, status, payload) {
  res.status(status);
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.setHeader("Cache-Control", "no-store, private");
  res.setHeader("Pragma", "no-cache");
  res.setHeader("X-Content-Type-Options", "nosniff");
  return res.end(JSON.stringify(payload));
}

function safeEqual(left, right) {
  const a = Buffer.from(String(left || ""), "utf8");
  const b = Buffer.from(String(right || ""), "utf8");
  return a.length === b.length && a.length > 0 && crypto.timingSafeEqual(a, b);
}

function allowedSameOrigin(req) {
  const origin = req.headers.origin;
  const host = String(req.headers.host || "").toLowerCase();
  if (!origin || !host) return false;
  try {
    const parsed = new URL(origin);
    const secure = parsed.protocol === "https:" || parsed.hostname === "localhost";
    return secure && parsed.host.toLowerCase() === host;
  } catch (_) {
    return false;
  }
}

function cookieValue(req) {
  const header = String(req.headers.cookie || "");
  for (const part of header.split(";")) {
    const index = part.indexOf("=");
    if (index < 0) continue;
    if (part.slice(0, index).trim() === COOKIE_NAME) {
      return part.slice(index + 1).trim();
    }
  }
  return "";
}

function signature(expiry, secret) {
  return crypto.createHmac("sha256", secret).update(expiry).digest("base64url");
}

function validSession(req, secret) {
  const token = cookieValue(req);
  const split = token.indexOf(".");
  if (split < 1) return false;
  const expiry = token.slice(0, split);
  const supplied = token.slice(split + 1);
  if (!/^\d{10,13}$/.test(expiry) || !supplied) return false;
  const expiryMs = Number(expiry);
  if (!Number.isFinite(expiryMs) || expiryMs <= Date.now()) return false;
  return safeEqual(supplied, signature(expiry, secret));
}

function setSessionCookie(res, value, maxAge) {
  res.setHeader("Set-Cookie",
    COOKIE_NAME + "=" + value +
    "; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=" + maxAge
  );
}

function clearSessionCookie(res) {
  setSessionCookie(res, "", 0);
}

function readBody(req) {
  let body = req.body;
  if (typeof body === "string") {
    try { body = JSON.parse(body); } catch (_) { return null; }
  }
  return body && typeof body === "object" ? body : null;
}

module.exports = function handler(req, res) {
  const password = process.env.SEO_AGENT_ADMIN_PASSWORD;
  const secret = process.env.SEO_AGENT_SESSION_SECRET;

  const passwordConfigured = typeof password === "string" && password.length >= 16;
  const sessionSecretConfigured = typeof secret === "string" && secret.length >= 32;

  if (!passwordConfigured || !sessionSecretConfigured) {
    // Safe diagnostics only: never log secret values or their exact lengths.
    console.error("[SEO Agent config]", {
      passwordConfigured,
      sessionSecretConfigured,
      nodeEnv: process.env.NODE_ENV || "unknown"
    });
    return send(res, 503, {
      ok: false,
      authenticated: false,
      error: "The SEO Agent admin access has not been configured."
    });
  }

  if (req.method === "GET") {
    const authenticated = validSession(req, secret);
    return send(res, 200, { ok: true, authenticated });
  }

  if (req.method !== "POST") {
    res.setHeader("Allow", "GET, POST");
    return send(res, 405, { ok: false, error: "Method not allowed." });
  }

  if (!allowedSameOrigin(req)) {
    return send(res, 403, { ok: false, error: "Request origin not allowed." });
  }

  const body = readBody(req);
  if (!body || !["login", "logout"].includes(body.action)) {
    return send(res, 400, { ok: false, error: "Invalid request." });
  }

  if (body.action === "logout") {
    clearSessionCookie(res);
    return send(res, 200, { ok: true, authenticated: false });
  }

  const suppliedPassword = typeof body.password === "string" ? body.password : "";
  if (!suppliedPassword || suppliedPassword.length > 512 || !safeEqual(suppliedPassword, password)) {
    return send(res, 401, { ok: false, authenticated: false, error: "Incorrect password." });
  }

  const expiry = String(Date.now() + SESSION_SECONDS * 1000);
  const token = expiry + "." + signature(expiry, secret);
  setSessionCookie(res, token, SESSION_SECONDS);
  return send(res, 200, { ok: true, authenticated: true });
};
