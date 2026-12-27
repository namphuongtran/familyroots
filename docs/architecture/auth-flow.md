# Authentication & Authorization Flow

End-to-end description of how a request goes from JWT to an authorized, clan-scoped
handler call. Code: `backend/app/core/security.py`, `app/core/permissions.py`,
`app/application/auth/command_handler.py` (and siblings), `app/infrastructure/supabase_identity_provider.py`.

## Token validation

- Identity provider is **Supabase Auth**. The backend validates the Bearer JWT
  against the project's **JWKS** (cached 1 hour, asyncio-Lock guarded refresh),
  `audience="authenticated"`.
- No session state server-side; refresh happens via `POST /auth/refresh`
  (Supabase refresh token, returns tokens only).

## Per-request identity pipeline

1. `get_current_user` — decode + verify JWT, **and the deactivation gate**:
   `user_profiles.is_active = false` → 403 `account_deactivated`. This is the
   single chokepoint enforced on **every authenticated request** (H1 fix,
   2026-07-18); `ensure_user_profile` and `get_current_clan_id` no longer
   carry their own copy of this check. Also enforced at `POST /auth/login`
   (403 `account_deactivated`, no tokens/profile returned). `POST /auth/refresh`
   is intentionally **ungated** — `AuthSessionService` is DB-free by design, and
   refreshed tokens are inert against a deactivated account because every
   subsequent authenticated call re-checks here. Accepted consequence: a
   deactivated user cannot call `POST /auth/logout` either (403) — their
   refresh token stays live at Supabase but is useless against the API.
   **A deleted account reads the same.** `DELETE /auth/me` leaves an inactive
   tombstone row under the `sub` (ADR-079, amended 2026-12-27 by #453), so the
   access token it was called with is refused here until it expires, and step 2
   never provisions a profile for it.
2. `ensure_user_profile` — **lazy upsert** of `user_profiles` on first sight of a
   user (no Supabase webhook dependency), through `ensure_profile_row`, the one writer
   of a new row (also used by register, onboard and invitation accept). A row outlives
   its Supabase account, so its email can be held by an account that no longer exists;
   before inserting, the writer rewrites that row's email to `<id>@released.invalid`
   and the new `sub` gets a fresh row with nothing carried over (ADR-078).
3. `get_current_clan_id` — resolves the active clan from the `X-Current-Clan-Id`
   header: auto-selects when the user belongs to exactly one clan; 400 when ambiguous;
   403 when not an approved member. **Suspended clan** → 403 `clan_suspended`.
   There is intentionally **no tenant middleware** — scoping is explicit per route.
4. Role check — `require_role(ClanRole.X)` (hierarchical `viewer < editor < admin`)
   or `RequireClanRole([...])` (explicit set), reading `user_clan_role` and requiring
   `is_approved = true`.
5. Handlers/repositories then filter every read/write by `clan_id`
   (see `multi-tenancy.md` — app-layer isolation is the only enforced layer today).

Super-admin routes (`/api/v1/platform`) bypass clan context and are gated by
`get_super_admin` — `user_profiles.platform_role = 'super_admin'` **from the DB**,
never a JWT claim or env match. Bootstrap via `scripts/bootstrap_super_admin.py` only.

## Registration & email verification (ADR-015, ADR-021)

- `POST /auth/register` creates the Supabase identity **unconfirmed**
  (`email_confirm: False` via admin API), creates profile + clan membership in the
  DB, then sends the verification email **best-effort** (a mail failure never fails
  registration).
- **Compensation invariant**: if DB-side setup fails after the identity was created,
  the orphan Supabase user is deleted — and no verification email is ever sent on
  the compensation path.
- Login with correct credentials but unconfirmed email → **403 `email_not_verified`**
  (distinct from 401; the client offers "resend verification").
- **Register is non-enumerating (ADR-021, 2026-07-14)**: `POST /auth/register`
  returns the identical 201 `{"data": {"message": "..."}}` whether or not the
  email already has an account — no `409 auth.email_already_exists`, no
  `user_id`/`clan_id` in the response (that shape is now onboard-only). An
  existing email silently gets a best-effort password-reset/recovery email
  instead of an error. Clan-input validation
  (`clan_id_required_for_join`/`clan_name_required_for_create`/
  `clan_slug_taken`/`clan_not_found`) runs **before** the identity is created,
  so those codes still return identically on both paths — closing both the
  status-code oracle (the old 409) and the subtler validation-order oracle
  that would otherwise let a bad clan input reveal whether the email existed.
  A residual timing side-channel (the two branches do different work) is
  accepted, mitigated by the rate limit below — see ADR-021 for the full
  rationale.
- `POST /auth/resend-verification` and `POST /auth/forgot-password` always return
  200 with the same message whether or not the account exists (**non-enumerating**;
  register now matches this pattern too).
- Password-reset **completion is client-side** (Supabase `verify_otp` + `update_user`);
  the backend has no reset-password endpoint by design. Both email links land as a
  `token_hash` on a web page of ours, spent only by a user action (ADR-063, built by
  #200 to #203). The web pages are built: `/{locale}/verify-email/confirm` (#200), and
  `/{locale}/forgot-password` with `/{locale}/reset-password` (#201). The templates that link
  them live in `supabase/templates/` (#202), and the local stack sends them. The owner pushed
  them to the hosted project on 2026-10-18 (#203). Neither email passes a redirect: the link's origin is
  the Supabase Site URL.
- Ops prerequisite: Supabase dashboard "Confirm email" ON + SMTP configured. The hosted project
  sends through Resend from `noreply@getnami.dev` since 2026-10-18 (ADR-071,
  `docs/ops/supabase-hosted-project.md` § 4d).

## Error semantics

Identity-provider failures map **truthfully**: infrastructure unavailability → 503
`identity_unavailable`; bad credentials → 401; policy denials → 403 with a stable
`code` (`email_not_verified`, `account_deactivated`, `clan_suspended`,
`clan_membership_required`). Envelope: `{"error": {code, message, detail}}`.

## Rate limiting

Sliding window, **20 req/min/IP, over exactly these paths, whatever the method**,
all in one bucket: `/api/v1/auth/register`, `/onboard`, `/login`, `/refresh`,
`/forgot-password`, `/resend-verification`, and `/api/v1/invitations/{token}/accept`. These
are the routes where an account or a token can be guessed or probed. Every other route passes
uncounted, including `GET`/`PATCH /auth/me`, `/auth/me/fcm-token` and `/auth/logout`: a wrong
bearer token there is a 401 and a signed token cannot be guessed, and the web's server guard
sends `GET /auth/me` with the web's address, not the user's (ADR-021, amended 2026-10-11 by
#280).

**Where the count lives (ADR-072).** In production it is in Upstash Redis, one sorted set per IP
shared by every Vercel instance, checked and recorded in one Lua script, so a burst is refused at
20 whichever instance serves each request. Production refuses to boot without
`KV_REST_API_URL` and `KV_REST_API_TOKEN`. Development, tests and the e2e harness set neither and
count in process memory. If the store errors or does not answer within 0.5 s, the request is
decided by the instance's own in-memory bucket and Sentry gets a warning, so sign-in never fails
because of the store; during such an outage the limit is per instance again.
The count is `RATE_LIMIT_AUTH_MAX_REQUESTS`, default 20, which no production deployment sets; only the authenticated e2e harness's backend raises it, to
1000, because that suite sends every request from one address (ADR-021, amended
2026-10-07 by #226). The 60-second window is fixed. The scope was extended to cover `/invitations/{token}/accept`
— the one token-bearing, unauthenticated-adjacent surface outside the
limiter — in ADR-021 (2026-07-14); this is now **shipped**, not a backlog
item. Admin invitation CRUD under `/clans/{clan_id}/invitations` is
deliberately **not** covered — it requires an authenticated approved admin
and isn't the surface this limiter protects.
