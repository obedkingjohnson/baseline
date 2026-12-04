"""Category exclusions recalculate a JSON archive without the raw-capture error."""
import json
import uuid

from services.shared import testing

PA = testing.token("PLATFORM_ADMIN")

PARSED = {
    "date": "2026-10-17T08:00:00+00:00",
    "categories": {
        "cpu_processor": {
            "metrics": {
                "wait_percent": {"value": 40, "score": 30, "severity": "critical"},
                "load_average_1m": {"value": 36, "score": 50, "severity": "warning"},
                "idle_percent": {"value": 80, "score": 96, "severity": "healthy"},
            }
        },
        "disk_storage_performance": {
            "metrics": {
                "max_disk_utilization_percent": {"value": 92, "score": 48, "severity": "warning"},
            }
        },
        "memory": {
            "metrics": {"memory_used_percent": {"value": 10, "score": 100, "severity": "healthy"}},
        },
    },
    "overall_score_evaluation": {"warning_below": 70, "critical_below": 40},
}

RAW = """##### [C02] uname -a
AIX host 1 7 00AABBCCDDEE
"""


def _ensure_analyses():
    testing.owner_sql(
        """
        CREATE TABLE IF NOT EXISTS output_file_analyses (
            id uuid PRIMARY KEY,
            upload_id uuid,
            asset_id uuid,
            tenant_id uuid,
            os_type varchar(20) NOT NULL DEFAULT '',
            parser_used varchar(50) NOT NULL DEFAULT '',
            parsed_metrics jsonb NOT NULL DEFAULT '{}'::jsonb,
            overall_health_score integer NOT NULL DEFAULT 0,
            overall_status varchar(20) NOT NULL DEFAULT 'unknown',
            health_checks jsonb NOT NULL DEFAULT '[]'::jsonb,
            raw_sections jsonb NOT NULL DEFAULT '{}'::jsonb,
            input_kind varchar(32) NOT NULL DEFAULT 'collector_archive',
            status varchar(20) NOT NULL DEFAULT 'pending',
            error_message text NOT NULL DEFAULT '',
            created_at timestamptz DEFAULT now(),
            completed_at timestamptz
        )
        """
    )
    testing.owner_sql(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON output_file_analyses TO baseline_app"
    )


def _insert(asset_id: str, parsed: dict, raw_sections: dict, *, score: int, status: str, parser: str, kind: str):
    testing.owner_sql(
        """
        INSERT INTO output_file_analyses (
            id, upload_id, asset_id, os_type, parser_used, parsed_metrics,
            overall_health_score, overall_status, health_checks, raw_sections,
            input_kind, status, error_message, completed_at
        ) VALUES (
            CAST($1 AS uuid), CAST($2 AS uuid), CAST($3 AS uuid), 'AIX', $4,
            CAST($5 AS jsonb), $6, $7, '[]'::jsonb, CAST($8 AS jsonb),
            $9, 'completed', '', now()
        )
        """,
        str(uuid.uuid4()),
        str(uuid.uuid4()),
        asset_id,
        parser,
        json.dumps(parsed),
        score,
        status,
        json.dumps(raw_sections),
        kind,
    )


def test_json_archive_exclusions_rescore_without_the_raw_capture_error(client):
    _ensure_analyses()
    created = client.post("/api/v1/clients/", headers=PA, json={
        "name": "Excl " + uuid.uuid4().hex[:6], "industry": "Tech", "contact_email": "e@example.com",
    })
    assert created.status_code == 201, created.text
    tenant_id = created.json()["id"]
    asset = client.post("/api/v1/assets/", headers=PA, json={
        "hostname": "json-" + uuid.uuid4().hex[:6], "tenant_id": tenant_id, "os_version": "AIX 7.2",
    })
    assert asset.status_code == 201, asset.text
    asset_id = asset.json()["id"]
    _insert(
        asset_id,
        PARSED,
        {"collection": "##### [C01] date\nkept inside the collector JSON, not a raw capture"},
        score=30,
        status="critical",
        parser="json_schema_v2",
        kind="collector_archive",
    )

    saved = client.put(f"/api/v1/assets/{asset_id}", headers=PA, json={
        "assessment_inputs": {
            "excluded_categories": ["cpu_processor", "disk_storage_performance"],
            "excluded_checks": [],
        },
    })
    assert saved.status_code == 200, saved.text
    assert "no raw capture to reassess" not in saved.text
    assert saved.json()["health_score"] == 100
    assert saved.json()["status"] in ("online", "ONLINE")

    row = testing.owner_sql(
        """
        SELECT overall_health_score, overall_status,
               parsed_metrics->'categories' ? 'memory' AS kept_memory
        FROM output_file_analyses
        WHERE asset_id = CAST($1 AS uuid)
        """,
        asset_id,
        fetch=True,
    )
    assert row[0]["overall_health_score"] == 30
    assert row[0]["overall_status"] == "critical"
    assert row[0]["kept_memory"] is True

    with testing.fake_http(lambda req: (200, {"rescored": 0, "kept": 1})):
        reassess = client.post(f"/api/v1/assets/{asset_id}/reassess", headers=PA)
    assert reassess.status_code == 409
    assert "JSON archive" in reassess.text


def test_raw_capture_exclusions_still_regrade(client):
    _ensure_analyses()
    created = client.post("/api/v1/clients/", headers=PA, json={
        "name": "Raw " + uuid.uuid4().hex[:6], "industry": "Tech", "contact_email": "r@example.com",
    })
    assert created.status_code == 201, created.text
    asset = client.post("/api/v1/assets/", headers=PA, json={
        "hostname": "raw-" + uuid.uuid4().hex[:6], "tenant_id": created.json()["id"], "os_version": "AIX 7.2",
    })
    assert asset.status_code == 201, asset.text
    asset_id = asset.json()["id"]
    _insert(
        asset_id,
        {"assessment": {"score_model": "collected_equal_weight"}, "date": "2026-10-17T08:00:00+00:00"},
        {"collection": RAW},
        score=40,
        status="warning",
        parser="rulebook_v4.1",
        kind="collector_archive",
    )
    saved = client.put(f"/api/v1/assets/{asset_id}", headers=PA, json={
        "assessment_inputs": {"excluded_categories": ["licensing_security"], "excluded_checks": []},
    })
    assert saved.status_code == 200, saved.text
    assert "no raw capture to reassess" not in saved.text
    row = testing.owner_sql(
        """
        SELECT parsed_metrics->'assessment'->>'score_model' AS model
        FROM output_file_analyses WHERE asset_id = CAST($1 AS uuid)
        """,
        asset_id,
        fetch=True,
    )
    assert row[0]["model"] == "collected_equal_weight"


MODERATE = {
    "date": "2026-10-17T08:00:00+00:00",
    "categories": {
        "cpu_processor": {"metrics": {
            "wait_percent": {"value": 7, "severity": "moderate"},
            "load_average_1m": {"value": 36.06, "severity": "moderate"},
            "load_average_5m": {"value": 41.44, "severity": "warning"},
            "load_average_15m": {"value": 47.83, "severity": "warning"},
            "idle_percent": {"value": 80, "score": 100, "severity": "healthy"},
        }},
        "disk_storage_performance": {"metrics": {
            "max_disk_utilization_percent": {"value": 92.4, "severity": "moderate"},
        }},
    },
    "overall_score_evaluation": {"low_below": 85, "warning_below": 50, "critical_below": 40},
}


def test_exclusions_do_not_rewrite_the_file_and_keep_included_moderate_metrics(client):
    """Partial exclusions leave the asset below 100. The analysis row stays put."""
    _ensure_analyses()
    created = client.post("/api/v1/clients/", headers=PA, json={
        "name": "Mod " + uuid.uuid4().hex[:6], "industry": "Tech", "contact_email": "m@example.com",
    })
    assert created.status_code == 201, created.text
    asset = client.post("/api/v1/assets/", headers=PA, json={
        "hostname": "aix-lab-" + uuid.uuid4().hex[:6], "tenant_id": created.json()["id"], "os_version": "AIX 7.2",
    })
    assert asset.status_code == 201, asset.text
    asset_id = asset.json()["id"]
    _insert(
        asset_id,
        MODERATE,
        {"collection": "not a raw capture"},
        score=69,
        status="low",
        parser="json_schema_v2.0",
        kind="collector_archive",
    )

    partial = client.put(f"/api/v1/assets/{asset_id}", headers=PA, json={
        "assessment_inputs": {
            "excluded_categories": [],
            "excluded_checks": [
                "cpu_processor:load_average_5m",
                "disk_storage_performance:max_disk_utilization_percent",
            ],
        },
    })
    assert partial.status_code == 200, partial.text
    assert partial.json()["health_score"] == 69
    assert partial.json()["status"] in ("online", "ONLINE")

    cleared = client.put(f"/api/v1/assets/{asset_id}", headers=PA, json={
        "assessment_inputs": {
            "excluded_categories": ["disk_storage_performance"],
            "excluded_checks": [
                "cpu_processor:wait_percent",
                "cpu_processor:load_average_1m",
                "cpu_processor:load_average_5m",
                "cpu_processor:load_average_15m",
            ],
        },
    })
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["health_score"] == 100
    assert cleared.json()["status"] in ("online", "ONLINE")

    row = testing.owner_sql(
        """
        SELECT overall_health_score, overall_status
        FROM output_file_analyses
        WHERE asset_id = CAST($1 AS uuid)
        """,
        asset_id,
        fetch=True,
    )
    assert row[0]["overall_health_score"] == 69
    assert row[0]["overall_status"] == "low"
