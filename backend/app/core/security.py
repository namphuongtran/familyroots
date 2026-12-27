"""JWT validation via Supabase JWKS, auth dependencies, and super admin guard."""

import asyncio
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx2
import jwt
from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import AppError, AuthenticationError, ForbiddenError
from app.core.locale import SUPPORTED_LOCALES
from app.core.rls import set_request_clan_id
from app.domain.auth.identity_provider import IdentityUnavailableError
from app.domain.auth.platform_role import platform_role_of
from app.infrastructure.persistence._profile import ensure_profile_row
from app.models.user_profile import UserProfile

# auto_error=False so a MISSING/malformed Authorization header raises our own
# AuthenticationError (401) instead of FastAPI's bare HTTPException(403) — a present
# token that is invalid also yields 401, so "no/!bad credentials" is consistently 401.
security = HTTPBearer(auto_error=False)

# Thread-safe JWKS cache using asyncio.Lock
_jwks_cache: dict[str, Any] | None = None
_jwks_cache_time: float = 0.0
_jwks_lock: asyncio.Lock | None = None
_JWKS_TTL: float = 3600.0  # 1 hour
_JWKS_FETCH_TIMEOUT: float = 5.0  # seconds — bound the auth path on cache miss


def _get_jwks_lock() -> asyncio.Lock:
    """Lazily create a Lock bound to the current event loop."""
    global _jwks_lock
    if _jwks_lock is None:
        _jwks_lock = asyncio.Lock()
    return _jwks_lock


async def get_supabase_jwks() -> dict[str, Any]:
    """Fetch Supabase public JWKS with thread-safe in-memory caching (1-hour TTL)."""
    global _jwks_cache, _jwks_cache_time

    # Fast path: check without lock
    now = time.monotonic()
    if _jwks_cache is not None and (now - _jwks_cache_time) < _JWKS_TTL:
        return _jwks_cache

    # Slow path: acquire lock, double-check, then fetch
    async with _get_jwks_lock():
        now = time.monotonic()
        if _jwks_cache is not None and (now - _jwks_cache_time) < _JWKS_TTL:
            return _jwks_cache

        # Bounded fetch: on a cache miss every request needing token verification
        # funnels through here, so a hung JWKS endpoint must fail fast (503 via
        # IdentityUnavailableError) instead of stalling the whole service.
        async with httpx2.AsyncClient(timeout=_JWKS_FETCH_TIMEOUT) as client:
            url = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"
            try:
                resp = await client.get(url)
                resp.raise_for_status()
                # .json() must stay INSIDE the guard: a 200 with a non-JSON body (a
                # captive portal / proxy / gateway returning an HTML error page) makes
                # it raise ValueError (json.JSONDecodeError), which is NOT an
                # httpx2.HTTPError — so outside this try it would escape as a 500 on
                # every token-verified request during the cache-miss window.
                jwks = resp.json()
            except httpx2.HTTPError as exc:
                raise IdentityUnavailableError(f"JWKS fetch failed: {exc}") from exc
            except ValueError as exc:
                raise IdentityUnavailableError(f"JWKS response was not valid JSON: {exc}") from exc
            _jwks_cache = jwks
            _jwks_cache_time = now
            return _jwks_cache


async def verify_supabase_token(token: str) -> dict[str, Any]:
    """Validate a Supabase-issued JWT. Returns the decoded payload."""
    try:
        jwks = await get_supabase_jwks()
        # Derive the accepted algorithms from the project's own JWKS keys instead
        # of hardcoding (Supabase's modern signing keys are ES256, older projects
        # RS256 — and a future rotation must not break verification). Fall back to
        # both known families if the keys omit "alg".
        algorithms = sorted({k["alg"] for k in jwks.get("keys", []) if k.get("alg")}) or [
            "ES256",
            "RS256",
        ]
        key = _signing_key(token, jwks)
        payload: dict[str, Any] = jwt.decode(
            token,
            key,
            algorithms=algorithms,
            audience="authenticated",
            issuer=f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1",
        )
        return payload
    except jwt.PyJWTError as exc:
        raise AuthenticationError("invalid_token") from exc


def _signing_key(token: str, jwks: dict[str, Any]) -> jwt.PyJWK:
    """Pick the JWKS key named by the token's ``kid`` (a lone key if no ``kid``)."""
    keys = jwt.PyJWKSet.from_dict(jwks).keys
    kid = jwt.get_unverified_header(token).get("kid")
    if kid is not None:
        for k in keys:
            if k.key_id == kid:
                return k
        raise jwt.PyJWKClientError(f"no JWKS key with kid {kid!r}")
    if len(keys) == 1:
        return keys[0]
    raise jwt.PyJWKClientError("token has no kid and the JWKS holds several keys")


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """FastAPI dependency — extract and validate JWT from Authorization header.

    Also enforces the account-deactivation invariant (H1, review 2026-07-18):
    deactivation lives only in our DB — the Supabase JWT stays valid — so it is
    gated HERE, the single chokepoint every authenticated route inherits by
    construction. Only an explicit ``is_active = False`` blocks; a missing
    profile row (``None``) is a brand-new account that ``ensure_user_profile``
    will provision on this same request.

    A deleted account is the first case, not the second: ``DELETE /auth/me`` leaves
    an inactive tombstone row under the ``sub`` (ADR-079), so the access token it
    was called with, valid until it expires, is refused here.
    """
    if credentials is None:
        raise AuthenticationError("missing_token")
    payload = await verify_supabase_token(credentials.credentials)
    is_account_active = await db.scalar(
        select(UserProfile.is_active).where(UserProfile.id == uuid.UUID(payload["sub"]))
    )
    if is_account_active is False:
        raise ForbiddenError("account_deactivated")
    return payload


# Throttle last_login_at updates: skip if last update was less than 5 min ago.
_LOGIN_UPDATE_INTERVAL = 300  # seconds


def _jwt_language(current_user: dict[str, Any]) -> str:
    """The recipient's chosen locale from the JWT metadata, validated (unknown → 'vi')."""
    loc = current_user.get("user_metadata", {}).get("preferred_locale")
    return loc if loc in SUPPORTED_LOCALES else "vi"


async def ensure_user_profile(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserProfile:
    """Lazy-create or refresh the local UserProfile on every authenticated request.

    On first login the row is created from JWT claims.  On subsequent
    requests ``last_login_at`` is refreshed (throttled to once per 5 min).

    Both branches COMMIT rather than flush: this dependency provisions/refreshes
    the profile independently of the route's own business operation, so it must
    not be rolled back if that unrelated later operation fails (and on
    read-only requests there is no other commit in the request to carry it).
    """
    user_id = uuid.UUID(current_user["sub"])

    result = await db.execute(select(UserProfile).where(UserProfile.id == user_id))
    profile = result.scalar_one_or_none()

    if profile is None:
        email: str = current_user.get("email", "")
        user_metadata: dict[str, Any] = current_user.get("user_metadata", {})

        # ON CONFLICT DO NOTHING + re-select makes this idempotent and race-safe:
        # if a concurrent first-login request already inserted the row, this
        # request's INSERT is a no-op and the re-select still finds a row —
        # the "loser" of the race no longer raises IntegrityError/500.
        # Supabase sub<->email is 1:1 only among live accounts: a row whose account
        # was deleted still holds its email, and ensure_profile_row releases it to
        # this sub first (ADR-078).
        await ensure_profile_row(
            db,
            user_id,
            email,
            user_metadata.get("full_name"),
            language=_jwt_language(current_user),
            last_login_at=datetime.now(UTC),
        )
        await db.commit()

        profile = (
            await db.execute(select(UserProfile).where(UserProfile.id == user_id))
        ).scalar_one()
    else:
        now = datetime.now(UTC)
        changed = False
        desired_language = _jwt_language(current_user)
        if profile.language != desired_language:
            profile.language = desired_language
            changed = True
        if (
            profile.last_login_at is None
            or (now - profile.last_login_at).total_seconds() > _LOGIN_UPDATE_INTERVAL
        ):
            profile.last_login_at = now
            changed = True
        if changed:
            await db.commit()

    # Deactivation (is_active=False) is enforced upstream in get_current_user — the
    # chokepoint every authenticated route inherits. No duplicate check here.

    return profile


async def get_super_admin(
    profile: UserProfile = Depends(ensure_user_profile),
) -> UserProfile:
    """Dependency that allows access only to the platform super admin.

    Queries ``user_profiles.platform_role``; ``ensure_user_profile`` has already
    rejected a deactivated account.
    """
    if platform_role_of(profile.platform_role) != "super_admin":
        raise ForbiddenError("super_admin_required")
    return profile


async def get_current_clan_id(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_current_clan_id: str | None = Header(default=None),
) -> uuid.UUID:
    """Resolve the active clan_id for the authenticated user.

    Implements a Slack-style clan switcher:
    - Client sends ``X-Current-Clan-Id`` header to select active clan.
    - If user belongs to exactly one clan and no header is sent,
      the single clan is auto-selected (zero-friction UX).
    - If user belongs to multiple clans and no header is sent,
      returns 400 asking the client to specify one.
    - If header is sent but user doesn't belong to that clan, returns 403.

    Used as a FastAPI dependency on all clan-scoped endpoints.
    """
    from app.models.user_clan_role import UserClanRole

    user_id = uuid.UUID(current_user["sub"])

    # Deactivation (is_active=False) is enforced upstream in get_current_user — the
    # chokepoint every authenticated route inherits. No duplicate check here.

    # Fetch all approved clan memberships for this user
    result = await db.execute(
        select(UserClanRole.clan_id).where(
            UserClanRole.user_id == user_id,
            UserClanRole.is_approved.is_(True),
        )
    )
    approved_clan_ids: list[uuid.UUID] = list(result.scalars().all())

    if not approved_clan_ids:
        raise ForbiddenError("no_approved_clan_membership")

    # Resolve the active clan from the header (validating membership) or auto-select.
    if x_current_clan_id is not None:
        try:
            resolved_clan_id = uuid.UUID(x_current_clan_id)
        except ValueError as exc:
            raise AppError(400, "invalid_clan_id_format") from exc

        if resolved_clan_id not in approved_clan_ids:
            raise ForbiddenError("clan_membership_required")
    elif len(approved_clan_ids) == 1:
        # No header: auto-select if exactly one clan.
        resolved_clan_id = approved_clan_ids[0]
    else:
        # Multiple clans, no header — client must specify via X-Current-Clan-Id.
        raise AppError(400, "multiple_clans_no_selection")

    # A suspended clan is off-limits to all its members, not just admins: reject
    # every clan-scoped request once the platform has deactivated the clan.
    from app.models.clan import Clan

    is_active = await db.scalar(select(Clan.is_active).where(Clan.id == resolved_clan_id))
    if not is_active:
        raise ForbiddenError("clan_suspended")

    # RLS layer-2 (SP-3, ADR-008): record the active clan so the request session sets
    # app.clan_id on each transaction, and apply it to the CURRENT transaction now — it
    # began (during auth) before the clan was known, so this same session's later queries
    # must be clan-scoped immediately. No-op at the DB when RLS is disabled or the session
    # is privileged (set_config is harmless there).
    set_request_clan_id(resolved_clan_id)
    await db.execute(select(func.set_config("app.clan_id", str(resolved_clan_id), True)))

    return resolved_clan_id
