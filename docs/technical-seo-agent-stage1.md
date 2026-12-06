# CollegeDecoded Technical SEO Agent — Stage 1

## Scope

Stage 1 introduces a protected administrative shell at:

- Public route: `/admin/seo-agent`
- API route: `/api/seo-agent/session`

The UI is intentionally a static HTML page so it fits the existing static HTML + Vercel Functions architecture. It contains no SEO crawl data and does not execute AI requests yet.

## Required Vercel environment variables

Configure both variables in the Vercel project settings. Add them to Preview first; add Production only when the administrator route is ready for a controlled live test.

- `SEO_AGENT_ADMIN_PASSWORD`: a unique administrator password, at least 16 characters.
- `SEO_AGENT_SESSION_SECRET`: a cryptographically random secret, at least 32 characters.

Generate a secret locally with:

```bash
openssl rand -base64 48
```

Do not commit either value, put them in frontend JavaScript, or share them in chat.

## Session security

- Password verification happens only in the serverless API.
- Sessions use an HMAC-signed, HttpOnly, Secure, SameSite=Strict cookie.
- Session lifetime is eight hours.
- Mutating requests require a same-origin HTTPS Origin header.
- Responses are marked no-store.
- The dashboard currently contains no private data. Its HTML can be fetched without signing in; all future data and action APIs must independently enforce the session check.

## Safety boundaries

- Stage 1 is read-only.
- No GitHub write access is implemented in the runtime.
- No crawler, Search Console integration, AI model call, database write, code repair, pull request, merge or production deployment is implemented.
- Never push agent-generated changes to `main`.
- Every future remediation must use a dedicated branch and a human-reviewed pull request.

## Verification checklist

1. Without environment variables, the session API returns 503 and no authenticated session.
2. With valid environment variables, a wrong password returns 401.
3. A correct password creates a Secure, HttpOnly, SameSite=Strict session cookie.
4. A session status request returns authenticated=true until expiry.
5. Logout clears the cookie.
6. Cross-origin POST requests are rejected.
7. The dashboard displays the foundation-stage notice and does not claim that crawling or monitoring is active.
