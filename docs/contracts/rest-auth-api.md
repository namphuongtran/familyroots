# Contract: auth-api

## Type
REST API

## Owner
backend

## Consumers
- web
- mobile

## Schema
Base route: /api/v1/auth

Core operations:
- POST /register
- POST /onboard (201 — create a clan as its first admin, or ask to join one by code, for an already-authenticated user)
- POST /login
- POST /logout
- POST /refresh
- POST /forgot-password
- POST /resend-verification
- GET /me
- PATCH /me (updates full_name and preferred_locale)
- DELETE /me (deletes the caller's own account — [ADR-079](../decisions/079-account-deletion-and-person-anonymisation.md))
- POST /me/fcm-token
- DELETE /me/fcm-token

Request/response expectations:
- Bearer JWT is required after login.
- Register **names no clan**. `POST /register` takes `email`, `password` and `full_name`
  only, and a body carrying `clan_action`, `clan_code`, `clan_id`, `clan_name` or
  `clan_slug` is a 422 `auth.register_names_no_clan` (ADR-075 amendment, #331). A clan
  is created or joined only by `POST /onboard`, where `clan_action` is **required**. See
  "Registering with no clan" below.
- `clan_code` (onboard, `clan_action=join`) names the clan to join.
  It is the clan's **slug**, not its UUID, and it must match the same
  `^[a-z0-9]+(?:-[a-z0-9]+)*$` pattern, **2 to 100 chars**; anything else is a 422
  `validation_error` naming `body.clan_code`. A well-formed code that no clan
  carries is a 404 `clan_not_found`. See the deprecation window below.
- `clan_slug` (onboard, `clan_action=create`) must match
  `^[a-z0-9]+(?:-[a-z0-9]+)*$`, `_SLUG_PATTERN` verbatim: lowercase ASCII alphanumerics and single
  hyphens, **2 to 100 chars**; anything else is a 422 `validation_error` naming
  `body.clan_slug`. Clients slugify the clan name before submitting (the slug
  appears in URLs and export filenames).
- **The two-character minimum is the database's** (#190). `clans.slug` has never
  held a shorter code, and since migration 040 its CHECK enforces this same
  shape. Before the API carried the minimum, a one-character `clan_slug` on
  `POST /register` answered 500 for a fresh email and 201 for an existing one;
  now it is the same 422 for both, before the identity provider is called. Register
  no longer takes the field at all (#331); the shape now guards `POST /onboard`.
- `POST /register` is **non-enumerating (ADR-021)**: it returns the identical
  201 body whether or not the email already has an account. Clan-input
  refusal (`auth.register_names_no_clan`) is a schema validator and runs *before* the
  identity is created, so it is returned identically on both paths — only the
  account-existence signal itself
  (previously 409 `auth.email_already_exists`) is gone. An existing email
  gets a silent, best-effort password-reset/recovery email instead of an
  error; a fresh email proceeds through the normal create-and-verify flow.
  See [error-codes.md](error-codes.md) and
  [frontend-integration-guide.md](frontend-integration-guide.md).
- An email whose former account was deleted, but whose `user_profiles` row
  remains, is a fresh email here: the same 201, and a new account with no
  membership. Before ADR-078 it answered 409 `conflict` and created nothing
  ([ADR-078](../decisions/078-a-former-accounts-email-goes-to-the-account-the-provider-now-gives-it.md)).
- Login returns authenticated session/profile data for client bootstrap.
- A deactivated account (`is_active = false`) gets **403 `account_deactivated`**
  at login — no tokens, no profile data. See `auth-flow.md` and
  `error-codes.md`.
- `POST /refresh` is **not** gated on `is_active` (`AuthSessionService` is
  DB-free by design): the tokens it returns are unusable against a deactivated
  account because every authenticated request is gated at the
  `get_current_user` chokepoint (see `auth-flow.md`).
- **Email verification**: register creates the identity unconfirmed and sends a
  verification email best-effort. Login with an unconfirmed email fails with
  **403 `email_not_verified`** (not 401 — credentials were correct). Clients should
  offer "resend verification" on that error.
- `POST /resend-verification` is 200 always (non-enumerating — same message whether
  or not the email exists); body `{"email": ...}`.
- FCM token endpoints are used by mobile and any push-enabled clients.
- `POST /forgot-password` is 200 always (non-enumerating); triggers a Supabase
  recovery email. Reset **completion is client-side**: the email link opens the
  web page `/{locale}/reset-password` with a `token_hash`/`type=recovery`, and one
  submit there calls the Supabase SDK `verify_otp({type:'recovery', token_hash})`
  then `update_user({password})` (ADR-063; mobile users finish there too). The
  backend has no `reset-password` endpoint by design. The web pages are built (#201,
  `/{locale}/forgot-password` and `/{locale}/reset-password`), and so is the template that
  links them (#202, `supabase/templates/recovery.html`). The hosted project has sent it since
  2026-10-18 (#203); a hosted email sent before that carries Supabase's default link
  ([frontend-integration-guide.md](frontend-integration-guide.md) § 3.1 and § 4).

### The join identifier: `clan_code` now, `clan_id` for one more release

**Decided on 2026-08-26.** [ADR-057](../decisions/057-the-invitation-link-is-the-primary-join-path.md)
§ 2 made the typed join identifier the clan **code** (the slug) and left this one
question to this file, under "What this ADR deliberately does not decide": whether
`clan_id` is removed at once or accepted alongside the code for one release.

**The answer is one release, then removal.** `POST /auth/register` and
`POST /auth/onboard` accept **either** `clan_code` **or** `clan_id` on
`clan_action=join`. `clan_code` is the supported field. `clan_id` is deprecated on
this path and will be deleted, along with the 422 below.

| Request on `clan_action=join` | Result |
|---|---|
| `clan_code` alone | Resolved through `get_clan_by_slug`. This is the supported form |
| `clan_id` alone | Resolved through `get_clan_by_id`. **Deprecated** — works for one release |
| both | 422 `auth.clan_code_and_id_both_given`. Never silently reconciled |
| neither | 422 `auth.clan_id_required_for_join`, unchanged |
| a code no clan carries | 404 `clan_not_found` |
| a code failing the slug pattern or shorter than 2 chars | 422 `validation_error`, `detail.fields` contains `body.clan_code` |

**Why a window and not a clean break.** When the backend half landed, the web register form
still sent `clan_id` on join, and that form was a **separate seed** in a
separate pull request. Removing `clan_id` here would have made every join
submission 422 from the moment the backend half merged until the web half did. Keeping it cost
nothing, because the field is optional either way: nothing that sends `clan_code`
is affected by `clan_id` still being accepted.

**The web half landed on 2026-08-26, and no client in this repository sends
`clan_id` on either path any more.** The register form submits `clan_code` at
`web/src/app/[locale]/(auth)/register/page.tsx:155` for `completeOnboarding` and
`:165` for `signUp`, and the field was **removed** from `RegisterInput` and
`AuthenticatedOnboardingInput` rather than kept beside the new one
(`web/src/application/auth/ports/auth-repository.ts:17,25`, deleted by #183), so nothing the web
app can build is the both-together request the 422 below refuses. Since #183 the two
types are `RegisterInput` and `OnboardInput` in
`web/src/features/auth/model/session-dto.ts`: the generated request types with
`clan_id` omitted, which keeps that guarantee. Together with
"No other client sends it" beneath this, the window is now empty: closing it is a
deletion nobody has owned yet, not a wait for a caller to catch up.

**No other client sends it.** Counted 2026-08-26: `grep -rn
"auth/register\|auth/onboard\|clan_id" mobile/lib` returns seven lines and none of
them builds a register or onboard body -- `refresh_interceptor.dart:17` lists
`/auth/register` as a path exempt from token refresh, and the rest read `clan_id`
out of responses. `mobile/lib/features/auth/presentation/` holds `blocked_page`,
`login_page`, `message_page`, `pending_approval_page`, and `verify_email_page`, and
no register page.

**Why both together is a 422 rather than a precedence rule.** The two fields can
name **different clans**, and a membership landing on the wrong clan is the one
boundary this product cannot get wrong (root `CLAUDE.md`). A precedence rule would
resolve such a request silently, and the response would look correct.

Measured 2026-08-26 against the code this change replaced, by posting
`clan_id` = clan A and `clan_code` = clan B to `POST /auth/register`:

```
status=201 body={"data":{"message":"auth.registration_received"}}
clan_id_sent_A=d82e6613-7330-4572-997c-fe2cee39c2ce
clan_code_sent_B=mb-7629e3b957 (7629e3b9-575f-462b-9b56-c74f32e6c01e)
rows=[(UUID('d82e6613-7330-4572-997c-fe2cee39c2ce'), False)]   LANDED_ON=A
```

The old schema had no `clan_code` field, so Pydantic dropped it and the join landed
on A with a 201 and no warning. A 422 is the honest answer while two identifiers
exist, and it disappears with `clan_id`.

**`auth.clan_id_required_for_join` keeps its name** even though the field it names
is the deprecated one. Spec § 7.1b writes the register screen's field-level error
handling around that exact code
(`docs/superpowers/specs/2026-08-02-design-system-and-screens.md:866-869`), and
[error-codes.md](error-codes.md) documents it. Renaming a stable error code would be
a second breaking change for no gain. Read it as "no clan identifier was supplied".

**What to delete when the window closes.** `clan_id` on `RegisterRequest` and
`AuthenticatedOnboardingRequest` (`backend/app/schemas/auth.py`), its branch in
`AuthCommandHandler._resolve_join_target`, the
`auth.clan_code_and_id_both_given` code and its four i18n entries, the two rows
above that mention `clan_id`, and the two tests named for it in
`backend/tests/integration/test_join_by_clan_code.py`. The `clan_not_found` copy
itself is **not** changed here: that message is shared with clan detail and the
platform-admin routes, and the inline register-field wording spec § 7.1b asks for
belongs to the web form.

### Registering with no clan

**Decided on 2026-08-26**, and recorded in
[ADR-058](../decisions/058-registration-may-name-no-clan.md). This section extends "The
join identifier" above rather than replacing any of it: everything that section says
about `clan_code`, `clan_id`, and the deprecation window still holds whenever
`clan_action` is present.

**Amended 2026-11-21 (#331, [ADR-075](../decisions/075-sign-up-names-no-clan-and-onboarding-opens-on-create.md) amendment).** `POST /register` accepts no clan field, and `clan_action` is required on `POST /onboard`. The rest of this section describes the ADR-058 shape it replaced, kept for the reasoning.

| Request to `POST /register` | Result |
|---|---|
| `email`, `password`, `full_name` only | **201.** An account is created with **no clan membership**. The only supported body, and the one the web sends |
| any of `clan_action`, `clan_code`, `clan_id`, `clan_name`, `clan_slug`, with any value | 422 `auth.register_names_no_clan`, `detail.fields` lists the ones sent. Nothing is created, and the answer is the same for an existing email |

The 201 body is the same non-enumerating `{"data": {"message": ...}}` as every other
register outcome, and the verification email is still sent. The new code cannot leak whether an
email is registered because the refusal lives in `RegisterRequest` itself, where it runs before
the route body and cannot consult the identity provider at all.

**Why the route needs this at all.** `POST /invitations/{token}/accept` requires an
authenticated caller — `Auth | Yes` at
[rest-invitations-api.md](rest-invitations-api.md):62, and the route declares
`Depends(get_current_user)` at `backend/app/api/v1/invitations.py:95-99`. An invited
person holds a token, has no clan code to type and no clan to found, and so had no way to
create the account that accept then requires them to hold. ADR-057 recorded that finding;
this closes it. The order a client should implement is: **register (no clan) → verify
email → login → accept**. The web implements it since #196: the invitation page's signed-out state links to
`/{locale}/register?from=invitation`, and the form reached that way sends `email`, `password`
and `full_name` only. The marker carries no part of the token, and the person opens the
invitation link again after signing in.

**Since #291 the web sends this body from every sign-up** ([ADR-075](../decisions/075-sign-up-names-no-clan-and-onboarding-opens-on-create.md)),
and the marker decides only the copy. A person with no invitation follows **register (no clan) →
verify email → login → `POST /onboard`**: a signed-in account with no membership lands on the
onboarding form, which opens on `clan_action=create`. No shipped client sends `clan_action` to
`POST /register` now, and the route still accepts it exactly as "The join identifier" says.

**What a clanless account looks like at login.** `POST /login` returns the ordinary
envelope with the membership fields empty:

```json
{ "data": { "access_token": "...", "refresh_token": "...", "expires_in": 3600,
  "user": { "clan_id": null, "role": null, "is_approved": false,
            "has_pending_membership": false, "...": "..." } } }
```

That triple — `clan_id` null, `is_approved` false, `has_pending_membership` false — is the
exact condition spec § 7.1b's sibling section § 7.2a uses to select its **onboarding
variant** (`docs/superpowers/specs/2026-08-02-design-system-and-screens.md:925-927`). It
is **not** the pending-approval state, which requires `has_pending_membership: true`. A
client must not tell a clanless user that a join request is being reviewed.

**`POST /onboard` is unchanged and still requires `clan_action`.** Its response
`RegisterResponse` types `clan_id` as non-optional, so it has no way to answer for an
account with no clan, and the route exists only to attach an already-authenticated user to
one. ADR-058 § 3 holds the reasoning. The invitee's path does not call it: their membership
arrives from accept. An invitee who signs in before reopening the link still lands on the
onboarding form, as every clanless account does. Since #291 every other person who signs up on the
web with a password calls it after signing in, as a Google user always has.

**The invitation token is not accepted by `POST /register`.** ADR-058 § 4 and § 5 record
why, including the four objections to granting the membership during sign-up and the reason
accept cannot create an account. Nothing about the invitation contract changes here.

Response shapes (all 2xx bodies are `{"data": ...}` — see
[Response envelope](README.md#response-envelope)):

`POST /register` (201) — **uniform for both paths** (ADR-021: non-enumerating,
no `user_id`/`clan_id`/`is_approved`/`email` — the client always routes to a
"check your email" screen; real profile state arrives after verify + login):
```json
{ "data": { "message": "..." } }
```

`POST /onboard` (201) — **unchanged**, still the full profile shape (this is
an authenticated surface — attaching an already-logged-in user to a clan —
with no enumeration concern, so it kept `RegisterResponse`):
```json
{
  "data": {
    "user_id": "...", "email": "...", "full_name": "...",
    "clan_id": "...", "is_approved": false, "message": "..."
  }
}
```

`POST /login` — tokens plus a **nested** `user` profile object:
```json
{
  "data": {
    "access_token": "...", "refresh_token": "...", "expires_in": 3600,
    "user": {
      "id": "...", "email": "...", "full_name": "...",
      "clan_id": "...", "clan_name": "...", "role": "...",
      "is_approved": true, "has_pending_membership": false,
      "person_id": "...", "preferred_locale": "vi", "platform_role": "user"
    }
  }
}
```

`POST /refresh` — **tokens only**, no `user`:
```json
{ "data": { "access_token": "...", "refresh_token": "...", "expires_in": 3600 } }
```

`POST /logout`, `PATCH /me`, `DELETE /me`, `POST /me/fcm-token`, `DELETE /me/fcm-token`,
`POST /forgot-password`, `POST /resend-verification` — a message envelope:
```json
{ "data": { "message": "..." } }
```

`GET /me` — the profile object directly under `data` (same shape as `login`'s
nested `user`):
```json
{ "data": { "id": "...", "email": "...", "full_name": "...", "...": "..." } }
```

### `DELETE /me` — delete your own account (ADR-079, #333)

Bearer JWT only; no `X-Current-Clan-Id` (the account spans every clan it belongs to).
No body. On **200** (`{"data": {"message": "..."}}`) the backend has:

- deleted the sign-in account at the identity provider (Supabase `auth.admin.delete_user`);
- deleted every `user_clan_roles` row of the account, approved and pending, in every clan;
- deleted its push tokens and its `user_profiles` row (identity claims go with the profile),
  and left a tombstone row under the same id that holds no email, no name and no person link;
- written one `account.delete` audit row (`clan_id` null, `resource_type = user`,
  `new_value = {"profile_removed": bool, "clan_ids": [...]}` — ids only, never the email or name).

Persons in clan trees are clan data and **stay**, including the one this account was
linked to. To erase a person, a clan admin uses `POST /persons/{id}/anonymise`
([rest-persons-api.md](rest-persons-api.md)).

| Status | Code | When |
|---|---|---|
| 409 | `account.last_admin_transfer_first` | The caller is the only approved admin of at least one clan. `detail.clans` lists `{clan_id, clan_name}` for each. Nothing was deleted. The client points the person to transfer the admin role (`PATCH /clans/me/users/{user_id}/role`) first |
| 503 | `auth_provider_unavailable` | The provider could not be reached. Nothing was deleted. Every role reads as it did, except a role another admin set while the request ran, which stands; retry |

The backend holds no database connection while it waits for the provider (ADR-028). The
order of its steps is in ADR-079, amended 2026-12-27 (#453).

`new_value` carries a third key, `clans_left_without_admin: [clan ids]`, only when the
account was a clan's only approved admin at the moment its rows went. That takes a co-admin
who promotes the caller back and steps down while the request is at the provider, and the
deletion cannot refuse by then. A reader of the audit trail treats the key as a clan that
needs an admin restored by hand (ADR-079, "What this costs").

**Sign out right after.** An access token already issued still verifies until it
expires (Supabase's default is one hour). Every authenticated request made with it in
that window, a second `DELETE /me` included, gets **403 `account_deactivated`**, the
answer a deactivated account gets, and no profile is created for it. A client must clear
its session on 200, and treats that 403 the same way. (No client calls this route yet: the
web and mobile screens for it are not built, ADR-079.)

### Profile field semantics (login and `GET /me`)

- `full_name` — the identity provider's `user_metadata.full_name`, the one store
  the auth path reads a name from
  ([ADR-076](../decisions/076-the-name-typed-at-sign-up-is-the-providers-full-name.md)).
  `POST /register` writes the `full_name` it is sent there, so a password account
  reads back the name it typed. `PATCH /me` and a Google profile write the same
  field, so a later name wins. `POST /login` reads it from the sign-in, and
  `GET /me` and `POST /onboard` from the **presented access token**, so a value
  `PATCH /me` writes appears there from the next token refresh onward. An account
  a backend without ADR-076 registered, which never saved a name, answers `""`.
  `user_profiles.display_name`, which the clan member lists read, is a separate
  copy written once when the profile row is created, and `PATCH /me` does not
  change it.
- `has_pending_membership` — true when the user has any membership row with
  `is_approved = false`. **Both** `POST /login` and `GET /me` compute it from the
  same query port, so they agree for the same user; clients do not need a
  follow-up `GET /me` after login just to read this flag.
- `preferred_locale` — echoed from the session's identity metadata
  (`user_metadata.preferred_locale`), validated against `vi|en|zh|fr`; unknown or
  absent → `"vi"`. `GET /me` reads the claim off the **presented access token**, so
  a value written by `PATCH /me` appears here from the next token refresh onward.
- `clan_id`/`clan_name`/`role`/`is_approved` describe **one** membership, chosen
  deterministically — see below.
- `platform_role` — `"super_admin"` or `"user"`, always present, read from
  `user_profiles.platform_role` (#181, ADR-061 § 5). It is `"super_admin"` exactly
  when the platform routes' `get_super_admin` check would pass; any other stored
  value, and a user with no `user_profiles` row yet, is `"user"`. It is
  independent of `role`: a super admin with no membership has `clan_id: null`,
  `role: null`, `platform_role: "super_admin"`. Clients use it to route, not to
  authorize — `/api/v1/platform` checks the row itself on every request. Login
  and `GET /me` read the same column, so they agree for the same user.

### Which membership login returns (multi-clan users)

A user may belong to several clans. `POST /login` returns exactly one membership,
selected by a fixed, documented ordering
([ADR-035](../decisions/035-deterministic-login-membership-selection.md)):

1. **approved before pending** (`is_approved DESC`),
2. then **oldest `joined_at` first** (the membership row's `created_at` — the same
   value `GET /me/clans` exposes as `joined_at`),
3. then **lowest `clan_id`** as a final tiebreak.

`role` is non-null only when the selected membership is approved, so a
purely-pending user gets `role: null`, `is_approved: false`. `GET /me` applies the
same ordering over **approved memberships only**.

This is a *landing hint*, not server-side state: clan selection is still the
client's, sent per request as `X-Current-Clan-Id` (see
[frontend-integration-guide.md](frontend-integration-guide.md#12-clan-resolution)).

## Versioning & Compatibility Rules
- Adding optional auth/profile fields is non-breaking.
- Changing login/register payload requirements is breaking.
- `POST /register`'s response shape changed (ADR-021, 2026-07-14) from the
  full `RegisterResponse` to a uniform `{"message": ...}` envelope, taken as a
  breaking change deliberately accepted pre-frontend (no client consumed the
  old shape yet).
- `POST /register` and `POST /onboard` changed their **join** identifier
 (ADR-057 § 2, 2026-08-26) from a `clan_id` UUID to a `clan_code`
  slug. This is a breaking change to two public routes, landed with a
  one-release deprecation window rather than a clean break — see "The join
  identifier" above for the window, its reason, and the exact list of what to
  delete when it closes.
- Keep error envelopes and token semantics stable across client releases.
- The login membership-selection ordering (ADR-035) is load-bearing for client
  bootstrap; changing it is a behaviour change requiring a new ADR.
