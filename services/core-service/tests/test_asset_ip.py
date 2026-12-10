"""The asset detail API returns the IP address read from the latest capture."""
import json
import uuid

from services.shared import testing

PA = testing.token("PLATFORM_ADMIN")

CAPTURE = """##### [C02] lsconf
Network Information
	Host Name: aix01
	IP Address: 192.168.8.45

##### [C50] ifconfig -a
en0: flags=1e084863,814c0<UP,BROADCAST,RUNNING>
	inet 192.168.8.45 netmask 0xffffff00 broadcast 192.168.8.255
lo0: flags=e08084b,c0<UP,LOOPBACK,RUNNING>
	inet 127.0.0.1 netmask 0xff000000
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
    testing.owner_sql("GRANT SELECT, INSERT, UPDATE, DELETE ON output_file_analyses TO baseline_app")


def _asset(client) -> str:
    cid = client.post("/api/v1/clients/", headers=PA, json={
        "name": "IP " + uuid.uuid4().hex[:6], "industry": "Tech", "contact_email": "a@example.com"}).json()["id"]
    r = client.post("/api/v1/assets/", headers=PA, json={"hostname": "ip-" + uuid.uuid4().hex[:6], "tenant_id": cid})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _analysis(asset_id: str, parsed: dict, raw_sections: dict) -> None:
    testing.owner_sql(
        """
        INSERT INTO output_file_analyses (
            id, upload_id, asset_id, os_type, parser_used, parsed_metrics,
            overall_health_score, overall_status, health_checks, raw_sections,
            input_kind, status, error_message, completed_at
        ) VALUES (
            CAST($1 AS uuid), CAST($2 AS uuid), CAST($3 AS uuid), 'AIX', 'rulebook_v4.1',
            CAST($4 AS jsonb), 90, 'healthy', '[]'::jsonb, CAST($5 AS jsonb),
            'raw_command_output', 'completed', '', now()
        )
        """,
        str(uuid.uuid4()), str(uuid.uuid4()), asset_id, json.dumps(parsed), json.dumps(raw_sections),
    )


def test_asset_without_any_ip_returns_null(client):
    aid = _asset(client)
    body = client.get(f"/api/v1/assets/{aid}", headers=PA).json()
    assert "ip_address" in body
    assert body["ip_address"] is None


def test_stored_ip_column_is_returned(client):
    aid = _asset(client)
    testing.owner_sql("UPDATE assets SET ip_address = $1 WHERE id = CAST($2 AS uuid)", "10.0.0.5, 10.0.0.6", aid)
    body = client.get(f"/api/v1/assets/{aid}", headers=PA).json()
    assert body["ip_address"] == "10.0.0.5, 10.0.0.6"


def test_older_capture_is_read_when_the_column_is_empty(client):
    _ensure_analyses()
    aid = _asset(client)
    _analysis(aid, {"hostname": "aix01"}, {"collection": CAPTURE})
    body = client.get(f"/api/v1/assets/{aid}", headers=PA).json()
    assert body["ip_address"] == "192.168.8.45"


def test_ip_saved_on_the_analysis_is_read_when_the_column_is_empty(client):
    _ensure_analyses()
    aid = _asset(client)
    _analysis(aid, {"ip_address": "172.16.4.4"}, {})
    body = client.get(f"/api/v1/assets/{aid}", headers=PA).json()
    assert body["ip_address"] == "172.16.4.4"
