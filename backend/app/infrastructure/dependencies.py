"""FastAPI dependency providers — the composition root.

Wires repositories, query ports, Unit of Work, and use-case handlers so that
route handlers receive fully assembled collaborators via ``Depends(…)``.

All imports are module-level (there is no circular dependency: the application
layer depends only on the domain, and nothing imports this module back). Each
provider only *wires* collaborators — no per-function imports. This keeps one
consistent pattern and makes a missing import a load-time ImportError caught by
tests, never a runtime ``NameError`` on the request path.
"""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.auth.account_deletion import AccountDeletionHandler
from app.application.auth.command_handler import AuthCommandHandler
from app.application.auth.fcm import FCMTokenHandler
from app.application.auth.queries import AuthQueryHandler
from app.application.auth.session import AuthSessionService
from app.application.branch.handlers import BranchCommandHandler, BranchQueryHandler
from app.application.change_request.handlers import (
    ChangeRequestCommandHandler,
    ChangeRequestQueryHandler,
)
from app.application.clan.handlers import ClanCommandHandler, ClanQueryHandler
from app.application.document.handlers import DocumentCommandHandler, DocumentQueryHandler
from app.application.document.upload import DocumentUploadHandler
from app.application.event.handlers import EventCommandHandler, EventQueryHandler
from app.application.export.handlers import ExportQueryHandler
from app.application.invitation.handlers import InvitationCommandHandler, InvitationQueryHandler
from app.application.me.handlers import MeQueryHandler
from app.application.person.claim_handlers import ClaimCommandHandler, ClaimQueryHandler
from app.application.person.handlers import PersonCommandHandler, PersonQueryHandler
from app.application.platform_admin.handlers import (
    PlatformAdminCommandHandler,
    PlatformAdminQueryHandler,
)
from app.application.relationship.handlers import (
    MarriageCommandHandler,
    MarriageQueryHandler,
    ParentChildCommandHandler,
    ParentChildQueryHandler,
)
from app.application.tree.handlers import TreeQueryHandler
from app.core.database import get_db, get_system_db
from app.domain.auth.identity_provider import IdentityProvider
from app.domain.relationship.validator import RelationshipDomainValidator
from app.infrastructure.event_dispatcher import create_event_dispatcher
from app.infrastructure.persistence.auth_repository import (
    SqlAlchemyAccountRepository,
    SqlAlchemyAuthQueryPort,
    SqlAlchemyAuthRepository,
    SqlAlchemyFCMTokenRepository,
)
from app.infrastructure.persistence.branch_repository import SqlAlchemyBranchRepository
from app.infrastructure.persistence.change_request_repository import (
    SqlAlchemyChangeRequestRepository,
)
from app.infrastructure.persistence.claim_repository import (
    SqlAlchemyClaimQueryPort,
    SqlAlchemyClaimRepository,
)
from app.infrastructure.persistence.clan_repository import SqlAlchemyClanRepository
from app.infrastructure.persistence.document_repository import SqlAlchemyDocumentRepository
from app.infrastructure.persistence.event_repository import SqlAlchemyEventRepository
from app.infrastructure.persistence.export_query_port import SqlAlchemyExportQueryPort
from app.infrastructure.persistence.invitation_repository import SqlAlchemyInvitationRepository
from app.infrastructure.persistence.me_query_port import SqlAlchemyMeQueryPort
from app.infrastructure.persistence.person_query_port import SqlAlchemyPersonQueryPort
from app.infrastructure.persistence.person_repository import SqlAlchemyPersonRepository
from app.infrastructure.persistence.platform_admin_query_port import (
    SqlAlchemyPlatformAdminQueryPort,
)
from app.infrastructure.persistence.relationship_repository import (
    SqlAlchemyMarriageReadPort,
    SqlAlchemyMarriageRepository,
    SqlAlchemyParentChildReadPort,
    SqlAlchemyParentChildRepository,
    SqlAlchemyRelationshipQueryPort,
)
from app.infrastructure.persistence.tree_repository import SqlAlchemyTreeRepository
from app.infrastructure.storage.supabase_adapter import SupabaseStorageAdapter
from app.infrastructure.supabase_identity_provider import SupabaseIdentityProvider
from app.infrastructure.unit_of_work import SqlAlchemyUnitOfWork
from app.services.clan_export import build_clan_export, to_json_bytes
from app.services.gedcom_export import build_gedcom


def get_unit_of_work(db: AsyncSession = Depends(get_db)) -> SqlAlchemyUnitOfWork:
    """Provide a Unit of Work scoped to the current request."""
    return SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))


def _repo_uow(db: AsyncSession) -> SqlAlchemyUnitOfWork:
    """A UoW wrapping the request session, for repos used in read-only handlers
    (reads go through uow.session; no commit is issued)."""
    return SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))


# ── Person handlers ──────────────────────────────────────────────


def get_person_command_handler(db: AsyncSession = Depends(get_db)) -> PersonCommandHandler:
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    return PersonCommandHandler(SqlAlchemyPersonRepository(uow), uow, SupabaseStorageAdapter())


def get_person_query_handler(db: AsyncSession = Depends(get_db)) -> PersonQueryHandler:
    repo = SqlAlchemyPersonRepository(_repo_uow(db))
    return PersonQueryHandler(repo, SqlAlchemyPersonQueryPort(db))


# ── Change-request handlers ─────────────────────────────────────
#
# Both repositories are built on the SAME UoW (and therefore the same request
# session), which is what lets approval apply the person edit and flip the request's
# status in one transaction with one event dispatch (ADR-037).


def get_change_request_command_handler(
    db: AsyncSession = Depends(get_db),
) -> ChangeRequestCommandHandler:
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    return ChangeRequestCommandHandler(
        SqlAlchemyChangeRequestRepository(uow),
        SqlAlchemyPersonRepository(uow),
        uow,
    )


def get_change_request_query_handler(
    db: AsyncSession = Depends(get_db),
) -> ChangeRequestQueryHandler:
    return ChangeRequestQueryHandler(SqlAlchemyChangeRequestRepository(_repo_uow(db)))


# ── Claim handlers ──────────────────────────────────────────────


# Identity claims are a CROSS-CLAN flow (a claimant resolves a person by global id and is
# not yet a member of that person's clan), so they run on the privileged system session —
# they bypass persons-RLS (Phase 4) and write only non-RLS tables (identity_claims,
# user_clan_roles, user_profiles, audit_logs). See ADR-008 / the persons-RLS design.
def get_claim_command_handler(db: AsyncSession = Depends(get_system_db)) -> ClaimCommandHandler:
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    return ClaimCommandHandler(SqlAlchemyClaimRepository(db), uow)


def get_claim_query_handler(db: AsyncSession = Depends(get_system_db)) -> ClaimQueryHandler:
    return ClaimQueryHandler(SqlAlchemyClaimQueryPort(db))


# ── Me handlers ─────────────────────────────────────────────────


def get_me_query_handler(db: AsyncSession = Depends(get_db)) -> MeQueryHandler:
    return MeQueryHandler(SqlAlchemyMeQueryPort(db))


# ── Platform Admin handlers ──────────────────────────────────────


# Platform-admin is a CROSS-CLAN super-admin flow (metrics count persons across all clans,
# the audit log spans clans) → system session, bypassing RLS. It writes only non-RLS
# tables (clans, audit_logs). See ADR-008 / the persons-RLS design.
def get_platform_admin_command_handler(
    db: AsyncSession = Depends(get_system_db),
) -> PlatformAdminCommandHandler:
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    return PlatformAdminCommandHandler(SqlAlchemyClanRepository(db), uow)


def get_platform_admin_query_handler(
    db: AsyncSession = Depends(get_system_db),
) -> PlatformAdminQueryHandler:
    return PlatformAdminQueryHandler(SqlAlchemyPlatformAdminQueryPort(db))


# ── Auth handlers ───────────────────────────────────────────────


def get_identity_provider() -> IdentityProvider:
    """Provide the external identity provider behind its domain port.

    A dedicated provider (rather than constructing the adapter inline in each
    auth provider) so tests can substitute a stub via
    ``app.dependency_overrides[get_identity_provider]`` without rebuilding the
    handlers they exercise."""
    return SupabaseIdentityProvider()


def get_account_deletion_handler(
    db: AsyncSession = Depends(get_system_db),
    request_db: AsyncSession = Depends(get_db),
    identity: IdentityProvider = Depends(get_identity_provider),
) -> AccountDeletionHandler:
    """``DELETE /auth/me`` (ADR-079), on the privileged session.

    The request names no clan, and the account spans every clan it belongs to.
    ``user_clan_roles``' UPDATE and DELETE policies are clan-keyed (ADR-050), so under
    the request role with no ``app.clan_id`` the last-admin lock would see no row and
    the role delete would remove none. Every statement the repository runs keys on the
    JWT ``sub``, so the account itself is the scope, as the token is for invitation
    accept (ADR-048).

    ``request_db`` is the session ``get_current_user`` read ``is_active`` on, which
    left a transaction open there. The handler rolls it back first, so neither
    session holds a connection through the provider call (ADR-028)."""
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    return AccountDeletionHandler(
        SqlAlchemyAccountRepository(db), uow, identity, request_db.rollback
    )


def get_auth_command_handler(
    db: AsyncSession = Depends(get_db),
    identity: IdentityProvider = Depends(get_identity_provider),
) -> AuthCommandHandler:
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    return AuthCommandHandler(
        SqlAlchemyAuthRepository(db),
        uow,
        identity,
        SqlAlchemyAuthQueryPort(db),
    )


def get_auth_query_handler(db: AsyncSession = Depends(get_db)) -> AuthQueryHandler:
    return AuthQueryHandler(SqlAlchemyAuthQueryPort(db))


def get_fcm_token_handler(db: AsyncSession = Depends(get_db)) -> FCMTokenHandler:
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    return FCMTokenHandler(SqlAlchemyFCMTokenRepository(db), uow)


def get_auth_session_service(
    identity: IdentityProvider = Depends(get_identity_provider),
) -> AuthSessionService:
    return AuthSessionService(identity)


# ── Relationship handlers ───────────────────────────────────────


def _build_relationship_validator(db: AsyncSession) -> RelationshipDomainValidator:
    return RelationshipDomainValidator(SqlAlchemyRelationshipQueryPort(db))


def get_marriage_command_handler(db: AsyncSession = Depends(get_db)) -> MarriageCommandHandler:
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    repo = SqlAlchemyMarriageRepository(uow)
    return MarriageCommandHandler(repo, uow, _build_relationship_validator(db))


def get_parent_child_command_handler(
    db: AsyncSession = Depends(get_db),
) -> ParentChildCommandHandler:
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    repo = SqlAlchemyParentChildRepository(uow)
    return ParentChildCommandHandler(repo, uow, _build_relationship_validator(db))


# The two query handlers take a read port, not the repository the command
# handlers take. A read hides an edge whose endpoint person is soft-deleted; the
# repository must not, or update and delete could no longer reach that edge
# (ADR-051 § 8). The read ports need no Unit of Work — they write
# nothing.
def get_marriage_query_handler(db: AsyncSession = Depends(get_db)) -> MarriageQueryHandler:
    return MarriageQueryHandler(SqlAlchemyMarriageReadPort(db))


def get_parent_child_query_handler(
    db: AsyncSession = Depends(get_db),
) -> ParentChildQueryHandler:
    return ParentChildQueryHandler(SqlAlchemyParentChildReadPort(db))


# ── Clan handlers ────────────────────────────────────────────────


def get_clan_command_handler(db: AsyncSession = Depends(get_db)) -> ClanCommandHandler:
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    return ClanCommandHandler(SqlAlchemyClanRepository(db), uow)


def get_clan_query_handler(db: AsyncSession = Depends(get_db)) -> ClanQueryHandler:
    return ClanQueryHandler(SqlAlchemyClanRepository(db))


# ── Tree handlers ───────────────────────────────────────────────


def get_tree_query_handler(db: AsyncSession = Depends(get_db)) -> TreeQueryHandler:
    return TreeQueryHandler(SqlAlchemyTreeRepository(db))


# ── Branch handlers ─────────────────────────────────────────────


def get_branch_command_handler(db: AsyncSession = Depends(get_db)) -> BranchCommandHandler:
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    return BranchCommandHandler(SqlAlchemyBranchRepository(uow), uow)


def get_branch_query_handler(db: AsyncSession = Depends(get_db)) -> BranchQueryHandler:
    return BranchQueryHandler(SqlAlchemyBranchRepository(_repo_uow(db)))


# ── Document handlers ───────────────────────────────────────────


def get_document_command_handler(db: AsyncSession = Depends(get_db)) -> DocumentCommandHandler:
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    # The person repository shares the same UoW/session, so set-avatar's document
    # flags and its persons.avatar_url write commit as one transaction (ADR-036).
    return DocumentCommandHandler(
        SqlAlchemyDocumentRepository(uow),
        SupabaseStorageAdapter(),
        uow,
        SqlAlchemyPersonRepository(uow),
    )


def get_document_query_handler(db: AsyncSession = Depends(get_db)) -> DocumentQueryHandler:
    repo = SqlAlchemyDocumentRepository(_repo_uow(db))
    return DocumentQueryHandler(repo, SupabaseStorageAdapter())


def get_document_upload_handler(db: AsyncSession = Depends(get_db)) -> DocumentUploadHandler:
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    return DocumentUploadHandler(SqlAlchemyDocumentRepository(uow), SupabaseStorageAdapter(), uow)


# ── Event handlers ──────────────────────────────────────────────


def get_event_command_handler(db: AsyncSession = Depends(get_db)) -> EventCommandHandler:
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    return EventCommandHandler(SqlAlchemyEventRepository(uow), uow)


def get_event_query_handler(db: AsyncSession = Depends(get_db)) -> EventQueryHandler:
    return EventQueryHandler(SqlAlchemyEventRepository(_repo_uow(db)))


# ── Export handlers ─────────────────────────────────────────────
#
# ExportQueryHandler cannot import app.services.clan_export/gedcom_export
# directly (the "application must not import core/services" import-linter
# ratchet forbids it) — the composition root injects the pure
# build_clan_export/to_json_bytes/build_gedcom callables here instead,
# keeping the handler DIP-compliant.


def get_export_query_handler(db: AsyncSession = Depends(get_db)) -> ExportQueryHandler:
    return ExportQueryHandler(
        SqlAlchemyExportQueryPort(db),
        SupabaseStorageAdapter(),
        build_clan_export,
        to_json_bytes,
        build_gedcom,
    )


# ── Invitation handlers ─────────────────────────────────────────


def get_invitation_command_handler(
    db: AsyncSession = Depends(get_db),
) -> InvitationCommandHandler:
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    return InvitationCommandHandler(SqlAlchemyInvitationRepository(db), uow)


def get_invitation_query_handler(db: AsyncSession = Depends(get_db)) -> InvitationQueryHandler:
    return InvitationQueryHandler(SqlAlchemyInvitationRepository(db))


# Accepting an invitation is a CROSS-CLAN flow, exactly like an identity claim: the invitee
# is not a member of the clan yet, so ``POST /invitations/{token}/accept``
# (``app/api/v1/invitations.py:95-108``) cannot declare ``get_current_clan_id`` and the RLS
# GUC is therefore unset for the whole request. The token IS the authorization
# (``invitation_repository.get_by_token`` has no ``clan_id`` predicate on purpose), so this
# ONE route runs on the privileged system session while create/list/revoke stay on ``get_db``
# and keep the seam. ADR-048 is the decision and the reason; migration 032 relies on it.
#
# Do NOT re-point this at ``get_db``: under the ``clan_invitations`` policy every accept would
# answer ``invitation.not_found``. ``tests/integration/test_invitation_accept_no_clan_context.py``
# pins both halves of that.
def get_invitation_accept_handler(
    db: AsyncSession = Depends(get_system_db),
) -> InvitationCommandHandler:
    uow = SqlAlchemyUnitOfWork(db, create_event_dispatcher(db))
    return InvitationCommandHandler(SqlAlchemyInvitationRepository(db), uow)
