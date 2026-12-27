"""Repository protocols and read models for the Auth bounded context."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from app.domain.auth.platform_role import PlatformRole


@dataclass(frozen=True)
class AuthProfileView:
    """Flattened profile + membership + clan read model.

    Replaces the raw SQLAlchemy ``Row`` that used to cross this seam — handlers
    consume typed fields instead of ``row.<MappedClassName>`` attribute access
    (which silently depends on ORM class names and broke at runtime).
    ``clan_id``/``clan_name``/``role`` are None when the user has no membership.
    """

    person_id: uuid.UUID | None = None
    clan_id: uuid.UUID | None = None
    clan_name: str | None = None
    role: str | None = None
    is_approved: bool = False
    platform_role: PlatformRole = "user"


class AuthRepository(Protocol):
    """Abstract persistence contract for Auth write operations."""

    async def get_clan_by_slug(self, slug: str) -> Any | None:
        """Get clan by slug."""
        ...

    async def get_clan_by_id(self, clan_id: uuid.UUID) -> Any | None:
        """Get clan by ID."""
        ...

    async def get_user_role(self, user_id: uuid.UUID, clan_id: uuid.UUID) -> Any | None:
        """Get an existing membership for a user in a clan."""
        ...

    async def create_clan(self, *, name: str, slug: str) -> uuid.UUID:
        """Create a clan and return its id.

        Builds the ORM row inside the adapter so the application layer never imports
        ``app.models`` (CQRS write side goes through domain + ports)."""
        ...

    def add_membership(
        self,
        *,
        clan_id: uuid.UUID,
        user_id: uuid.UUID,
        role: str,
        is_approved: bool,
        approved_by: uuid.UUID | None = None,
        approved_at: datetime | None = None,
    ) -> None:
        """Stage a user_clan_roles row (approved admin on create, pending viewer on join)."""
        ...

    async def ensure_profile(
        self, user_id: uuid.UUID, email: str, display_name: str | None
    ) -> None:
        """Idempotently ensure a user_profiles row exists for this user."""
        ...


class AuthQueryPort(Protocol):
    """Abstract persistence contract for Auth read operations."""

    async def get_profile(self, user_id: uuid.UUID) -> AuthProfileView | None:
        """Get approved profile for a user ID."""
        ...

    async def get_login_profile(self, user_id: uuid.UUID) -> AuthProfileView | None:
        """Login profile (profile + membership + clan, *including* pending roles).

        Lives on the query port, not the write repository: it is a projection
        read — the CQRS rule here is that command handlers load aggregates via
        repositories but read projections via query ports."""
        ...

    async def has_pending_membership(self, user_id: uuid.UUID) -> bool:
        """Whether the user has any pending clan membership."""
        ...

    async def is_account_active(self, user_id: uuid.UUID) -> bool | None:
        """``user_profiles.is_active`` for this user; ``None`` when no profile row exists."""
        ...


@dataclass(frozen=True)
class SoleAdminClan:
    """A clan in which the user is the only approved admin — the clan that would be
    left with nobody to run it if the account were deleted (ADR-079)."""

    clan_id: uuid.UUID
    clan_name: str


@dataclass(frozen=True)
class SteppedDownRole:
    """A role row ``step_down_as_admin`` changed, with the ``updated_at`` that write
    gave it. ``restore_admin_roles`` matches the pair, so a row anybody has written
    since, even back to the same role, is left as they wrote it (ADR-079)."""

    role_id: uuid.UUID
    written_at: datetime


@dataclass(frozen=True)
class DeletedAccountRows:
    """What deleting an account's rows removed. Counts and clan ids only: none of it
    is personal data, so it may go into the audit row."""

    profile_removed: bool
    clan_ids: tuple[uuid.UUID, ...]


class AccountRepository(Protocol):
    """Persistence for deleting a user's own account (ADR-079).

    Every method keys on the account's own id, the JWT ``sub``, and nothing the
    caller supplies: the account is the whole scope, which is why it runs with no
    clan selected."""

    async def lock_clans_where_sole_admin(self, user_id: uuid.UUID) -> list[SoleAdminClan]:
        """The clans where this user is the only approved admin.

        Locks every approved-admin row of every clan the user administers, in one
        deterministic order, so two admins of one clan deleting their accounts at
        once serialize: the second re-reads after the first commits and is refused."""
        ...

    async def step_down_as_admin(self, user_id: uuid.UUID) -> tuple[SteppedDownRole, ...]:
        """Make the user a viewer wherever they are an approved admin, and return the
        role rows changed.

        Runs under ``lock_clans_where_sole_admin``'s lock and is committed before the
        provider call. From then on every count of a clan's admins leaves this user
        out, so a co-admin who leaves in the meantime is the last one and is refused,
        with no lock held while the provider answers (ADR-028)."""
        ...

    async def restore_admin_roles(
        self, user_id: uuid.UUID, stepped_down: Sequence[SteppedDownRole]
    ) -> None:
        """Undo ``step_down_as_admin`` after the provider call failed. A row somebody
        else wrote in the meantime keeps what they gave it, a viewer role included."""
        ...

    async def delete_account_rows(self, user_id: uuid.UUID) -> DeletedAccountRows:
        """Delete the user's clan roles (approved and pending), push tokens and
        profile row, and leave a tombstone row under the same id. Identity claims go
        with the profile by foreign-key cascade. Persons in the tree, including one
        linked to this account, are clan data and stay.

        The tombstone holds no email, no name and no person link, and is inactive, so
        a still-unexpired access token is refused at the gate instead of being given
        a fresh profile."""
        ...


class FCMTokenRepository(Protocol):
    """Abstract persistence contract for FCM push token operations."""

    async def register_token(self, user_id: str, token: str, device_platform: str) -> None:
        """Register or update a push token."""
        ...

    async def remove_token(self, user_id: str, token: str) -> None:
        """Remove a push token."""
        ...
