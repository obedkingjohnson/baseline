"""Phase 3 end-to-end checks: refresh cookie, consent, report builder,
queued ingestion. Run after smoke.py with SMOKE_STATE set:
    SMOKE_STATE=/tmp/baseline-smoke-state.json python tests/e2e/phase3.py [project]"""
import json, subprocess, sys, time, uuid
from datetime import datetime, timezone
sys.path.insert(0, __import__("os").path.dirname(__file__))
from baseline_session import B, login

PFX = (sys.argv[1] if len(sys.argv) > 1 else "sh") + "-"
results = []
def check(name, cond, info=""):
    results.append(bool(cond)); print(("PASS" if cond else "FAIL"), name, "" if cond else info)

S, AT = login()
H = {"Authorization": f"Bearer {AT}"}
XR = {"X-Requested-With": "XMLHttpRequest"}

# Refresh token cookie
r = S.post(f"{B}/api/v1/auth/refresh", json={})
check("refresh without CSRF header rejected", r.status_code == 403, r.status_code)
r = S.post(f"{B}/api/v1/auth/refresh", headers=XR, json={})
check("refresh from cookie alone", r.status_code == 200 and "access_token" in r.json()
      and r.json().get("refresh_token") is None, (r.status_code, r.text[:200]))
H = {"Authorization": f"Bearer {r.json().get('access_token', AT)}"}

# Consent
r = S.get(f"{B}/api/v1/consents/purposes", headers=H)
check("consent purposes listed", r.status_code == 200 and len(r.json().get("items", [])) >= 5, r.status_code)
r = S.post(f"{B}/api/v1/users/me/consents", headers=H, json={"purpose": "marketing_email", "granted": False})
check("consent withdrawal recorded", r.status_code == 201, (r.status_code, r.text[:200]))
r = S.get(f"{B}/api/v1/users/me/consents", headers=H)
check("consent state reflects withdrawal", r.status_code == 200 and "marketing_email" in r.text, r.text[:300])

# Report builder
cid = S.post(f"{B}/api/v1/clients/", headers=H, json={"name": "P3 Client " + uuid.uuid4().hex[:6]}).json()["id"]
r = S.get(f"{B}/api/v1/reports/builder/catalog", headers=H)
check("builder catalog", r.status_code == 200, r.status_code)
blocks = [{"type": "text", "title": "Intro", "options": {"body": "Hello"}}, {"type": "kpi", "options": {"metric": "health_score"}},
          {"type": "table", "options": {"dataset": "assets"}}, {"type": "chart", "options": {"series": "alerts_by_severity"}}]
r = S.post(f"{B}/api/v1/reports/builder/preview", headers=H, json={"client_id": cid, "blocks": blocks})
check("builder preview", r.status_code == 200 and len(r.json()["blocks"]) == 4, (r.status_code, r.text[:200]))
r = S.post(f"{B}/api/v1/reports/builder/layouts", headers=H, json={"client_id": cid, "name": "E2E pack", "blocks": blocks})
check("builder layout saved", r.status_code == 201, (r.status_code, r.text[:200]))
r = S.post(f"{B}/api/v1/reports/builder/layouts/{r.json().get('id')}/generate", headers=H, json={})
check("builder generate accepted", r.status_code == 202, (r.status_code, r.text[:200]))
rid, st = r.json().get("report_id"), None
for _ in range(60):
    r = S.get(f"{B}/api/v1/reports/", headers=H, params={"client_id": cid})
    st = next((x.get("status") for x in r.json().get("items", []) if x.get("id") == rid), r.status_code)
    if st in ("completed", "failed"): break
    time.sleep(2)
check("custom report PDF generated", st == "completed", st)

# Queued ingestion (internal route, so call it from inside the network)
aid = str(uuid.uuid4()); now = datetime.now(timezone.utc).isoformat()
body = json.dumps({"asset_id": aid, "readings": [{"metric_name": f"m{i}", "value": i, "unit": "%", "time": now} for i in range(500)]})
code = ("import os,urllib.request as u;req=u.Request('http://localhost:8003/api/v1/health/internal/readings?mode=queue',"
        "data=os.environ['B'].encode(),headers={'Content-Type':'application/json','X-Internal-Token':os.environ['INTERNAL_SERVICE_TOKEN']});"
        "print(u.urlopen(req).status)")
out = subprocess.run(["docker", "exec", "-e", f"B={body}", PFX + "analytics-service", "python", "-c", code], capture_output=True, text=True)
check("queued ingest returns 202", out.stdout.strip() == "202", out.stdout + out.stderr[-300:])
n = "0"
for _ in range(20):
    n = subprocess.run(["docker", "exec", PFX + "timescaledb", "sh", "-c",
                        f"psql -U \"$POSTGRES_USER\" -d baseline_metrics -qAtc \"select count(*) from metric_readings where asset_id='{aid}'\""],
                       capture_output=True, text=True).stdout.strip()
    if n == "500": break
    time.sleep(1)
check("queue drained into metric_readings", n == "500", n)

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
