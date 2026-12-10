"""Business logic for Asset CRUD, filtering, and bulk operations."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.asset import Asset
from app.schemas.asset import (
    AssetCreate,
    AssetListFilters,
    AssetUpdate,
    BulkOperationRequest,
)
from services.shared.utils.exceptions import ConflictError, NotFoundError
from services.shared.utils.pagination import PaginatedResponse, PaginationParams


async def list_assets(
    session: AsyncSession,
    pagination: PaginationParams,
    filters: Optional[AssetListFilters] = None,
    exclude_deactivated_clients: bool = False,
) -> PaginatedResponse[Asset]:
    """Return a paginated, filterable list of assets."""
    stmt = select(Asset).order_by(Asset.hostname)
    count_stmt = select(func.count()).select_from(Asset)
    if exclude_deactivated_clients:
        from app.models.client import Client

        hidden = Asset.tenant_id.not_in(select(Client.id).where(Client.is_active.is_(False)))
        stmt = stmt.where(hidden)
        count_stmt = count_stmt.where(hidden)

    if filters:
        conditions = []
        if filters.system_group_id:
            conditions.append(Asset.system_group_id == filters.system_group_id)
        if filters.system_group_id:
            conditions.append(Asset.system_group_id == filters.system_group_id)
        if filters.client_id:
            conditions.append(Asset.tenant_id == filters.client_id)
        if filters.status:
            conditions.append(Asset.status == filters.status)
        if filters.system_type:
            conditions.append(Asset.system_type == filters.system_type)
        if filters.os_version:
            conditions.append(Asset.os_version.ilike(f"%{filters.os_version}%"))
        if filters.health_score_min is not None:
            conditions.append(Asset.health_score >= filters.health_score_min)
        if filters.health_score_max is not None:
            conditions.append(Asset.health_score <= filters.health_score_max)
        if filters.search:
            like = f"%{filters.search}%"
            conditions.append(
                or_(Asset.hostname.ilike(like), Asset.machine_id.ilike(like))
            )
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


async def get_asset_by_id(
    session: AsyncSession, asset_id: str
) -> Asset:
    """Fetch a single asset by UUID."""
    result = await session.execute(
        select(Asset)
        .where(Asset.id == asset_id)
        .options(selectinload(Asset.system_group))
    )
    asset = result.unique().scalar_one_or_none()
    if asset is None:
        raise NotFoundError(resource="Asset", identifier=asset_id)
    return asset


async def create_asset(session: AsyncSession, data: AssetCreate) -> Asset:
    """Create a new asset after checking hostname uniqueness."""
    existing = await session.execute(
        select(Asset).where(Asset.hostname == data.hostname)
    )
    if existing.scalar_one_or_none():
        raise ConflictError(
            resource="Asset", reason=f"Hostname '{data.hostname}' already exists"
        )

    asset = Asset(**data.model_dump(exclude_unset=True))
    session.add(asset)
    await session.commit()
    await session.refresh(asset)
    return asset


async def update_asset(
    session: AsyncSession, asset_id: str, data: AssetUpdate
) -> Asset:
    """Update an asset's fields."""
    asset = await get_asset_by_id(session, asset_id)
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(asset, field, value)
    await session.commit()
    await session.refresh(asset)
    return asset


async def delete_asset(session: AsyncSession, asset_id: str) -> None:
    """Hard-delete an asset."""
    asset = await get_asset_by_id(session, asset_id)
    await session.delete(asset)
    await session.commit()


async def bulk_operation(
    session: AsyncSession, request: BulkOperationRequest
) -> dict:
    """Execute a bulk update or delete on assets."""
    stmt = select(Asset).where(Asset.id.in_(request.asset_ids))
    result = await session.execute(stmt)
    assets = result.scalars().all()

    matched_ids = {str(a.id) for a in assets}
    not_found = set(request.asset_ids) - matched_ids

    if request.operation == "update_status":
        for asset in assets:
            asset.status = request.status  # type: ignore[assignment]
        await session.commit()
        return {
            "operation": "update_status",
            "status": request.status.value if request.status else None,
            "matched": len(matched_ids),
            "not_found": sorted(not_found),
        }

    if request.operation == "delete":
        for asset in assets:
            await session.delete(asset)
        await session.commit()
        return {
            "operation": "delete",
            "matched": len(matched_ids),
            "not_found": sorted(not_found),
        }

    return {"operation": request.operation, "matched": 0}
