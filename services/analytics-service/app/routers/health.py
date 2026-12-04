"""Analytics API router - health scores, thresholds, trends, evaluation."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from services.shared.auth_deps import CurrentUser, make_auth_dependencies
from services.shared.tenancy import assert_asset_access, assert_client_access
from services.shared.utils.pagination import PaginationParams, PaginatedResponse
from services.shared.utils.audit_client import emit_audit_event

from app.config import settings as app_settings
from app.database import get_metadata_session, get_metrics_session
from app.models.health import HealthRule, HealthScore, MetricName
from app.schemas.health import (
    AggregateScores,
    HealthEvaluationRequest,
    HealthEvaluationResponse,
    HealthRecalculateResponse,
    HealthRuleCreate,
    HealthRuleResponse,
    HealthRuleUpdate,
    HealthScoreResponse,
    HealthTrendResponse,
    ScoreDistribution,
    ThresholdConfig,
    TrendGranularity,
)
from app.services.health_engine import (
    evaluate_and_respond,
    evaluate_health,
    fetch_active_rules,
    get_latest_score,
    save_health_score,
)
from app.services.metrics_service import (
    query_trends,
    store_reading,
)

logger = logging.getLogger("analytics.router")

router = APIRouter(prefix="/health", tags=["health-analytics"])


# ---------------------------------------------------------------------------
# Auth  -  previously read x-tenant-id/x-user-role headers directly, which
# are unsigned and trivially spoofable by any caller. Replaced with the
# same JWT-verified dependency pattern used across every other service.
# ---------------------------------------------------------------------------
get_current_user, require_roles, require_client_scope, effective_client_filter = (
    make_auth_dependencies(app_settings)
)

PLATFORM_ADMIN = "PLATFORM_ADMIN"
CLIENT_ADMIN = "CLIENT_ADMIN"
OPERATOR = "OPERATOR"

# "Configure Threshold" (bulk update, single create/patch)  -  Viewer and
# Auditor may view thresholds but not change them.
write_access = require_roles(PLATFORM_ADMIN, CLIENT_ADMIN, OPERATOR)
delete_access = require_roles(PLATFORM_ADMIN, CLIENT_ADMIN)


# ---------------------------------------------------------------------------
# 1. Aggregate scores
# ---------------------------------------------------------------------------
@router.get(
    "/scores",
    response_model=PaginatedResponse[HealthScoreResponse],
    summary="List health scores with optional filtering",
)
async def list_health_scores(
        client_id: Annotated[UUID | None, Query()] = None,
        asset_id: Annotated[UUID | None, Query()] = None,
        min_score: Annotated[float | None, Query(ge=0.0, le=100.0)] = None,
        pagination: PaginationParams = Depends(),
        session: AsyncSession = Depends(get_metadata_session),
        current_user: CurrentUser = Depends(get_current_user),
) -> PaginatedResponse[HealthScoreResponse]:
    """Return paginated health scores, optionally filtered by client or asset.

    HealthScore stores only asset_id, so results are scoped through the
    shared assets table: restricted users only ever see their own client's
    assets, and client_id filters for platform admins.
    """
    stmt = select(HealthScore)

    if asset_id:
        stmt = stmt.where(HealthScore.asset_id == asset_id)
    scope_client = effective_client_filter(current_user, str(client_id) if client_id else None)
    if scope_client:
        from sqlalchemy import text as _text

        owned = await session.execute(
            _text("SELECT id FROM public.assets WHERE tenant_id = CAST(:cid AS uuid)"), {"cid": scope_client}
        )
        stmt = stmt.where(HealthScore.asset_id.in_([r[0] for r in owned.all()]))
    if min_score is not None:
        stmt = stmt.where(HealthScore.overall_score >= min_score)

    # Ordering
    stmt = stmt.order_by(HealthScore.computed_at.desc())

    # Count total
    count_result = await session.execute(
        select(func.count()).select_from(stmt.subquery())
    )
    total = count_result.scalar_one()

    # Pagination
    stmt = stmt.offset(pagination.offset).limit(pagination.limit)
    result = await session.execute(stmt)
    items = [HealthScoreResponse.model_validate(r) for r in result.scalars().all()]

    return PaginatedResponse.create(items, total, pagination)


@router.get(
    "/scores/aggregate",
    response_model=AggregateScores,
    summary="Aggregate statistics for a client's assets",
)
async def aggregate_scores(
        client_id: UUID,
        session: AsyncSession = Depends(get_metadata_session),
        current_user: CurrentUser = Depends(get_current_user),
) -> AggregateScores:
    """Compute average overall score and distribution buckets for a client.

    NOTE: In a full implementation this would JOIN with the assets table
    filtered by ``client_id``.  Here we demonstrate the aggregation logic.
    """
    # Fetch latest score per asset for the client (simplified: we pull the
    # most recent N scores and bucket them).
    stmt = (
        select(HealthScore)
        .order_by(HealthScore.computed_at.desc())
        .limit(1000)
    )
    result = await session.execute(stmt)
    scores = result.scalars().all()

    if not scores:
        now = datetime.now(timezone.utc)
        return AggregateScores(
            client_id=client_id,
            average_overall=100.0,
            distribution=ScoreDistribution(),
            total_assets=0,
            period_start=now,
            period_end=now,
        )

    distribution = ScoreDistribution()
    overall_values: list[float] = []
    seen_assets: set[UUID] = set()

    for s in scores:
        overall_values.append(s.overall_score)
        seen_assets.add(s.asset_id)
        if s.overall_score >= 90:
            distribution.excellent += 1
        elif s.overall_score >= 70:
            distribution.good += 1
        elif s.overall_score >= 50:
            distribution.fair += 1
        else:
            distribution.poor += 1

    avg = sum(overall_values) / len(overall_values) if overall_values else 100.0
    now = datetime.now(timezone.utc)

    return AggregateScores(
        client_id=client_id,
        average_overall=round(avg, 2),
        distribution=distribution,
        total_assets=len(seen_assets),
        period_start=now - timedelta(days=7),
        period_end=now,
    )


# ---------------------------------------------------------------------------
# 2. Detailed health for a single asset
# ---------------------------------------------------------------------------
@router.get(
    "/assets/{asset_id}",
    response_model=HealthScoreResponse,
    summary="Latest health score for a specific asset",
)
async def get_asset_health(
        asset_id: UUID,
        session: AsyncSession = Depends(get_metadata_session),
        current_user: CurrentUser = Depends(get_current_user),
) -> HealthScoreResponse:
    """Return the most recent health-score snapshot for *asset_id*."""
    await assert_asset_access(session, current_user, asset_id)
    score = await get_latest_score(session, asset_id)
    if score is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No health score found for asset {asset_id}",
        )
    return HealthScoreResponse.model_validate(score)


# ---------------------------------------------------------------------------
# 3. Threshold rules
# ---------------------------------------------------------------------------
@router.get(
    "/thresholds",
    response_model=list[ThresholdConfig],
    summary="Get threshold rules for the current tenant",
)
async def get_thresholds(
        client_id: Annotated[UUID, Query()],
        session: AsyncSession = Depends(get_metadata_session),
        current_user: CurrentUser = Depends(get_current_user),
) -> list[ThresholdConfig]:
    """Return all active threshold rules configured for *client_id*."""
    if not current_user.is_unrestricted and str(client_id) != current_user.client_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this client's thresholds.",
        )
    result = await session.execute(
        select(HealthRule).where(
            HealthRule.client_id == client_id,
            HealthRule.is_active.is_(True),
            ).order_by(HealthRule.updated_at.desc())
    )
    rules = result.scalars().all()
    latest_by_metric = {}
    for r in rules:
        latest_by_metric.setdefault(r.metric_name, r)
    return [
        ThresholdConfig(
            metric_name=r.metric_name,
            warning_threshold=r.warning_threshold,
            critical_threshold=r.critical_threshold,
            weight=r.weight,
            is_active=r.is_active,
        )
        for r in latest_by_metric.values()
    ]


@router.put(
    "/thresholds",
    response_model=list[HealthRuleResponse],
    status_code=status.HTTP_200_OK,
    summary="Update or create threshold rules (admin only)",
)
async def update_thresholds(
        request: Request,
        payload: list[HealthRuleCreate],
        session: AsyncSession = Depends(get_metadata_session),
        current_user: CurrentUser = Depends(write_access),
) -> list[HealthRuleResponse]:
    """Bulk-upsert threshold rules. Requires Operator or higher (Viewer/Auditor excluded)."""
    if not current_user.is_unrestricted:
        for item in payload:
            if str(item.client_id) != current_user.client_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You can only configure thresholds for your assigned client.",
                )

    responses: list[HealthRuleResponse] = []

    for item in payload:
        # Upsert: check existing rule for (client_id, metric_name)
        existing = await session.execute(
            select(HealthRule).where(
                HealthRule.client_id == item.client_id,
                HealthRule.metric_name == item.metric_name,
                )
        )
        rule = existing.scalar_one_or_none()

        if rule is None:
            rule = HealthRule(
                client_id=item.client_id,
                metric_name=item.metric_name,
                warning_threshold=item.warning_threshold,
                critical_threshold=item.critical_threshold,
                weight=item.weight,
                is_active=item.is_active,
            )
            session.add(rule)
        else:
            rule.warning_threshold = item.warning_threshold
            rule.critical_threshold = item.critical_threshold
            rule.weight = item.weight
            rule.is_active = item.is_active

        await session.commit()
        await session.refresh(rule)
        responses.append(HealthRuleResponse.model_validate(rule))

    if payload:
        await emit_audit_event(request=request, auth_service_url=app_settings.auth_service_url, action="update", resource_type="thresholds", resource_id=str(payload[0].client_id), tenant_id=str(payload[0].client_id), details={"client_id": str(payload[0].client_id), "rules_modified": len(payload), "metrics": [str(item.metric_name) for item in payload]})
    return responses


# ---------------------------------------------------------------------------
# 4. Recalculation trigger
# ---------------------------------------------------------------------------
@router.post(
    "/recalculate",
    response_model=HealthRecalculateResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue a background health-score recalculation",
)
async def trigger_recalculate(
        request: Request,
        asset_id: Annotated[UUID | None, Query()] = None,
        client_id: Annotated[UUID | None, Query()] = None,
        current_user: CurrentUser = Depends(write_access),
) -> HealthRecalculateResponse:
    """Accept a recalculation request and enqueue it for async processing.

    In production this pushes a job to Redis/RQ or Celery.  Here we return
    a job acknowledgement immediately.
    """
    if client_id and not current_user.is_unrestricted and str(client_id) != current_user.client_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only recalculate scores for your assigned client.",
        )

    job_id = f"recalc-{datetime.now(timezone.utc).isoformat()}-{asset_id or client_id or 'all'}"
    logger.info("Recalculation job %s queued (asset=%s, client=%s)", job_id, asset_id, client_id)

    return HealthRecalculateResponse(
        message="Recalculation job queued successfully",
        job_id=job_id,
        queued_at=datetime.now(timezone.utc),
    )


# ---------------------------------------------------------------------------
# 5. Trends
# ---------------------------------------------------------------------------
@router.get(
    "/trends",
    response_model=HealthTrendResponse,
    summary="Time-series trend for an asset + metric",
)
async def get_trends(
        asset_id: Annotated[UUID, Query()],
        metric: Annotated[MetricName, Query()],
        start: Annotated[datetime, Query()],
        end: Annotated[datetime, Query()],
        granularity: Annotated[TrendGranularity, Query()] = TrendGranularity.HOUR,
        session: AsyncSession = Depends(get_metrics_session),
        meta_session: AsyncSession = Depends(get_metadata_session),
        current_user: CurrentUser = Depends(get_current_user),
) -> HealthTrendResponse:
    """Return aggregated trend data for a given asset and metric."""
    await assert_asset_access(meta_session, current_user, asset_id)
    if end <= start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="'end' must be after 'start'",
        )

    return await query_trends(session, asset_id, metric.value, start, end, granularity)


# ---------------------------------------------------------------------------
# 6. On-demand evaluation
# ---------------------------------------------------------------------------
@router.post(
    "/evaluate",
    response_model=HealthEvaluationResponse,
    summary="Evaluate raw data against rules and return scores",
)
async def evaluate_endpoint(
        body: HealthEvaluationRequest,
        client_id: Annotated[UUID, Query()],
        persist: Annotated[bool, Query()] = False,
        meta_session: AsyncSession = Depends(get_metadata_session),
        metrics_session: AsyncSession = Depends(get_metrics_session),
        current_user: CurrentUser = Depends(write_access),
) -> HealthEvaluationResponse:
    """Evaluate raw metric data for *asset_id* using *client_id* rules.

    Optionally persists the raw readings to the metrics hypertable and
    stores the computed HealthScore in the metadata DB. Restricted to
    operators and above, for their own client and assets.
    """
    assert_client_access(current_user, client_id)
    await assert_asset_access(meta_session, current_user, body.asset_id)
    # Load active rules for the client
    rules = await fetch_active_rules(meta_session, client_id)

    # Evaluate
    response = await evaluate_and_respond(body.asset_id, body.raw_data, rules)

    # Persist raw readings (optional)
    if persist:
        from app.services import asset_tenancy

        owner = await asset_tenancy.owner_of(meta_session, body.asset_id)
        await asset_tenancy.ensure_mapping(metrics_session, body.asset_id, owner)
        now = datetime.now(timezone.utc)
        for metric_key, value in body.raw_data.items():
            await store_reading(
                metrics_session,
                body.asset_id,
                metric_key,
                value,
                unit=_infer_unit(metric_key),
                timestamp=now,
            )

        # Persist computed score
        score_model = await evaluate_health(body.asset_id, body.raw_data, rules)
        await save_health_score(meta_session, score_model)

    return response


# ---------------------------------------------------------------------------
# 7. Rule CRUD (individual)
# ---------------------------------------------------------------------------
@router.post(
    "/rules",
    response_model=HealthRuleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a single threshold rule",
)
async def create_rule(
        request: Request,
        body: HealthRuleCreate,
        session: AsyncSession = Depends(get_metadata_session),
        current_user: CurrentUser = Depends(write_access),
) -> HealthRuleResponse:
    """Create a new HealthRule."""
    if not current_user.is_unrestricted and str(body.client_id) != current_user.client_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only create rules for your assigned client.",
        )

    # One effective rule per (client, metric). Creating a rule from Alerts
    # therefore updates the same configuration shown in Health Analytics,
    # instead of creating duplicates where an older row could win on read.
    existing = await session.execute(
        select(HealthRule).where(
            HealthRule.client_id == body.client_id,
            HealthRule.metric_name == body.metric_name,
        ).order_by(HealthRule.updated_at.desc())
    )
    rule = existing.scalars().first()
    if rule is None:
        rule = HealthRule(
            client_id=body.client_id,
            metric_name=body.metric_name,
            warning_threshold=body.warning_threshold,
            critical_threshold=body.critical_threshold,
            weight=body.weight,
            is_active=body.is_active,
        )
        session.add(rule)
    else:
        rule.warning_threshold = body.warning_threshold
        rule.critical_threshold = body.critical_threshold
        rule.weight = body.weight
        rule.is_active = body.is_active

    await session.commit()
    await session.refresh(rule)
    return HealthRuleResponse.model_validate(rule)


@router.get(
    "/rules",
    response_model=PaginatedResponse[HealthRuleResponse],
    summary="List rules with pagination",
)
async def list_rules(
        client_id: Annotated[UUID, Query()],
        metric_name: Annotated[MetricName | None, Query()] = None,
        is_active: Annotated[bool | None, Query()] = None,
        pagination: PaginationParams = Depends(),
        session: AsyncSession = Depends(get_metadata_session),
        current_user: CurrentUser = Depends(get_current_user),
) -> PaginatedResponse[HealthRuleResponse]:
    """Return paginated HealthRule rows for a client."""
    if not current_user.is_unrestricted and str(client_id) != current_user.client_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this client's rules.",
        )
    stmt = select(HealthRule).where(HealthRule.client_id == client_id)

    if metric_name:
        stmt = stmt.where(HealthRule.metric_name == metric_name)
    if is_active is not None:
        stmt = stmt.where(HealthRule.is_active.is_(is_active))

    count_result = await session.execute(
        select(func.count()).select_from(stmt.subquery())
    )
    total = count_result.scalar_one()

    stmt = (
        stmt.order_by(HealthRule.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    )
    result = await session.execute(stmt)
    items = [HealthRuleResponse.model_validate(r) for r in result.scalars().all()]

    return PaginatedResponse.create(items, total, pagination)


@router.patch(
    "/rules/{rule_id}",
    response_model=HealthRuleResponse,
    summary="Partially update a threshold rule",
)
async def patch_rule(
        request: Request,
        rule_id: UUID,
        body: HealthRuleUpdate,
        session: AsyncSession = Depends(get_metadata_session),
        current_user: CurrentUser = Depends(write_access),
) -> HealthRuleResponse:
    """Patch fields of an existing HealthRule."""
    result = await session.execute(
        select(HealthRule).where(HealthRule.id == rule_id)
    )
    rule = result.scalar_one_or_none()
    if rule is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Rule {rule_id} not found",
        )
    if not current_user.is_unrestricted and str(rule.client_id) != current_user.client_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this rule.",
        )

    if body.warning_threshold is not None:
        rule.warning_threshold = body.warning_threshold
    if body.critical_threshold is not None:
        rule.critical_threshold = body.critical_threshold
    if body.weight is not None:
        rule.weight = body.weight
    if body.is_active is not None:
        rule.is_active = body.is_active

    await session.commit()
    await session.refresh(rule)
    return HealthRuleResponse.model_validate(rule)


@router.delete(
    "/rules/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft-delete a rule by setting is_active=False",
)
async def delete_rule(
        request: Request,
        rule_id: UUID,
        session: AsyncSession = Depends(get_metadata_session),
        current_user: CurrentUser = Depends(delete_access),
) -> None:
    """Soft-delete a rule. Admin-only."""
    result = await session.execute(
        select(HealthRule).where(HealthRule.id == rule_id)
    )
    rule = result.scalar_one_or_none()
    if rule is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Rule {rule_id} not found",
        )
    if not current_user.is_unrestricted and str(rule.client_id) != current_user.client_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this rule.",
        )

    rule.is_active = False
    await session.commit()


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------
def _infer_unit(metric_name: str) -> str | None:
    """Infer the unit of measurement from a metric name."""
    mapping = {
        "cpu": "percent",
        "memory": "percent",
        "disk": "percent",
        "network": "mbps",
        "services": "count",
    }
    return mapping.get(metric_name.lower())

# ---------------------------------------------------------------------------
# 8. Time-series ingestion (internal) and baseline detection
# ---------------------------------------------------------------------------
from pydantic import BaseModel, Field  # noqa: E402

from services.shared.internal_auth import make_internal_auth  # noqa: E402
from app.services import baseline as baseline_svc  # noqa: E402


class _Reading(BaseModel):
    metric_name: str = Field(..., min_length=1, max_length=32)
    value: float
    unit: str | None = Field(default=None, max_length=32)
    time: datetime


class _ReadingBatch(BaseModel):
    asset_id: UUID
    readings: list[_Reading] = Field(..., max_length=5000)


def _ingest_redis():
    import redis.asyncio as aioredis

    global _INGEST_REDIS
    if _INGEST_REDIS is None:
        _INGEST_REDIS = aioredis.from_url(app_settings.redis_url)
    return _INGEST_REDIS


_INGEST_REDIS = None


@router.post("/internal/readings", dependencies=[Depends(make_internal_auth(app_settings))],
             summary="Store metric readings pushed by upload-service")
async def ingest_readings(body: _ReadingBatch, session: AsyncSession = Depends(get_metrics_session),
                          meta_session: AsyncSession = Depends(get_metadata_session),
                          mode: Annotated[str, Query(pattern="^(sync|queue)$")] = "sync") -> dict:
    """``mode=sync`` writes before answering. ``mode=queue`` answers 202 at once
    and the rows are written by the background drainer (high-rate agents)."""
    from app.services import asset_tenancy

    if mode == "queue":
        from fastapi.responses import JSONResponse

        from app.services.ingest import enqueue
        try:
            await enqueue(_ingest_redis(), body.asset_id, [r.model_dump() for r in body.readings])
        except OverflowError:
            raise HTTPException(status_code=503, detail="Ingest queue is full, retry later.",
                                headers={"Retry-After": "5"})
        return JSONResponse({"queued": len(body.readings)}, status_code=202)
    from app.services.ingest import insert_readings

    owner = await asset_tenancy.owner_of(meta_session, body.asset_id)
    await asset_tenancy.ensure_mapping(session, body.asset_id, owner, system=True)
    await insert_readings(session, [(r.time, body.asset_id, r.metric_name, r.value, r.unit)
                                    for r in body.readings])
    await session.commit()
    return {"stored": len(body.readings)}


@router.get("/assets/{asset_id}/baselines", summary="Learned baselines for an asset")
async def get_baselines(
        asset_id: UUID,
        session: AsyncSession = Depends(get_metrics_session),
        meta_session: AsyncSession = Depends(get_metadata_session),
        current_user: CurrentUser = Depends(get_current_user),
) -> dict:
    await assert_asset_access(meta_session, current_user, asset_id)
    return {"asset_id": str(asset_id), "items": await baseline_svc.list_baselines(session, asset_id)}


@router.post("/assets/{asset_id}/baselines", summary="Recompute baselines from recent history")
async def recompute_baselines(
        asset_id: UUID,
        window_days: Annotated[int, Query(ge=1, le=395)] = 14,
        session: AsyncSession = Depends(get_metrics_session),
        meta_session: AsyncSession = Depends(get_metadata_session),
        current_user: CurrentUser = Depends(write_access),
) -> dict:
    await assert_asset_access(meta_session, current_user, asset_id)
    items = await baseline_svc.compute_baselines(session, asset_id, window_days)
    return {"asset_id": str(asset_id), "window_days": window_days, "items": items}


@router.get("/assets/{asset_id}/anomalies", summary="Readings outside the asset's baseline")
async def get_anomalies(
        asset_id: UUID,
        hours: Annotated[int, Query(ge=1, le=24 * 90)] = 24,
        z: Annotated[float, Query(ge=1.0, le=10.0)] = 3.0,
        session: AsyncSession = Depends(get_metrics_session),
        meta_session: AsyncSession = Depends(get_metadata_session),
        current_user: CurrentUser = Depends(get_current_user),
) -> dict:
    await assert_asset_access(meta_session, current_user, asset_id)
    items = await baseline_svc.detect_anomalies(session, asset_id, hours, z)
    return {"asset_id": str(asset_id), "hours": hours, "z_threshold": z, "items": items}
