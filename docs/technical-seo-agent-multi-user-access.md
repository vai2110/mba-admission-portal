# CollegeDecoded Technical SEO Agent — Multi-user Access Architecture

## Status
Architecture specification only. This document does not change authentication behaviour, create users, provision a database, or modify production.

## Decision
The SEO Agent will support multiple individually authorised members. The initial account owner is the project owner and receives the Super Admin role. Access is granted per person, not by sharing one administrator password.

## Roles and permissions

| Capability | Super Admin | SEO Admin | SEO Analyst | Developer |
|---|---:|---:|---:|---:|
| View dashboard and reports | Yes | Yes | Yes | Yes |
| Run discovery and crawls | Yes | Yes | Yes | Yes |
| View issue history | Yes | Yes | Yes | Yes |
| Create/edit issue notes and recommendations | Yes | Yes | Yes | Yes |
| Manage members and invitations | Yes | No | No | No |
| Change roles and deactivate accounts | Yes | No | No | No |
| Manage integrations and system settings | Yes | Limited | No | Limited |
| Prepare code fixes on feature branches | Yes | No | No | Yes |
| Approve production changes | Yes | No | No | No |
| Merge to main / deploy production | Explicit owner approval only | No | No | No |

All permissions must be enforced by server-side APIs. Hiding buttons in the browser is not an access-control mechanism.

## Identity and session model

- Each member has a unique account and verified email address.
- Store password hashes using a modern password-hashing algorithm (Argon2id preferred); never store plaintext passwords.
- Use random, opaque session tokens stored hashed in the database; cookies remain HttpOnly, Secure, SameSite=Strict and Path=/.
- Rotate session tokens on login and privilege changes; support expiry, logout, and server-side revocation.
- Apply login rate limits and generic authentication errors.
- Invitations are single-use, time-limited and stored as hashes.
- Deactivated members lose access immediately, including existing sessions.
- Require verified email before account activation. Add MFA as a later security enhancement.

## Suggested persistent data model

- `seo_users`: id, email_normalized (unique), display_name, password_hash, role, status, email_verified_at, created_at, updated_at, last_login_at.
- `seo_sessions`: id, user_id, token_hash (unique), expires_at, created_at, last_seen_at, revoked_at.
- `seo_invitations`: id, email_normalized, role, token_hash (unique), expires_at, invited_by, accepted_at, created_at.
- `seo_audit_log`: id, actor_user_id, action, target_type, target_id, metadata_json, created_at.
- Future crawl tables: `seo_crawl_runs`, `seo_crawl_pages`, `seo_issues`, `seo_issue_events`.

Use database constraints and indexes for unique emails, session-token hashes, invitation-token hashes, user/session relationships and chronological audit queries.

## Recommended deployment architecture

- Use a managed PostgreSQL database reachable from Vercel serverless functions (Vercel Marketplace Postgres/Neon-compatible provider is a practical fit).
- Keep database credentials in Vercel environment variables, not in source code or browser JavaScript.
- Use a migration system and version-controlled SQL migrations.
- Keep Preview and Production database credentials/data isolated. Preview should use a separate database or isolated schema; never let Preview mutate Production data.
- Seed the first Super Admin through a one-time, server-side bootstrap process. Do not hard-code an email or password in the repository.
- Do not create a public self-registration route. Only Super Admin invitations can add members.

## API boundaries

Planned endpoints (names are indicative; implement only after database provisioning and migration design):

- `POST /api/seo-agent/auth/login`
- `POST /api/seo-agent/auth/logout`
- `GET /api/seo-agent/auth/session`
- `POST /api/seo-agent/members/invite` — Super Admin only
- `GET /api/seo-agent/members` — Super Admin only
- `PATCH /api/seo-agent/members/:id` — Super Admin only
- `POST /api/seo-agent/members/accept-invite`
- All crawler, report, integration and remediation APIs must call a shared authentication and permission guard.

## Migration from Stage 1 / Stage 2

1. Provision isolated Preview and Production database environments.
2. Add schema migrations and a one-time Super Admin bootstrap flow.
3. Implement identity, invitations, role checks, session revocation and audit logging.
4. Add member-management UI to `/admin/seo-agent`.
5. Convert crawler endpoints to use the shared user/session guard.
6. Test role boundaries, expired/revoked sessions, invitation expiry, CSRF/origin checks and audit events in Preview.
7. Preserve the existing single-password login as a temporary Preview-only fallback during migration; remove it only after multi-user login is verified. Do not leave a shared-password fallback enabled in Production.
8. No production migration, merge, or deployment without explicit owner approval.

## Acceptance criteria

- Two separate members can log in with separate identities.
- A Super Admin can invite, change role and deactivate a member.
- An Analyst cannot access member-management APIs even by crafting direct requests.
- A Developer cannot approve or deploy production changes.
- Deactivated users cannot reuse old sessions.
- Security-relevant actions create audit-log records.
- Preview and Production databases are isolated.
- No user credentials or session tokens appear in client-side code or logs.
- Existing CollegeDecoded public pages and their SEO behaviour remain unchanged.
