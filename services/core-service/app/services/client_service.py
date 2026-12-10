"""Business logic for Client, BusinessUnit, and SystemGroup operations."""

from __future__ import annotations

from typing import Optional

from datetime import datetime, timezone

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.schemas.client import (
    BusinessUnitCreate,
    BusinessUnitUpdate,
    ClientCreate,
    ClientHierarchyResponse,
    ClientUpdate,
    SystemGroupCreate,
    SystemGroupUpdate,
)

from app.models.client import BusinessUnit, Client, SystemGroup
from services.shared.utils.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)
from services.shared.utils.pagination import PaginatedResponse, PaginationParams


# ---------------------------------------------------------------------------
# Client service
# ---------------------------------------------------------------------------
CLIENT_STATUSES = ("active", "deactivated", "all")


async def list_clients(
    session: AsyncSession,
    pagination: PaginationParams,
    tenant_id: Optional[str] = None,
    include_inactive: bool = False,
    status: Optional[str] = None,
) -> PaginatedResponse[Client]:
    """Return a paginated list of clients, optionally tenant-scoped.

    ``status`` is active (the default), deactivated or all. Deactivated
    clients are in their retention period and only appear when asked for.
    """
    status = status or ("all" if include_inactive else "active")
    stmt = select(Client).order_by(Client.name)
    count_stmt = select(func.count()).select_from(Client)
    conditions = []
    if status == "active":
        conditions.append(Client.is_active.is_(True))
    elif status == "deactivated":
        conditions.append(Client.is_active.is_(False))
    if tenant_id:
        conditions.append(Client.id == tenant_id)
    if conditions:
        stmt = stmt.where(*conditions)
        count_stmt = count_stmt.where(*conditions)

    total_result = await session.execute(count_stmt)
    total = total_result.scalar() or 0

    stmt = stmt.offset(pagination.offset).limit(pagination.page_size)
    result = await session.execute(stmt)
    items = result.scalars().all()

    return PaginatedResponse(
        items=list(items),
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
        pages=(total + pagination.page_size - 1)
    )


async def get_client_by_id(session: AsyncSession, client_id: str) -> Client:
    """Fetch a single client by UUID."""
    result = await session.execute(select(Client).where(Client.id == client_id))
    client = result.scalar_one_or_none()
    if client is None:
        raise NotFoundError(resource="Client", identifier=client_id)
    return client


async def get_client_with_hierarchy(
    session: AsyncSession, client_id: str
) -> ClientHierarchyResponse:
    """Fetch a client along with BU / SG / Asset counts."""
    stmt = (
        select(Client)
        .where(Client.id == client_id)
        .options(
            selectinload(Client.business_units).selectinload(
                BusinessUnit.system_groups
            ),
        )
    )
    result = await session.execute(stmt)
    client = result.unique().scalar_one_or_none()
    if client is None:
        raise NotFoundError(resource="Client", identifier=client_id)

    bu_count = len(client.business_units)
    sg_count = sum(len(bu.system_groups) for bu in client.business_units)

    # Count assets via system_groups -> assets relationship
    asset_count = 0
    for bu in client.business_units:
        for sg in bu.system_groups:
            asset_count += len(sg.assets) if sg.assets else 0

    return ClientHierarchyResponse(
        id=str(client.id),
        name=client.name,
        industry=client.industry,
        contact_name=client.contact_name,
        contact_email=client.contact_email,
        contact_phone=client.contact_phone,
        whatsapp_number=client.whatsapp_number,
        zoho_account_id=client.zoho_account_id,
        crm_synced_at=client.crm_synced_at,
        address=client.address,
        is_active=client.is_active,
        deactivated_at=client.deactivated_at,
        deactivated_by=client.deactivated_by,
        purge_after=client.purge_after,
        created_at=client.created_at,
        updated_at=client.updated_at,
        business_unit_count=bu_count,
        system_group_count=sg_count,
        asset_count=asset_count,
    )


async def create_client(
    session: AsyncSession, data: ClientCreate
) -> Client:
    """Create a new client after checking for duplicate names."""
    existing = await session.execute(
        select(Client).where(Client.name == data.name)
    )
    if existing.scalar_one_or_none():
        raise ConflictError(
            resource="Client", reason=f"Name '{data.name}' already exists"
        )

    client = Client(**data.model_dump(exclude_unset=True))
    session.add(client)
    await session.commit()
    await session.refresh(client)
    return client


async def update_client(
    session: AsyncSession, client_id: str, data: ClientUpdate
) -> Client:
    """Update a client's fields."""
    client = await get_client_by_id(session, client_id)
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(client, field, value)
    await session.commit()
    await session.refresh(client)
    return client


async def deactivate_client(session: AsyncSession, client_id: str, actor_id: Optional[str],
                            now: Optional[datetime] = None) -> tuple[Client, dict]:
    """Start the retention period. The caller commits (after Redis is updated).

    Revokes the client's collection enrolment tokens and agent credentials
    and returns the ids of the client's users so their sessions can be ended.
    """
    from services.shared import client_retention

    client = await get_client_by_id(session, client_id)
    if not client.is_active:
        raise ConflictError("This client is already deactivated.")
    now = now or datetime.now(timezone.utc)
    client.is_active = False
    client.deactivated_at = now
    client.deactivated_by = actor_id
    client.purge_after = client_retention.purge_after(now)
    params = {"cid": str(client_id), "now": now}
    tokens = await session.execute(text(
        "UPDATE enrolment_tokens SET revoked_at = :now"
        " WHERE client_id = CAST(:cid AS uuid) AND revoked_at IS NULL"), params)
    agents = await session.execute(text(
        "UPDATE asset_agents SET revoked_at = :now"
        " WHERE client_id = CAST(:cid AS uuid) AND revoked_at IS NULL"), params)
    users: list = []
    # users belongs to auth-service; it is absent only in core's own tests.
    if (await session.execute(text("SELECT to_regclass('public.users')"))).scalar():
        users = (await session.execute(text(
            "SELECT id::text FROM users WHERE client_id = CAST(:cid AS uuid)"), params)).scalars().all()
    return client, {"enrolment_tokens_revoked": tokens.rowcount or 0,
                    "agents_revoked": agents.rowcount or 0, "user_ids": list(users)}


async def restore_client(session: AsyncSession, client_id: str,
                         now: Optional[datetime] = None) -> Client:
    """End the retention period early. The caller commits."""
    client = await get_client_by_id(session, client_id)
    if client.is_active:
        raise ConflictError("This client is not deactivated.")
    now = now or datetime.now(timezone.utc)
    if client.purge_after is not None and client.purge_after <= now:
        raise ConflictError("The retention period has ended and this client is being deleted.")
    client.is_active = True
    client.deactivated_at = None
    client.deactivated_by = None
    client.purge_after = None
    return client


async def ensure_client_writable(session: AsyncSession, client_id: str) -> None:
    """Deactivated clients are read-only until restored."""
    active = (await session.execute(
        select(Client.is_active).where(Client.id == client_id))).scalar_one_or_none()
    if active is False:
        raise ConflictError("This client is deactivated. Restore it to make changes.")


# ---------------------------------------------------------------------------
# BusinessUnit service
# ---------------------------------------------------------------------------
async def list_business_units(
    session: AsyncSession,
    client_id: str,
    pagination: PaginationParams,
) -> PaginatedResponse[BusinessUnit]:
    """List business units for a specific client."""
    await get_client_by_id(session, client_id)  # validate client exists

    stmt = (
        select(BusinessUnit)
        .where(BusinessUnit.client_id == client_id)
        .order_by(BusinessUnit.name)
    )
    count_stmt = (
        select(func.count())
        .select_from(BusinessUnit)
        .where(BusinessUnit.client_id == client_id)
    )

    total_result = await session.execute(count_stmt)
    total = total_result.scalar() or 0

    stmt = stmt.offset(pagination.offset).limit(pagination.page_size)
    result = await session.execute(stmt)
    items = result.scalars().all()

    return PaginatedResponse(
        items=list(items),
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
        pages=(total + pagination.page_size - 1)
    )


async def create_business_unit(
    session: AsyncSession, client_id: str, data: BusinessUnitCreate
) -> BusinessUnit:
    """Create a business unit under a client."""
    await get_client_by_id(session, client_id)
    bu = BusinessUnit(client_id=client_id, **data.model_dump(exclude_unset=True))
    session.add(bu)
    await session.commit()
    await session.refresh(bu)
    return bu


# ---------------------------------------------------------------------------
# SystemGroup service
# ---------------------------------------------------------------------------
async def list_system_groups(
    session: AsyncSession,
    client_id: str,
    pagination: PaginationParams,
) -> PaginatedResponse[SystemGroup]:
    """List all system groups that belong to business units of a given client."""
    await get_client_by_id(session, client_id)

    # Join BusinessUnit to filter by client_id
    stmt = (
        select(SystemGroup)
        .join(BusinessUnit, SystemGroup.business_unit_id == BusinessUnit.id)
        .where(BusinessUnit.client_id == client_id)
        .order_by(SystemGroup.name)
    )
    count_stmt = (
        select(func.count())
        .select_from(SystemGroup)
        .join(BusinessUnit, SystemGroup.business_unit_id == BusinessUnit.id)
        .where(BusinessUnit.client_id == client_id)
    )

    total_result = await session.execute(count_stmt)
    total = total_result.scalar() or 0

    stmt = stmt.offset(pagination.offset).limit(pagination.page_size)
    result = await session.execute(stmt)
    items = result.scalars().all()

    return PaginatedResponse(
        items=list(items),
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
        pages=(total + pagination.page_size - 1)
    )


async def create_system_group(
    session: AsyncSession,
    client_id: str,
    data: SystemGroupCreate,
) -> SystemGroup:
    """Create a system group (requires a business_unit_id)."""
    await get_client_by_id(session, client_id)

    # Validate the BU exists and belongs to the client
    bu_result = await session.execute(
        select(BusinessUnit).where(
            BusinessUnit.id == data.business_unit_id,
            BusinessUnit.client_id == client_id,
        )
    )
    bu = bu_result.scalar_one_or_none()
    if bu is None:
        raise ValidationError(
            detail=f"Business unit '{data.business_unit_id}' not found for this client"
        )

    sg = SystemGroup(**data.model_dump(exclude_unset=True))
    session.add(sg)
    await session.commit()
    await session.refresh(sg)
    return sg


# ---------------------------------------------------------------------------
# Business unit service
# ---------------------------------------------------------------------------

async def update_business_unit(
        session: AsyncSession, bu_id: str, data: BusinessUnitUpdate
) -> BusinessUnit:
    """Update a business unit's fields."""
    result = await session.execute(
        select(BusinessUnit).where(BusinessUnit.id == bu_id)
    )
    bu = result.scalar_one_or_none()
    if bu is None:
        raise NotFoundError(resource="BusinessUnit", identifier=bu_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(bu, field, value)
    await session.commit()
    await session.refresh(bu)
    return bu


async def delete_business_unit(session: AsyncSession, bu_id: str) -> None:
    """Hard-delete a business unit (cascades to system groups and assets)."""
    result = await session.execute(
        select(BusinessUnit).where(BusinessUnit.id == bu_id)
    )
    bu = result.scalar_one_or_none()
    if bu is None:
        raise NotFoundError(resource="BusinessUnit", identifier=bu_id)
    await session.delete(bu)
    await session.commit()


async def update_system_group(
        session: AsyncSession, sg_id: str, data: SystemGroupUpdate
) -> SystemGroup:
    """Update a system group's fields."""
    result = await session.execute(
        select(SystemGroup).where(SystemGroup.id == sg_id)
    )
    sg = result.scalar_one_or_none()
    if sg is None:
        raise NotFoundError(resource="SystemGroup", identifier=sg_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(sg, field, value)
    await session.commit()
    await session.refresh(sg)
    return sg


async def delete_system_group(session: AsyncSession, sg_id: str) -> None:
    """Hard-delete a system group (cascades to assets)."""
    result = await session.execute(
        select(SystemGroup).where(SystemGroup.id == sg_id)
    )
    sg = result.scalar_one_or_none()
    if sg is None:
        raise NotFoundError(resource="SystemGroup", identifier=sg_id)
    await session.delete(sg)
    await session.commit()