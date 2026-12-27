"""Shared UserProfile provisioning — idempotent, race-safe upsert.

Every writer of a new ``user_profiles`` row is here. ``ensure_profile_row`` writes an
account's row: the repos' ``ensure_profile`` (register, onboard, invitation accept) and
``ensure_user_profile`` in ``app/core/security.py`` (first authenticated request) all
call it. ``replace_profile_with_tombstone`` writes the row a deleted account leaves.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.user_profile import UserProfile

logger = logging.getLogger(__name__)

# RFC 2606 reserves `.invalid`: no address under it can ever be delivered to. Response
# schemas type the profile email as `str`, not `EmailStr`, so the placeholder is safe
# to read back.
RELEASED_EMAIL_DOMAIN = "released.invalid"
# The email of the tombstone a deleted account leaves (ADR-079). The id in front of it
# keeps the value unique under uq_user_profiles_email.
DELETED_EMAIL_DOMAIN = "deleted.invalid"


async def _lock_profile_id(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Serialise the writers of one account's row until the transaction ends."""
    await session.execute(
        sa.select(sa.func.pg_advisory_xact_lock(sa.func.hashtextextended(str(user_id), 0)))
    )


async def _release_email_held_by_another_profile(
    session: AsyncSession, user_id: uuid.UUID, email: str
) -> None:
    """Free ``email`` from a row the provider no longer gives it to (ADR-078).

    ``user_profiles.id`` has no foreign key to ``auth.users``, so a row outlives its
    Supabase account. Supabase holds one live account per email at a time, and the
    caller's ``user_id`` arrived with that email from the provider, so any other row
    still holding it is stale. That row keeps its id, roles, person link and history;
    only its email becomes ``<id>@released.invalid``. Nothing moves to ``user_id``.

    Runs only when ``user_id`` has no row yet, so it fires on the insert that would
    otherwise violate ``uq_user_profiles_email``. An empty email is never released:
    the provider guarantees nothing about it, and two live accounts may both lack one.
    """
    if not email:
        return
    own_row = aliased(UserProfile)
    stmt = (
        sa.update(UserProfile)
        .where(
            UserProfile.email == email,
            UserProfile.id != user_id,
            ~sa.exists().where(own_row.id == user_id),
        )
        .values(email=sa.cast(UserProfile.id, sa.Text) + f"@{RELEASED_EMAIL_DOMAIN}")
        .returning(UserProfile.id)
    )
    released = (await session.execute(stmt)).scalars().all()
    for former_id in released:
        # Ids only: the email is personal data and stays out of the logs.
        logger.warning(
            "user_profiles: released the email of former account %s to new account %s",
            former_id,
            user_id,
        )


async def ensure_profile_row(
    session: AsyncSession,
    user_id: uuid.UUID,
    email: str,
    display_name: str | None,
    *,
    language: str | None = None,
    last_login_at: datetime | None = None,
) -> None:
    """Provision the local UserProfile row if absent.

    ON CONFLICT DO NOTHING on the PK makes a concurrent duplicate insert a no-op
    (no IntegrityError, no clobber — the first writer's row and display_name win).
    The insert runs under a per-id advisory lock, see the comment in the body.
    An email still held by a former account's row is released first, see
    ``_release_email_held_by_another_profile``.
    Flushes (not commits): the caller's handler/UoW owns the transaction.
    """
    # Serialise concurrent provisioning of the same account. ON CONFLICT (id) only
    # absorbs conflicts on the id arbiter: two racers with the same id and email can
    # make the loser fail on uq_user_profiles_email before it sees the winner's row.
    # Holding this transaction-level lock until commit means the loser's release
    # check and insert run after the winner's row is visible, so the id arbiter fires.
    await _lock_profile_id(session, user_id)
    await _release_email_held_by_another_profile(session, user_id, email)
    values: dict[str, Any] = {
        "id": user_id,
        "email": email,
        "display_name": display_name or email.split("@")[0],
    }
    if language is not None:
        values["language"] = language
    if last_login_at is not None:
        values["last_login_at"] = last_login_at
    stmt = pg_insert(UserProfile).values(**values).on_conflict_do_nothing(index_elements=["id"])
    await session.execute(stmt)
    await session.flush()


async def replace_profile_with_tombstone(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """Delete an account's profile row and leave a tombstone under its id (ADR-079).

    Returns whether a profile row existed. The delete runs first, so the foreign keys
    that point at the row act as they did when it was only deleted. The tombstone is
    a new row: no email, no name, no person link, the default platform role, and
    ``is_active = False``, which is what ``get_current_user`` refuses. An access token
    issued before the deletion verifies until it expires, and without this row
    ``ensure_user_profile`` would read its ``sub`` as a brand-new account.

    Both statements are one transaction, under the lock ``ensure_profile_row`` takes,
    so no reader ever finds the id without a row and no provisioning slips in between.
    """
    await _lock_profile_id(session, user_id)
    removed = (
        await session.execute(
            sa.delete(UserProfile).where(UserProfile.id == user_id).returning(UserProfile.id)
        )
    ).first()
    await session.execute(
        sa.insert(UserProfile).values(
            id=user_id,
            email=f"{user_id}@{DELETED_EMAIL_DOMAIN}",
            display_name=None,
            is_active=False,
        )
    )
    return removed is not None
