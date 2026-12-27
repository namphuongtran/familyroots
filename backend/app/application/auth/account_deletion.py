"""Delete your own account (ADR-079).

A signed-in user removes their sign-in account at the identity provider, their clan
memberships and roles, their push tokens and their profile row. The persons in a clan's
tree are clan data and stay, including one this account was linked to; a clan admin
anonymises a person separately (``PersonCommandHandler.anonymise``).

Refused while the user is the only approved admin of any clan, so no clan is left with
nobody to run it: the user transfers the admin role first.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from app.application.shared.audit import track_audit_event
from app.domain.auth.identity_provider import IdentityProvider
from app.domain.auth.repository import AccountRepository, SteppedDownRole
from app.domain.shared.exceptions import ConflictError
from app.domain.shared.unit_of_work import UnitOfWork
from app.domain.shared.value_objects import ActorInfo

logger = logging.getLogger(__name__)

# The actor role on the audit row. The action is the account's own, not one taken
# under a clan role.
_ACCOUNT_ACTOR_ROLE = "user"


class AccountDeletionHandler:
    """The one use case: delete the caller's own account."""

    def __init__(
        self,
        repo: AccountRepository,
        uow: UnitOfWork,
        identity: IdentityProvider,
        release_request_session: Callable[[], Awaitable[None]],
    ) -> None:
        self._repo = repo
        self._uow = uow
        self._identity = identity
        # Ends the transaction the request's own session is in. ``get_current_user``
        # read ``is_active`` on it, and this handler works on another session.
        self._release_request_session = release_request_session

    async def delete_own_account(self, *, user_id: uuid.UUID) -> None:
        """Delete the account whose id is ``user_id`` (the JWT ``sub``).

        Three steps. No database connection is held across the second, because the
        provider's latency is not ours to control (ADR-028):

        1. Lock and check the admin sets. Refusal writes nothing. Otherwise the user
           steps down as admin wherever they are one, and that is committed, which
           releases the lock. Every count of a clan's admins now leaves the user out,
           so a co-admin who leaves in the gap is the last one and is refused.
        2. Delete the provider account. If that raises, the step-down is undone and
           the person can retry: nothing of theirs has changed.
        3. Lock the admin sets again, delete the rows, leave the tombstone, and
           commit with the audit row. The provider account is gone by now, so this
           step cannot refuse. If the gap made the user an admin again and left them
           the only one, the audit row and an error log name the clan.

        Two windows are left. A request that dies between 1 and 2 leaves the person a
        viewer where they were an admin, in clans that all have another admin. A
        commit that fails after 2 leaves the rows with the sign-in account gone. In
        both, a retry with the access token still valid completes the deletion: the
        adapter treats a provider account that is already gone as done.
        """
        # First, so that nothing below can leave it open across the provider call.
        await self._release_request_session()

        sole = await self._repo.lock_clans_where_sole_admin(user_id)
        if sole:
            raise ConflictError(
                "account.last_admin_transfer_first",
                {"clans": [{"clan_id": str(c.clan_id), "clan_name": c.clan_name} for c in sole]},
            )
        stepped_down = await self._repo.step_down_as_admin(user_id)
        await self._uow.commit()

        try:
            await self._identity.delete_user(str(user_id))
        except Exception:
            await self._undo_step_down(user_id, stepped_down)
            raise

        # Empty unless the gap made the user an admin again and the only one, as when
        # a co-admin promotes them back and then steps down. The lock is the one the
        # first step took, so this reads the admin sets the delete below leaves.
        orphaned = [str(c.clan_id) for c in await self._repo.lock_clans_where_sole_admin(user_id)]
        removed = await self._repo.delete_account_rows(user_id)
        new_value: dict[str, Any] = {
            "profile_removed": removed.profile_removed,
            "clan_ids": [str(c) for c in removed.clan_ids],
        }
        if orphaned:
            new_value["clans_left_without_admin"] = orphaned
            logger.error(
                "account deletion: clans %s have no admin, user %s was the only one "
                "when its rows went",
                orphaned,
                user_id,
            )
        # Ids and counts only. The email and the name are the data being erased, and
        # the audit trail is append-only, so they must not be copied into it.
        track_audit_event(
            self._uow,
            action="account.delete",
            resource_type="user",
            resource_id=user_id,
            actor=ActorInfo(user_id=user_id, role=_ACCOUNT_ACTOR_ROLE),
            clan_id=None,
            new_value=new_value,
        )
        await self._uow.commit()

    async def _undo_step_down(
        self, user_id: uuid.UUID, stepped_down: Sequence[SteppedDownRole]
    ) -> None:
        if not stepped_down:
            return
        try:
            await self._repo.restore_admin_roles(user_id, stepped_down)
            await self._uow.commit()
        except Exception:
            # The caller must see the provider's failure, not this one. Ids only.
            logger.exception(
                "account deletion: user %s stays a viewer on role rows %s, "
                "the admin role could not be restored",
                user_id,
                [str(s.role_id) for s in stepped_down],
            )
