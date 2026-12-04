"""Tenant checks for services that hold asset ids but not the asset table.

All services share the baseline_metadata database, where core-service owns
``public.assets`` (``tenant_id`` is the owning client). These helpers look up
the owner so a restricted user can never read or change another client's
asset data by guessing an id.
"""

from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import text


async def asset_tenant_id(session, asset_id) -> Optional[str]:
    row = (
        await session.execute(text("SELECT tenant_id FROM public.assets WHERE id = CAST(:id AS uuid)"), {"id": str(asset_id)})
    ).first()
    if row is None:
        return None
    return str(row[0]) if row[0] is not None else ""


async def assert_asset_access(session, current_user, asset_id) -> None:
    """404 when the asset does not exist, 403 when it belongs to another client."""
    if current_user.is_unrestricted:
        return
    try:
        owner = await asset_tenant_id(session, asset_id)
    except Exception as exc:  # malformed id
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found.") from exc
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found.")
    if not current_user.client_id or owner != current_user.client_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this asset.")


def assert_client_access(current_user, client_id) -> None:
    if current_user.is_unrestricted:
        return
    if not current_user.client_id or str(client_id) != current_user.client_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this client.")
