"""``DELETE /api/v1/auth/me`` — a signed-in user deletes their own account (ADR-079, #333).

Every case reads outcomes, per ``.claude/rules/testing.md``: the rows that remain in
Postgres after the request, read on a privileged connection, and the calls the identity
fake received. None of them asks whether a handler method ran.

**Wiring is production's.** ``get_db`` is a real ``RlsSession`` (the request role) and
``get_system_db`` is the privileged maker, the split ``create_app`` uses. The route
depends on ``get_system_db`` for its writes (``get_account_deletion_handler``). Since
#453 ``get_current_user`` is not replaced either: every request carries a real RS256
token and the JWKS cache holds this module's key, so the gate runs, and its read is what
opens the request session's transaction. Only the identity provider is a fake.

Negative controls run 2026-11-21, each seen to fail and then reverted:

- ``get_account_deletion_handler`` re-pointed at ``get_db``: under the request role with no
  clan GUC, ``user_clan_roles_upd`` and ``_del`` are clan-keyed, so the last-admin lock
  reads no row and the explicit role DELETE removes none. The last-admin test answered
  ``assert 200 == 409`` (the clan's only admin was deleted), and the first test's audit row
  read ``{"clan_ids": [], ...}`` (the roles went only by the profile's FK cascade).
- ``lock_clans_where_sole_admin`` replaced by ``[]``: the last-admin test fails on
  ``assert 200 == 409``.
- the ``delete_user`` call removed from the handler: three tests fail, the provider-outage
  one on ``assert 200 == 503``.

Negative controls for #453, run 2026-12-27, each seen to fail and then reverted. The
readings on ``main`` at ``533d019`` come first, because three tests were written red:

- ``main``: the token test read ``'super_admin_required' == 'account_deactivated'``; the
  nothing-held test read ``idle_in_transaction: 2`` and ``role_rows: 'locked'``; the
  co-admin test read ``'waited on a lock the first request holds'``.
- the tombstone insert removed: the token test fails as it did on ``main``.
- the request session not released: the nothing-held test reads ``idle_in_transaction: 1``
  with ``role_rows: 'free'``.
- the first commit replaced by a flush: the nothing-held test reads ``'locked'``, and the
  co-admin test waits on the lock.
- the step-down removed: the co-admin test reads ``(200, None)``. The second admin was
  deleted too, and the clan was left with none.
- the undo removed: the provider-failure test reads ``viewer`` where ``admin`` was.
- the undo widened to every viewer row of the user: the same test reads ``admin`` on the
  row that was a viewer before the request.
- the undo matched on the role alone, without the row's ``updated_at``: the co-admin's
  ``viewer`` test reads ``admin`` in the clan where the co-admin had just set ``viewer``.
- the second look at the admin sets removed from the deleting transaction: the
  left-without-an-admin test finds no ``clans_left_without_admin`` in the audit row.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable, Generator
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import psycopg
import pytest
import sqlalchemy as sa
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

import app.core.security as security_module
from app.core.database import RlsSession, get_db, get_system_db
from app.core.rls import set_request_clan_id
from app.domain.auth.identity_provider import IdentityUnavailableError
from app.infrastructure.dependencies import get_identity_provider
from app.main import create_app

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


# Every connection of this module carries this name, so a reading of
# ``pg_stat_activity`` counts the sessions of the request under test and nothing a
# neighbouring module left behind.
_APPLICATION_NAME = "account-deletion-test"

_KID = "account-deletion-test-key"
_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture()
async def engine(migrated_db_url: str) -> AsyncGenerator[AsyncEngine]:
    eng = create_async_engine(migrated_db_url, connect_args={"application_name": _APPLICATION_NAME})
    yield eng
    await eng.dispose()


@pytest.fixture(autouse=True)
def _signing_keys() -> Generator[None]:
    """Prime the JWKS cache with this module's key, so ``verify_supabase_token`` and
    the gate behind it run for real on every request."""
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(_PRIVATE_KEY.public_key(), as_dict=True)
    jwk.update({"kid": _KID, "use": "sig", "alg": "RS256"})
    old = security_module._jwks_cache, security_module._jwks_cache_time
    security_module._jwks_cache = {"keys": [jwk]}
    security_module._jwks_cache_time = time.monotonic()
    yield
    security_module._jwks_cache, security_module._jwks_cache_time = old


@pytest.fixture(autouse=True)
def _reset_clan_context() -> Generator[None]:
    set_request_clan_id(None)
    yield
    set_request_clan_id(None)


class _FakeIdentity:
    """Records ``delete_user``; ``fail`` makes the provider unreachable.

    ``in_flight`` runs once, while the call is in the air. That is where a test reads
    what the request holds at that moment, or sends a second request into the gap."""

    def __init__(self) -> None:
        self.deleted: list[str] = []
        self.fail = False
        self.in_flight: Callable[[], Awaitable[None]] | None = None

    async def delete_user(self, user_id: str) -> None:
        if self.in_flight is not None:
            # One shot: a request sent from inside the probe must not run it again.
            probe, self.in_flight = self.in_flight, None
            await probe()
        if self.fail:
            raise IdentityUnavailableError("provider down")
        self.deleted.append(user_id)


@pytest.fixture()
def identity() -> _FakeIdentity:
    return _FakeIdentity()


@pytest.fixture()
async def http(engine: AsyncEngine, identity: _FakeIdentity) -> AsyncGenerator[AsyncClient]:
    rls_factory = async_sessionmaker(
        engine, sync_session_class=RlsSession, expire_on_commit=False, class_=AsyncSession
    )
    system_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    app = create_app()

    async def _override_db() -> AsyncGenerator[AsyncSession]:
        async with rls_factory() as session:
            yield session

    async def _override_system_db() -> AsyncGenerator[AsyncSession]:
        async with system_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_system_db] = _override_system_db
    app.dependency_overrides[get_identity_provider] = lambda: identity

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
        yield ac


# ── seed + read helpers (privileged connection) ──────────────────────────────


async def _clan(engine: AsyncEngine) -> uuid.UUID:
    cid = uuid.uuid4()
    async with engine.begin() as conn:
        await conn.execute(
            sa.text("INSERT INTO clans (id, name, slug) VALUES (:id, :n, :s)"),
            {"id": cid, "n": f"Họ {cid.hex[:4]}", "s": f"acct-{cid.hex[:10]}"},
        )
    return cid


def _email(user_id: uuid.UUID) -> str:
    return f"acct-{user_id.hex[:10]}@example.com"


async def _user(engine: AsyncEngine, *, person_id: uuid.UUID | None = None) -> uuid.UUID:
    uid = uuid.uuid4()
    async with engine.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO user_profiles (id, email, display_name, person_id) "
                "VALUES (:id, :e, 'Người Dùng', :p)"
            ),
            {"id": uid, "e": _email(uid), "p": person_id},
        )
        await conn.execute(
            sa.text(
                "INSERT INTO user_fcm_tokens (user_id, token, device_platform) "
                "VALUES (:u, :t, 'web')"
            ),
            {"u": uid, "t": f"tok-{uid.hex}"},
        )
    return uid


async def _role(
    engine: AsyncEngine, clan_id: uuid.UUID, user_id: uuid.UUID, role: str, approved: bool = True
) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO user_clan_roles "
                "(id, clan_id, user_id, role, is_approved, approved_by, approved_at) "
                "VALUES (:id, :c, :u, :r, :a, CASE WHEN :a THEN :u END, "
                "CASE WHEN :a THEN now() END)"
            ),
            {"id": uuid.uuid4(), "c": clan_id, "u": user_id, "r": role, "a": approved},
        )


async def _person(engine: AsyncEngine, clan_id: uuid.UUID) -> uuid.UUID:
    pid = uuid.uuid4()
    async with engine.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO persons (id, full_name, gender, created_by_clan_id, created_by) "
                "VALUES (:id, 'Nguyễn Văn Liên Kết', 'male', :c, :c)"
            ),
            {"id": pid, "c": clan_id},
        )
        await conn.execute(
            sa.text("INSERT INTO clan_memberships (person_id, clan_id) VALUES (:p, :c)"),
            {"p": pid, "c": clan_id},
        )
    return pid


async def _count(engine: AsyncEngine, sql: str, **params: Any) -> int:
    async with engine.connect() as conn:
        return int((await conn.execute(sa.text(sql), params)).scalar_one())


async def _rows_of(engine: AsyncEngine, user_id: uuid.UUID) -> dict[str, int]:
    """``profile`` counts rows that still carry the account: its email, its name or the
    right to sign in. The tombstone a deletion leaves carries none of the three."""
    return {
        "profile": await _count(
            engine,
            "SELECT count(*) FROM user_profiles WHERE id = :u "
            "AND (is_active OR email = :e OR display_name IS NOT NULL)",
            u=user_id,
            e=_email(user_id),
        ),
        "roles": await _count(
            engine, "SELECT count(*) FROM user_clan_roles WHERE user_id = :u", u=user_id
        ),
        "tokens": await _count(
            engine, "SELECT count(*) FROM user_fcm_tokens WHERE user_id = :u", u=user_id
        ),
    }


async def _profile_row(engine: AsyncEngine, user_id: uuid.UUID) -> tuple[Any, ...] | None:
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                sa.text(
                    "SELECT email, display_name, person_id, is_active, platform_role "
                    "FROM user_profiles WHERE id = :u"
                ),
                {"u": user_id},
            )
        ).one_or_none()
    return None if row is None else tuple(row)


async def _roles_of(engine: AsyncEngine, user_id: uuid.UUID) -> list[tuple[Any, ...]]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            sa.text(
                "SELECT clan_id, role, is_approved FROM user_clan_roles "
                "WHERE user_id = :u ORDER BY clan_id"
            ),
            {"u": user_id},
        )
        return [tuple(r) for r in rows]


async def _approved_admins(engine: AsyncEngine, clan_id: uuid.UUID) -> int:
    return await _count(
        engine,
        "SELECT count(*) FROM user_clan_roles WHERE clan_id = :c AND role = 'admin' "
        "AND is_approved",
        c=clan_id,
    )


def _auth(user_id: uuid.UUID) -> dict[str, str]:
    """A real RS256 access token for ``user_id``, valid for an hour, as Supabase's
    are. It carries the email and the name, which is what a re-provisioned profile
    would be written from."""
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": str(user_id),
            "email": _email(user_id),
            "aud": "authenticated",
            # The issuer verify_supabase_token compares against, read off the same object.
            "iss": f"{security_module.settings.SUPABASE_URL.rstrip('/')}/auth/v1",  # type: ignore[attr-defined]
            "iat": now,
            "exp": now + timedelta(hours=1),
            "user_metadata": {"full_name": "Người Dùng"},
        },
        _PRIVATE_KEY,
        algorithm="RS256",
        headers={"kid": _KID},
    )
    return {"Authorization": f"Bearer {token}"}


async def _set_role(
    http: AsyncClient, *, actor: uuid.UUID, clan: uuid.UUID, target: uuid.UUID, role: str
) -> int | str:
    """``PATCH /clans/me/users/{target}/role`` as ``actor``, the route an admin's own
    client uses. Run as a task of its own, so the clan it selects does not reach the
    request it is sent from inside of, and bounded, so a lock reads as a wait."""
    try:
        answer = await asyncio.wait_for(
            http.patch(
                f"/api/v1/clans/me/users/{target}/role",
                params={"role": role},
                headers={**_auth(actor), "X-Current-Clan-Id": str(clan)},
            ),
            timeout=5,
        )
    except TimeoutError:
        return "waited on a lock the deletion holds"
    return answer.status_code


# ── the readings ──────────────────────────────────────────────────────────────


async def test_deleting_an_account_removes_the_provider_user_roles_profile_and_audits_it(
    engine: AsyncEngine, http: AsyncClient, identity: _FakeIdentity
) -> None:
    """The end state of #333's first bullet, read row by row. The user is an editor in
    one clan and pending in another, so both kinds of membership are on trial, and is
    linked to a person, who must stay: the person is the clan's data."""
    clan_a, clan_b = await _clan(engine), await _clan(engine)
    admin_a, admin_b = await _user(engine), await _user(engine)
    await _role(engine, clan_a, admin_a, "admin")
    await _role(engine, clan_b, admin_b, "admin")
    linked = await _person(engine, clan_a)
    user = await _user(engine, person_id=linked)
    await _role(engine, clan_a, user, "editor")
    await _role(engine, clan_b, user, "viewer", approved=False)

    # The premise: the rows exist before the request.
    assert await _rows_of(engine, user) == {"profile": 1, "roles": 2, "tokens": 1}

    resp = await http.delete("/api/v1/auth/me", headers=_auth(user))

    assert resp.status_code == 200, resp.text
    assert set(resp.json()) == {"data"}
    assert identity.deleted == [str(user)]
    assert await _rows_of(engine, user) == {"profile": 0, "roles": 0, "tokens": 0}

    # Nobody else's rows moved, and the linked person is still in the tree.
    assert await _rows_of(engine, admin_a) == {"profile": 1, "roles": 1, "tokens": 1}
    assert await _rows_of(engine, admin_b) == {"profile": 1, "roles": 1, "tokens": 1}
    assert (
        await _count(
            engine, "SELECT count(*) FROM persons WHERE id = :p AND NOT is_deleted", p=linked
        )
        == 1
    )

    async with engine.connect() as conn:
        audit = (
            await conn.execute(
                sa.text(
                    "SELECT actor_id, clan_id, resource_id, old_value, new_value::text "
                    "FROM audit_logs WHERE action = 'account.delete' AND actor_id = :u"
                ),
                {"u": user},
            )
        ).one()
    assert audit.actor_id == user
    assert audit.resource_id == user
    assert audit.clan_id is None
    assert audit.old_value is None
    # The erased data is not copied into the append-only trail.
    assert f"acct-{user.hex[:10]}@example.com" not in audit.new_value
    assert "Người Dùng" not in audit.new_value
    assert str(clan_a) in audit.new_value and str(clan_b) in audit.new_value
    assert set(json.loads(audit.new_value)) == {"profile_removed", "clan_ids"}


async def test_the_last_admin_of_a_clan_is_refused_and_nothing_is_deleted(
    engine: AsyncEngine, http: AsyncClient, identity: _FakeIdentity
) -> None:
    """Refusal must name the clan to transfer, and must leave the account whole: no
    provider call, no row removed, no audit row."""
    clan = await _clan(engine)
    user = await _user(engine)
    await _role(engine, clan, user, "admin")
    editor = await _user(engine)
    await _role(engine, clan, editor, "editor")

    resp = await http.delete("/api/v1/auth/me", headers=_auth(user))

    assert resp.status_code == 409, resp.text
    error = resp.json()["error"]
    assert error["code"] == "account.last_admin_transfer_first"
    assert [c["clan_id"] for c in error["detail"]["clans"]] == [str(clan)]
    assert identity.deleted == []
    assert await _rows_of(engine, user) == {"profile": 1, "roles": 1, "tokens": 1}
    assert (
        await _count(
            engine,
            "SELECT count(*) FROM audit_logs WHERE action = 'account.delete' AND actor_id = :u",
            u=user,
        )
        == 0
    )


async def test_an_admin_with_a_co_admin_may_delete_and_the_clan_keeps_one(
    engine: AsyncEngine, http: AsyncClient, identity: _FakeIdentity
) -> None:
    """The other side of the refusal, so a rule that refused every admin fails here."""
    clan = await _clan(engine)
    user, other = await _user(engine), await _user(engine)
    await _role(engine, clan, user, "admin")
    await _role(engine, clan, other, "admin")

    resp = await http.delete("/api/v1/auth/me", headers=_auth(user))

    assert resp.status_code == 200, resp.text
    assert identity.deleted == [str(user)]
    assert (
        await _count(
            engine,
            "SELECT count(*) FROM user_clan_roles WHERE clan_id = :c AND role = 'admin' "
            "AND is_approved",
            c=clan,
        )
        == 1
    )


async def test_a_provider_failure_leaves_every_row_in_place(
    engine: AsyncEngine, http: AsyncClient, identity: _FakeIdentity
) -> None:
    """An outage at the provider leaves the account as it was, so the person can retry,
    rather than losing their memberships while keeping a sign-in account that leads
    nowhere. The person is an admin beside a co-admin, and a viewer elsewhere, so
    whatever the request wrote before the provider call is on trial: every role must
    read exactly as it did, the viewer row included."""
    clan, other_clan = await _clan(engine), await _clan(engine)
    user, other = await _user(engine), await _user(engine)
    await _role(engine, clan, user, "admin")
    await _role(engine, clan, other, "admin")
    await _role(engine, other_clan, other, "admin")
    await _role(engine, other_clan, user, "viewer")
    roles_before = await _roles_of(engine, user)
    profile_before = await _profile_row(engine, user)
    assert sorted(r[1] for r in roles_before) == ["admin", "viewer"]
    identity.fail = True

    resp = await http.delete("/api/v1/auth/me", headers=_auth(user))

    assert resp.status_code == 503, resp.text
    assert await _rows_of(engine, user) == {"profile": 1, "roles": 2, "tokens": 1}
    assert await _roles_of(engine, user) == roles_before
    assert await _profile_row(engine, user) == profile_before
    assert (
        await _count(
            engine,
            "SELECT count(*) FROM audit_logs WHERE action = 'account.delete' AND actor_id = :u",
            u=user,
        )
        == 0
    )


async def test_a_provider_failure_then_a_retry_ends_with_the_account_fully_deleted(
    engine: AsyncEngine, http: AsyncClient, identity: _FakeIdentity
) -> None:
    """#453: a failed attempt must leave nothing that stops the next one."""
    clan = await _clan(engine)
    user, other = await _user(engine), await _user(engine)
    await _role(engine, clan, user, "admin")
    await _role(engine, clan, other, "admin")
    identity.fail = True

    failed = await http.delete("/api/v1/auth/me", headers=_auth(user))
    assert failed.status_code == 503, failed.text

    identity.fail = False
    retried = await http.delete("/api/v1/auth/me", headers=_auth(user))

    assert retried.status_code == 200, retried.text
    assert identity.deleted == [str(user)]
    assert await _rows_of(engine, user) == {"profile": 0, "roles": 0, "tokens": 0}
    assert await _approved_admins(engine, clan) == 1
    assert (
        await _count(
            engine,
            "SELECT count(*) FROM audit_logs WHERE action = 'account.delete' AND actor_id = :u",
            u=user,
        )
        == 1
    )


async def test_a_token_issued_before_the_deletion_cannot_bring_the_profile_back(
    engine: AsyncEngine, http: AsyncClient, identity: _FakeIdentity
) -> None:
    """#453. The access token the person deleted with stays valid for up to an hour: it
    is verified against the JWKS, not at the provider. A role-gated route sits on
    ``ensure_user_profile``, which writes a profile for a ``sub`` it has no row for, from
    the token's email and name. So the deletion leaves a tombstone under the id, and the
    gate refuses the token."""
    clan = await _clan(engine)
    admin = await _user(engine)
    await _role(engine, clan, admin, "admin")
    user = await _user(engine)
    await _role(engine, clan, user, "editor")

    deleted = await http.delete("/api/v1/auth/me", headers=_auth(user))
    assert deleted.status_code == 200, deleted.text

    # GET /platform/clans sits on ensure_user_profile, the writer of a missing row.
    after = await http.get("/api/v1/platform/clans", headers=_auth(user))

    assert after.status_code == 403, after.text
    assert after.json()["error"]["code"] == "account_deactivated"
    # Nothing of the account came back: no row holds its email, and the one row left
    # under its id is the tombstone.
    assert (
        await _count(engine, "SELECT count(*) FROM user_profiles WHERE email = :e", e=_email(user))
        == 0
    )
    assert await _profile_row(engine, user) == (
        f"{user}@deleted.invalid",
        None,
        None,
        False,
        "user",
    )
    assert await _rows_of(engine, user) == {"profile": 0, "roles": 0, "tokens": 0}

    # The route the token was used on answers the same, and the provider is not asked
    # a second time.
    again = await http.delete("/api/v1/auth/me", headers=_auth(user))
    assert (again.status_code, again.json()["error"]["code"]) == (403, "account_deactivated")
    assert identity.deleted == [str(user)]


async def test_nothing_is_held_while_the_provider_call_is_in_flight(
    engine: AsyncEngine, http: AsyncClient, identity: _FakeIdentity
) -> None:
    """#453, ADR-028. Read from Postgres while the provider call is in the air: no
    session of this request sits idle in a transaction, the request session the gate
    read on included, and another connection can lock every role row of the clan
    without waiting, which is what a concurrent role change or removal has to do."""
    clan = await _clan(engine)
    user, other = await _user(engine), await _user(engine)
    await _role(engine, clan, user, "admin")
    await _role(engine, clan, other, "admin")
    seen: dict[str, Any] = {}

    async def _read_what_is_held() -> None:
        async with engine.connect() as conn:
            seen["idle_in_transaction"] = (
                await conn.execute(
                    sa.text(
                        "SELECT count(*) FROM pg_stat_activity "
                        "WHERE application_name = :n AND pid <> pg_backend_pid() "
                        "AND state LIKE 'idle in transaction%'"
                    ),
                    {"n": _APPLICATION_NAME},
                )
            ).scalar_one()
            try:
                await conn.execute(
                    sa.text("SELECT id FROM user_clan_roles WHERE clan_id = :c FOR UPDATE NOWAIT"),
                    {"c": clan},
                )
                seen["role_rows"] = "free"
            except sa.exc.DBAPIError as exc:
                if not isinstance(exc.orig, psycopg.errors.LockNotAvailable):
                    raise
                seen["role_rows"] = "locked"
            await conn.rollback()

    identity.in_flight = _read_what_is_held
    resp = await http.delete("/api/v1/auth/me", headers=_auth(user))

    assert resp.status_code == 200, resp.text
    assert seen == {"idle_in_transaction": 0, "role_rows": "free"}


async def test_a_co_admin_who_deletes_while_the_first_is_at_the_provider_is_refused(
    engine: AsyncEngine, http: AsyncClient, identity: _FakeIdentity
) -> None:
    """The port's promise, kept without the lock: two admins of one clan deleting at
    once serialize, and the second is refused with nothing of theirs deleted. The second
    request is sent while the first one's provider call is in the air, the widest gap
    there is."""
    clan = await _clan(engine)
    first, second = await _user(engine), await _user(engine)
    await _role(engine, clan, first, "admin")
    await _role(engine, clan, second, "admin")
    seen: dict[str, Any] = {}

    async def _the_second_admin_deletes_too() -> None:
        try:
            answer = await asyncio.wait_for(
                http.delete("/api/v1/auth/me", headers=_auth(second)), timeout=5
            )
        except TimeoutError:
            # A lock held across the provider call: the second waits for the first,
            # which is waiting here for the second.
            seen["second"] = "waited on a lock the first request holds"
            return
        seen["second"] = (answer.status_code, answer.json().get("error", {}).get("code"))

    identity.in_flight = _the_second_admin_deletes_too
    resp = await http.delete("/api/v1/auth/me", headers=_auth(first))

    assert resp.status_code == 200, resp.text
    assert seen["second"] == (409, "account.last_admin_transfer_first")
    assert identity.deleted == [str(first)]
    assert await _rows_of(engine, second) == {"profile": 1, "roles": 1, "tokens": 1}
    assert await _roles_of(engine, second) == [(clan, "admin", True)]
    assert await _approved_admins(engine, clan) == 1


async def test_a_role_a_co_admin_sets_while_the_provider_call_fails_is_not_undone(
    engine: AsyncEngine, http: AsyncClient, identity: _FakeIdentity
) -> None:
    """The undo puts back what the deletion took, and nothing an admin decided in the
    meantime. The person is an admin of two clans. While the provider call is in the
    air, the co-admin of the first one sets them to ``viewer`` through the role route,
    which is the role the step-down had already written, so the role alone cannot tell
    the two writes apart. The provider then fails. The first clan must read ``viewer``,
    as the co-admin decided, and the second ``admin``, as it was."""
    decided, untouched = await _clan(engine), await _clan(engine)
    user, co_admin, other = await _user(engine), await _user(engine), await _user(engine)
    for clan, admin in (
        (decided, user),
        (decided, co_admin),
        (untouched, user),
        (untouched, other),
    ):
        await _role(engine, clan, admin, "admin")
    seen: dict[str, Any] = {}

    async def _the_co_admin_sets_viewer() -> None:
        seen["set"] = await _set_role(
            http, actor=co_admin, clan=decided, target=user, role="viewer"
        )

    identity.in_flight = _the_co_admin_sets_viewer
    identity.fail = True

    resp = await http.delete("/api/v1/auth/me", headers=_auth(user))

    assert resp.status_code == 503, resp.text
    assert seen["set"] == 200
    assert {clan: role for clan, role, _ in await _roles_of(engine, user)} == {
        decided: "viewer",
        untouched: "admin",
    }


async def test_a_clan_the_gap_left_without_an_admin_is_named_in_the_audit_row(
    engine: AsyncEngine, http: AsyncClient, identity: _FakeIdentity
) -> None:
    """What the lock used to rule out and the step-down does not: while the provider
    call is in the air, the co-admin promotes the person back and then steps down
    themselves, both through the role route, and both are allowed, because at each
    moment the clan has another admin. The provider account is gone by the time the
    rows go, so the deletion cannot refuse. It must say so: the audit row names the
    clan. The last assertion is the cost, read rather than hidden."""
    clan = await _clan(engine)
    user, co_admin = await _user(engine), await _user(engine)
    await _role(engine, clan, user, "admin")
    await _role(engine, clan, co_admin, "admin")
    seen: dict[str, Any] = {}

    async def _the_co_admin_promotes_them_back_then_steps_down() -> None:
        seen["promote"] = await _set_role(
            http, actor=co_admin, clan=clan, target=user, role="admin"
        )
        seen["step_down"] = await _set_role(
            http, actor=co_admin, clan=clan, target=co_admin, role="viewer"
        )

    identity.in_flight = _the_co_admin_promotes_them_back_then_steps_down

    resp = await http.delete("/api/v1/auth/me", headers=_auth(user))

    assert resp.status_code == 200, resp.text
    assert seen == {"promote": 200, "step_down": 200}
    assert await _rows_of(engine, user) == {"profile": 0, "roles": 0, "tokens": 0}
    async with engine.connect() as conn:
        new_value = (
            await conn.execute(
                sa.text(
                    "SELECT new_value::text FROM audit_logs "
                    "WHERE action = 'account.delete' AND actor_id = :u"
                ),
                {"u": user},
            )
        ).scalar_one()
    assert json.loads(new_value).get("clans_left_without_admin") == [str(clan)]
    assert await _approved_admins(engine, clan) == 0
