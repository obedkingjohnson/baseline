"""Licensee workspace: branding, grades, rulebooks, report templates, notifications."""
from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings as app_settings
from app.database import get_db
from services.shared.assessment.config import default_settings_payload
from services.shared.auth_deps import make_auth_dependencies
from services.shared.organisation import (
    default_report_template,
    loads_document,
    normalise_custom_fields,
    normalise_grades,
    normalise_notifications,
    normalise_onboarding,
    normalise_report_template,
    normalise_workspace,
    public_workspace,
    render_report_preview,
    yaml_dumps,
)
from services.shared.parsers import list_platforms

router = APIRouter(prefix="/settings", tags=["workspace"])
_current, _require, _, _ = make_auth_dependencies(app_settings)
_admin = _require("PLATFORM_ADMIN")
_writer = _require("PLATFORM_ADMIN", "CLIENT_ADMIN")

_WORKSPACE = "workspace"
_GRADES = "grade_palette"
_NOTIFICATIONS = "notification_templates"
_ONBOARDING = "onboarding"
_FIELDS = "custom_field_definitions"


async def _read_setting(session: AsyncSession, key: str) -> Any:
    try:
        raw = (await session.execute(
            text("SELECT value FROM system_settings WHERE key = :key"), {"key": key}
        )).scalar_one_or_none()
    except Exception:
        await session.rollback()
        return None
    if raw is None:
        return None
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None


async def _write_setting(session: AsyncSession, key: str, value: Any) -> None:
    await session.execute(
        text("INSERT INTO system_settings (key, value) VALUES (:key, :value) "
             "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"),
        {"key": key, "value": json.dumps(value)},
    )
    await session.commit()


def _client_scope(user, client_id: str | None) -> str | None:
    if getattr(user, "is_unrestricted", False) or getattr(user, "role", "") == "PLATFORM_ADMIN":
        return client_id or None
    own = getattr(user, "client_id", None)
    if client_id and str(client_id) != str(own):
        raise HTTPException(status_code=403, detail="You do not have access to this client.")
    return str(own) if own else None


@router.get("/workspace/public", summary="Branding the login page can show")
async def read_public_workspace(session: AsyncSession = Depends(get_db)):
    return public_workspace(await _read_setting(session, _WORKSPACE))


@router.get("/workspace", summary="Licensee organisation and branding")
async def read_workspace(session: AsyncSession = Depends(get_db), _user=Depends(_admin)):
    return normalise_workspace(await _read_setting(session, _WORKSPACE))


@router.put("/workspace", summary="Save licensee organisation and branding")
async def write_workspace(payload: dict, session: AsyncSession = Depends(get_db), _user=Depends(_admin)):
    try:
        saved = normalise_workspace({**normalise_workspace(await _read_setting(session, _WORKSPACE)), **(payload or {})})
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await _write_setting(session, _WORKSPACE, saved)
    return saved


@router.get("/grades", summary="Grade names and colours")
async def read_grades(session: AsyncSession = Depends(get_db), _user=Depends(_current)):
    return {"items": normalise_grades(await _read_setting(session, _GRADES))}


@router.put("/grades", summary="Save grade names and colours")
async def write_grades(payload: dict, session: AsyncSession = Depends(get_db), _user=Depends(_admin)):
    saved = normalise_grades((payload or {}).get("items"))
    await _write_setting(session, _GRADES, saved)
    return {"items": saved}


@router.get("/parsers", summary="Capture parsers registered on this install")
async def read_parsers(_user=Depends(_current)):
    return {"items": list_platforms()}


def _rulebook_row(row: Any) -> dict:
    definition = row["definition"]
    if isinstance(definition, str):
        definition = json.loads(definition)
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "platform_default": bool(row["platform_default"]),
        "client_id": str(row["client_id"]) if row["client_id"] else None,
        "definition": definition or default_settings_payload(),
    }


@router.get("/rulebooks", summary="Rulebooks, including the platform default")
async def list_rulebooks(session: AsyncSession = Depends(get_db), user=Depends(_current)):
    rows = (await session.execute(text(
        "SELECT id, name, platform_default, client_id, definition FROM rulebooks ORDER BY platform_default DESC, name"
    ))).mappings().all()
    items = [_rulebook_row(row) for row in rows]
    if not any(item["platform_default"] for item in items):
        items.insert(0, {
            "id": None, "name": "Platform default", "platform_default": True, "client_id": None,
            "definition": default_settings_payload(),
        })
    return {"items": items}


@router.post("/rulebooks", status_code=201, summary="Create a rulebook")
async def create_rulebook(payload: dict, session: AsyncSession = Depends(get_db), user=Depends(_writer)):
    name = str((payload or {}).get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail="A rulebook needs a name.")
    client_id = _client_scope(user, (payload or {}).get("client_id"))
    definition = (payload or {}).get("definition") or default_settings_payload()
    row_id = str(uuid.uuid4())
    await session.execute(text(
        "INSERT INTO rulebooks (id, name, platform_default, client_id, definition) "
        "VALUES (:id, :name, false, :client_id, CAST(:definition AS JSONB))"
    ), {"id": row_id, "name": name[:200], "client_id": client_id, "definition": json.dumps(definition)})
    await session.commit()
    return {"id": row_id, "name": name[:200], "platform_default": False, "client_id": client_id, "definition": definition}


@router.put("/rulebooks/{rulebook_id}", summary="Update a rulebook")
async def update_rulebook(rulebook_id: str, payload: dict, session: AsyncSession = Depends(get_db), user=Depends(_writer)):
    current = (await session.execute(text(
        "SELECT id, platform_default, client_id FROM rulebooks WHERE id = :id"
    ), {"id": rulebook_id})).mappings().first()
    if current is None:
        raise HTTPException(status_code=404, detail="Rulebook not found.")
    _client_scope(user, str(current["client_id"]) if current["client_id"] else None)
    name = str((payload or {}).get("name") or "").strip()
    definition = (payload or {}).get("definition")
    await session.execute(text(
        "UPDATE rulebooks SET name = COALESCE(:name, name), "
        "definition = COALESCE(CAST(:definition AS JSONB), definition), updated_at = now() WHERE id = :id"
    ), {
        "id": rulebook_id,
        "name": name[:200] if name else None,
        "definition": json.dumps(definition) if definition is not None else None,
    })
    await session.commit()
    row = (await session.execute(text(
        "SELECT id, name, platform_default, client_id, definition FROM rulebooks WHERE id = :id"
    ), {"id": rulebook_id})).mappings().one()
    return _rulebook_row(row)


@router.delete("/rulebooks/{rulebook_id}", status_code=204, summary="Delete a rulebook that is not the platform default")
async def delete_rulebook(rulebook_id: str, session: AsyncSession = Depends(get_db), user=Depends(_admin)):
    current = (await session.execute(text(
        "SELECT platform_default FROM rulebooks WHERE id = :id"
    ), {"id": rulebook_id})).mappings().first()
    if current is None:
        raise HTTPException(status_code=404, detail="Rulebook not found.")
    if current["platform_default"]:
        raise HTTPException(status_code=409, detail="The platform default rulebook stays installed.")
    await session.execute(text("DELETE FROM rulebooks WHERE id = :id"), {"id": rulebook_id})
    await session.commit()


@router.post("/rulebooks/import", status_code=201, summary="Import a rulebook from JSON or YAML")
async def import_rulebook(payload: dict, session: AsyncSession = Depends(get_db), user=Depends(_writer)):
    try:
        document = loads_document(str((payload or {}).get("document") or ""))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not isinstance(document, dict):
        raise HTTPException(status_code=422, detail="The file must be an object.")
    definition = document.get("definition") if isinstance(document.get("definition"), dict) else document
    return await create_rulebook({
        "name": document.get("name") or (payload or {}).get("name") or "Imported rulebook",
        "client_id": (payload or {}).get("client_id"),
        "definition": definition,
    }, session, user)


@router.get("/rulebooks/{rulebook_id}/export", summary="Export a rulebook as JSON or YAML")
async def export_rulebook(rulebook_id: str, format: str = Query("json"),
                          session: AsyncSession = Depends(get_db), _user=Depends(_current)):
    row = (await session.execute(text(
        "SELECT id, name, platform_default, client_id, definition FROM rulebooks WHERE id = :id"
    ), {"id": rulebook_id})).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Rulebook not found.")
    body = _rulebook_row(row)
    if format == "yaml":
        return PlainTextResponse(yaml_dumps(body), media_type="application/yaml")
    return body


@router.get("/report-templates", summary="Report templates")
async def list_templates(session: AsyncSession = Depends(get_db), _user=Depends(_current)):
    rows = (await session.execute(text(
        "SELECT id, name, client_id, is_default, definition FROM workspace_report_templates ORDER BY is_default DESC, name"
    ))).mappings().all()
    items = [_template_row(row) for row in rows]
    if not items:
        fallback = default_report_template()
        fallback["is_default"] = True
        fallback["id"] = None
        items = [fallback]
    return {"items": items}


def _template_row(row: Any) -> dict:
    definition = row["definition"]
    if isinstance(definition, str):
        definition = json.loads(definition)
    template = normalise_report_template(definition, name=row["name"])
    template["id"] = str(row["id"])
    template["is_default"] = bool(row["is_default"])
    template["client_id"] = str(row["client_id"]) if row["client_id"] else None
    return template


@router.post("/report-templates", status_code=201)
async def create_template(payload: dict, session: AsyncSession = Depends(get_db), user=Depends(_writer)):
    template = normalise_report_template(payload, name=(payload or {}).get("name"))
    template["client_id"] = _client_scope(user, template.get("client_id"))
    if template["is_default"]:
        await session.execute(text(
            "UPDATE workspace_report_templates SET is_default = false WHERE client_id IS NOT DISTINCT FROM :client_id"
        ), {"client_id": template["client_id"]})
    row_id = str(uuid.uuid4())
    await session.execute(text(
        "INSERT INTO workspace_report_templates (id, name, client_id, is_default, definition) "
        "VALUES (:id, :name, :client_id, :is_default, CAST(:definition AS JSONB))"
    ), {
        "id": row_id, "name": template["name"], "client_id": template["client_id"],
        "is_default": template["is_default"], "definition": json.dumps(template),
    })
    await session.commit()
    template["id"] = row_id
    return template


@router.put("/report-templates/{template_id}")
async def update_template(template_id: str, payload: dict, session: AsyncSession = Depends(get_db), user=Depends(_writer)):
    current = (await session.execute(text(
        "SELECT id, name, client_id, is_default, definition FROM workspace_report_templates WHERE id = :id"
    ), {"id": template_id})).mappings().first()
    if current is None:
        raise HTTPException(status_code=404, detail="Report template not found.")
    merged = {**_template_row(current), **(payload or {})}
    template = normalise_report_template(merged, name=merged.get("name"))
    template["client_id"] = _client_scope(user, str(current["client_id"]) if current["client_id"] else template.get("client_id"))
    await session.execute(text(
        "UPDATE workspace_report_templates SET name = :name, is_default = :is_default, definition = CAST(:definition AS JSONB), "
        "updated_at = now() WHERE id = :id"
    ), {"id": template_id, "name": template["name"], "is_default": template["is_default"], "definition": json.dumps(template)})
    await session.commit()
    template["id"] = template_id
    return template


@router.delete("/report-templates/{template_id}", status_code=204)
async def delete_template(template_id: str, session: AsyncSession = Depends(get_db), _user=Depends(_writer)):
    await session.execute(text("DELETE FROM workspace_report_templates WHERE id = :id"), {"id": template_id})
    await session.commit()


@router.post("/report-templates/preview", summary="HTML preview of a report template")
async def preview_template(payload: dict, _user=Depends(_current)):
    variables = (payload or {}).get("variables") or {}
    return {"html": render_report_preview(payload or {}, variables)}


@router.get("/notification-templates")
async def read_notifications(session: AsyncSession = Depends(get_db), _user=Depends(_admin)):
    return normalise_notifications(await _read_setting(session, _NOTIFICATIONS))


@router.put("/notification-templates")
async def write_notifications(payload: dict, session: AsyncSession = Depends(get_db), _user=Depends(_admin)):
    saved = normalise_notifications(payload)
    await _write_setting(session, _NOTIFICATIONS, saved)
    return saved


@router.get("/onboarding")
async def read_onboarding(session: AsyncSession = Depends(get_db), _user=Depends(_admin)):
    stored = await _read_setting(session, _ONBOARDING) or {}
    clients = (await session.execute(text("SELECT COUNT(*) FROM clients"))).scalar_one()
    uploads = 0
    try:
        uploads = (await session.execute(text("SELECT COUNT(*) FROM upload_records"))).scalar_one()
    except Exception:
        await session.rollback()
    workspace = normalise_workspace(await _read_setting(session, _WORKSPACE))
    branded = workspace["product_name"] != "Baseline" or bool(workspace["logo_light_data_uri"])
    return normalise_onboarding(stored, signals={
        "branding": branded or bool((stored.get("steps") or {}).get("branding")),
        "client": int(clients or 0) > 0,
        "upload": int(uploads or 0) > 0,
    })


@router.put("/onboarding")
async def write_onboarding(payload: dict, session: AsyncSession = Depends(get_db), _user=Depends(_admin)):
    saved = normalise_onboarding(payload)
    await _write_setting(session, _ONBOARDING, saved)
    return saved


@router.get("/custom-fields")
async def read_fields(session: AsyncSession = Depends(get_db), _user=Depends(_writer)):
    return normalise_custom_fields(await _read_setting(session, _FIELDS))


@router.put("/custom-fields")
async def write_fields(payload: dict, session: AsyncSession = Depends(get_db), _user=Depends(_admin)):
    saved = normalise_custom_fields(payload)
    await _write_setting(session, _FIELDS, saved)
    return saved
