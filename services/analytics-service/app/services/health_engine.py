"""Health scoring engine.

The headline score is the worst evaluated metric. A supplied metric with no
active rule is left out, so missing rules cannot inflate the result to 100.
The number is not pulled down to a gate. The state is that number compared
with the default health score gates.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.health import HealthRule, HealthScore, MetricName
from app.schemas.health import (
    HealthEvaluationResponse,
)
from services.shared.health_scoring import (
    classify,
    metric_score,
    severity_for_score,
)

logger = logging.getLogger("analytics.health_engine")

def _metric_name_from_string(name: str) -> MetricName | None:
    """Safely map a string to a MetricName enum member."""
    try:
        return MetricName(name.lower())
    except ValueError:
        return None


def _overall_state(overall_score: float) -> str:
    """Same bands as metric scores: healthy from 70, warning from 40."""
    return severity_for_score(overall_score)


# ============================================================================
# Core evaluation
# ============================================================================
async def evaluate_health(
    asset_id: UUID,
    raw_data: dict[str, float],
    rules: Sequence[HealthRule],
) -> HealthScore:
    """Evaluate raw metric data against threshold rules and produce a HealthScore.

    Algorithm
    ---------
    For each metric in *raw_data* that has an active rule:
        1. Classify it against that rule (higher is worse).
        2. Convert the raw value to a 0-100 score in the matching band.
    The headline score is the worst evaluated metric. Metrics with no rule
    and metrics that were not supplied do not pull the score back up to 100.

    Parameters
    ----------
    asset_id:
        UUID of the asset being evaluated.
    raw_data:
        Mapping ``metric_name -> current_value``  (e.g. ``{"cpu": 45.2}``).
    rules:
        Active HealthRule rows for the asset's client.

    Returns
    -------
    HealthScore
        Unpersisted model instance containing all component scores.
    """
    component_scores: dict[str, float] = {
        "cpu": 100.0,
        "memory": 100.0,
        "disk": 100.0,
        "network": 100.0,
        "services": 100.0,
    }
    evaluated_scores: list[float] = []

    for metric_key, value in raw_data.items():
        metric_enum = _metric_name_from_string(metric_key)
        if metric_enum is None:
            logger.warning("Unknown metric key '%s' for asset %s", metric_key, asset_id)
            continue

        rule = next((r for r in rules if r.metric_name == metric_enum and r.is_active), None)
        if rule is None:
            continue

        score = metric_score(value, rule.warning_threshold, rule.critical_threshold, "above")
        component_scores[metric_enum.value] = score
        evaluated_scores.append(score)

    raw_overall = min(evaluated_scores) if evaluated_scores else 100.0
    overall = max(0.0, min(100.0, raw_overall))

    return HealthScore(
        asset_id=asset_id,
        overall_score=round(overall, 2),
        cpu_score=round(component_scores["cpu"], 2),
        memory_score=round(component_scores["memory"], 2),
        disk_score=round(component_scores["disk"], 2),
        network_score=round(component_scores["network"], 2),
        services_score=round(component_scores["services"], 2),
        computed_at=datetime.now(timezone.utc),
    )


# ============================================================================
# API-facing evaluation (returns schema, not model)
# ============================================================================
async def evaluate_and_respond(
    asset_id: UUID,
    raw_data: dict[str, float],
    rules: Sequence[HealthRule],
) -> HealthEvaluationResponse:
    """Run evaluate_health and wrap the result in a response schema."""
    score = await evaluate_health(asset_id, raw_data, rules)

    triggered: list[str] = []
    for key, val in raw_data.items():
        me = _metric_name_from_string(key)
        if me is None:
            continue
        rule = next((r for r in rules if r.metric_name == me and r.is_active), None)
        if rule is None:
            continue
        breach = classify(val, rule.warning_threshold, rule.critical_threshold, "above")
        if breach in ("critical", "warning"):
            triggered.append(f"{key}:{breach}")

    return HealthEvaluationResponse(
        asset_id=asset_id,
        overall_score=score.overall_score,
        component_scores={
            "cpu": score.cpu_score,
            "memory": score.memory_score,
            "disk": score.disk_score,
            "network": score.network_score,
            "services": score.services_score,
        },
        state=_overall_state(score.overall_score),
        triggered_rules=triggered,
        computed_at=score.computed_at,
    )


# ============================================================================
# Batch / recalculation helpers
# ============================================================================
async def fetch_active_rules(
    session: AsyncSession,
    client_id: UUID,
) -> list[HealthRule]:
    """Load all active HealthRule rows for a client."""
    result = await session.execute(
        select(HealthRule).where(
            HealthRule.client_id == client_id,
            HealthRule.is_active.is_(True),
        )
    )
    return list(result.scalars().all())


async def save_health_score(session: AsyncSession, score: HealthScore) -> HealthScore:
    """Persist a HealthScore and return it (with any DB-generated defaults)."""
    session.add(score)
    await session.commit()
    await session.refresh(score)
    return score


async def get_latest_score(
    session: AsyncSession,
    asset_id: UUID,
) -> HealthScore | None:
    """Return the most recent HealthScore for an asset, or None."""
    result = await session.execute(
        select(HealthScore)
        .where(HealthScore.asset_id == asset_id)
        .order_by(HealthScore.computed_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()
