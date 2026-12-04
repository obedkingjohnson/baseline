"""Phase 4 end-to-end checks: security settings, API keys, organisation,
integrations, users (client admin, forced password change, MFA reset,
custom roles, GDPR), audit access, operations, report export, upload limit.
Run after smoke.py and phase3.py with SMOKE_STATE set:
    SMOKE_STATE=/tmp/baseline-smoke-state.json python tests/e2e/phase4.py [project]"""
import base64, json, subprocess, sys, time, uuid
from datetime import datetime, timedelta, timezone
import pyotp, requests

_orig = requests.sessions.Session.request
def _retrying(self, method, url, **kw):  # the gateway rate limits per IP; wait and retry on 429
    for _ in range(12):
        r = _orig(self, method, url, **kw)
        edge_limited = r.status_code == 503 and "<center>nginx</center>" in r.text  # nginx limit_req
        if r.status_code != 429 and not edge_limited: return r
        time.sleep(int(r.headers.get("Retry-After", "5") or 5))
    return r
requests.sessions.Session.request = _retrying
sys.path.insert(0, __import__("os").path.dirname(__file__))
from baseline_session import B, login

PFX = (sys.argv[1] if len(sys.argv) > 1 else "sh") + "-"
results = []
def check(name, cond, info=""):
    results.append(bool(cond)); print(("PASS" if cond else "FAIL"), name, "" if cond else info)
def j(r):
    try: return r.json()
    except Exception: return {"_text": r.text[:200]}
def claims(tok):
    p = tok.split(".")[1]; return json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))

S, AT = login()
H = {"Authorization": f"Bearer {AT}"}

def onboard(email, password, new_password):
    """Sign in as a new user, complete the forced steps, return (session, token, totp)."""
    s = requests.Session(); s.verify = False
    r = s.post(f"{B}/api/v1/auth/login", json={"email": email, "password": password}); d = j(r)
    if d.get("next_step") != "set_password":
        return s, None, None, d
    ot = d["onboarding_token"]
    r = s.post(f"{B}/api/v1/auth/onboarding/set-password", json={"onboarding_token": ot, "new_password": password}); same = r.status_code
    r = s.post(f"{B}/api/v1/auth/onboarding/set-password", json={"onboarding_token": ot, "new_password": new_password}); d = j(r)
    ot = d.get("onboarding_token", ot)
    d = j(s.post(f"{B}/api/v1/auth/onboarding/mfa-setup", json={"onboarding_token": ot}))
    totp = pyotp.TOTP(d.get("secret", "A" * 32))
    d = j(s.post(f"{B}/api/v1/auth/onboarding/mfa-verify", json={"onboarding_token": ot, "totp_code": totp.now()}))
    return s, d.get("access_token"), totp, {"reuse_status": same}

# ── Security policy, session timeout, retention, login history
r = requests.get(f"{B}/api/v1/auth/password-policy", verify=False)
check("password policy is public", r.status_code == 200 and r.json().get("min_length", 0) >= 8, (r.status_code, r.text[:200]))
r = S.get(f"{B}/api/v1/auth/security-policy", headers=H); pol = j(r)
check("security policy readable", r.status_code == 200 and {"password", "session", "api_keys"} <= set(pol), (r.status_code, str(pol)[:200]))
pol["session"] = {"timeout_minutes": 120}
r = S.put(f"{B}/api/v1/auth/security-policy", headers=H, json=pol)
check("session timeout saved", r.status_code == 200 and j(r)["session"]["timeout_minutes"] == 120, (r.status_code, r.text[:200]))
r = S.get(f"{B}/api/v1/auth/retention-policy", headers=H); ret = j(r)
check("retention policy readable", r.status_code == 200 and "audit_days" in ret and "uploads_days" in ret, (r.status_code, str(ret)[:200]))
r = S.put(f"{B}/api/v1/auth/retention-policy", headers=H, json={**{k: v for k, v in ret.items() if k != "uploads_days"}, "audit_days": 100})
check("retention refuses audit < 365 days", r.status_code in (400, 422), r.status_code)
r = S.put(f"{B}/api/v1/auth/retention-policy", headers=H, json={**{k: v for k, v in ret.items() if k != "uploads_days"}, "reports_days": 800})
check("retention saved", r.status_code == 200 and j(r).get("reports_days") == 800, (r.status_code, r.text[:200]))
r = S.post(f"{B}/api/v1/users/gdpr/retention/run", headers=H)
check("retention applied on demand", r.status_code == 200 and "audit_deleted" in j(r), (r.status_code, r.text[:200]))
r = S.get(f"{B}/api/v1/auth/login-history", headers=H); d = j(r)
check("login history lists my sign-ins", r.status_code == 200 and any(i["event"] == "login" for i in d.get("items", [])), (r.status_code, str(d)[:200]))

# ── API keys (hashed, exchanged for a short-lived token)
r = S.post(f"{B}/api/v1/auth/api-keys", headers=H, json={"name": "e2e", "expires_in_days": 1}); k = j(r)
check("API key created, shown once", r.status_code == 201 and str(k.get("key", "")).startswith("baseline_"), (r.status_code, str(k)[:100]))
r = S.get(f"{B}/api/v1/auth/api-keys", headers=H)
check("API key list never shows the key", r.status_code == 200 and k.get("key", "x") not in r.text and k.get("prefix", "?") in r.text, r.status_code)
r = requests.post(f"{B}/api/v1/auth/api-keys/token", headers={"X-API-Key": k.get("key", "")}, verify=False); d = j(r)
check("API key exchanged for access token", r.status_code == 200 and "access_token" in d, (r.status_code, str(d)[:200]))
r = requests.get(f"{B}/api/v1/clients/", headers={"Authorization": f"Bearer {d.get('access_token')}"}, verify=False)
check("API key token accepted by core", r.status_code == 200, r.status_code)
r = S.delete(f"{B}/api/v1/auth/api-keys/{k.get('id')}", headers=H)
check("API key revoked", r.status_code == 204, r.status_code)
r = requests.post(f"{B}/api/v1/auth/api-keys/token", headers={"X-API-Key": k.get("key", "")}, verify=False)
check("revoked API key refused", r.status_code == 401, r.status_code)

# ── Organisation and integrations
name = "E2E Org " + uuid.uuid4().hex[:6]
r = S.put(f"{B}/api/v1/settings/organization", headers=H, json={"name": name, "industry": "Testing", "address": {"city": "Leeds"}})
check("organisation details editable", r.status_code == 200, (r.status_code, r.text[:200]))
r = S.get(f"{B}/api/v1/settings/organization", headers=H); d = j(r)
check("organisation name persisted, not hardcoded", d.get("name") == name and "Example Client" not in r.text, str(d)[:200])
r = S.get(f"{B}/api/v1/settings/integrations", headers=H); d = j(r)
check("integrations list without secrets", r.status_code == 200 and len(d.get("items", [])) >= 5 and "PASSWORD=" not in r.text, (r.status_code, r.text[:200]))
r = S.get(f"{B}/api/v1/clients/crm-sync/status", headers=H)
check("CRM sync status", r.status_code == 200 and "configured" in j(r), (r.status_code, r.text[:200]))
r = S.post(f"{B}/api/v1/clients/crm-sync", headers=H)
check("CRM sync trigger answers (503 when not configured)", r.status_code in (200, 503), (r.status_code, r.text[:200]))

# ── Users: client admin, forced password change, MFA reset, custom roles
r = S.post(f"{B}/api/v1/clients/", headers=H, json={"name": "P4 Client " + uuid.uuid4().hex[:6]})
check("client created", r.status_code == 201, (r.status_code, r.text[:300]))
if r.status_code != 201: sys.exit(1)
cid = r.json()["id"]
tmp = "Tmp-" + uuid.uuid4().hex[:12] + "A1"
ca_email = f"ca-{uuid.uuid4().hex[:8]}@example.com"
r = S.post(f"{B}/api/v1/users/", headers=H, json={"email": ca_email, "password": tmp, "role": "CLIENT_ADMIN", "client_id": cid}); ca = j(r)
check("client admin created", r.status_code in (200, 201) and ca.get("must_change_password") is True, (r.status_code, str(ca)[:200]))
r = S.post(f"{B}/api/v1/users/", headers=H, json={"email": f"weak-{uuid.uuid4().hex[:6]}@example.com", "password": "weakpassword", "role": "OPERATOR", "client_id": cid})
check("user creation enforces password policy", r.status_code in (400, 422), r.status_code)
CA_PW = "Ca-" + uuid.uuid4().hex + "Z9"
cs, cat, ctotp, info = onboard(ca_email, tmp, CA_PW)
check("new user must change password, reuse refused", cat is not None and info.get("reuse_status") in (400, 422), info)
CH = {"Authorization": f"Bearer {cat}"}

op_email = f"op-{uuid.uuid4().hex[:8]}@example.com"
r = cs.post(f"{B}/api/v1/users/", headers=CH, json={"email": op_email, "password": tmp, "role": "OPERATOR"}); op = j(r)
check("client admin creates a user in own client", r.status_code in (200, 201) and op.get("client_id") == cid, (r.status_code, str(op)[:200]))
r = cs.post(f"{B}/api/v1/users/", headers=CH, json={"email": f"pa-{uuid.uuid4().hex[:6]}@example.com", "password": tmp, "role": "PLATFORM_ADMIN"})
check("client admin cannot create platform admin", r.status_code == 403, r.status_code)
r = cs.get(f"{B}/api/v1/users/", headers=CH, params={"page_size": 100}); emails = {u["email"] for u in j(r).get("items", [])}
check("client admin sees only own client's users", r.status_code == 200 and op_email in emails and ca_email in emails and not any(e.startswith("e2e") or "admin" in e for e in emails - {op_email, ca_email}), sorted(emails)[:10])
OP_PW = "Op-" + uuid.uuid4().hex + "Y8"
os_, oat, ototp, _ = onboard(op_email, tmp, OP_PW)
r = cs.post(f"{B}/api/v1/users/{op['id']}/reset-password", headers=CH); d = j(r)
check("client admin resets password", r.status_code == 200 and d.get("temporary_password"), (r.status_code, str(d)[:200]))
r = os_.get(f"{B}/api/v1/auth/me", headers={"Authorization": f"Bearer {oat}"})
check("password reset signs the user out", r.status_code == 401, r.status_code)
r = requests.post(f"{B}/api/v1/auth/login", json={"email": op_email, "password": d.get("temporary_password")}, verify=False)
check("reset password forces a change at sign-in", r.status_code == 200 and j(r).get("next_step") == "set_password", (r.status_code, r.text[:200]))
r = cs.post(f"{B}/api/v1/users/{ca['id']}/reset-password", headers=CH)
check("self password reset refused", r.status_code in (400, 403, 422), r.status_code)
r = S.post(f"{B}/api/v1/users/{ca['id']}/reset-mfa", headers=H)
check("platform admin resets a user's MFA", r.status_code == 200, (r.status_code, r.text[:200]))
r = cs.get(f"{B}/api/v1/auth/me", headers=CH)
check("MFA reset signs the user out", r.status_code == 401, r.status_code)
cs, cat, _, _ = None, None, None, None
time.sleep(31 - time.time() % 30)
s2 = requests.Session(); s2.verify = False
r = s2.post(f"{B}/api/v1/auth/login", json={"email": ca_email, "password": CA_PW}); d = j(r)
check("after MFA reset the user enrols again", d.get("next_step") == "mfa_setup", (r.status_code, str(d)[:200]))
ot = d.get("onboarding_token")
sec = j(s2.post(f"{B}/api/v1/auth/onboarding/mfa-setup", json={"onboarding_token": ot})).get("secret", "A" * 32)
d = j(s2.post(f"{B}/api/v1/auth/onboarding/mfa-verify", json={"onboarding_token": ot, "totp_code": pyotp.TOTP(sec).now()}))
cs, CH = s2, {"Authorization": f"Bearer {d.get('access_token')}"}
check("session lifetime follows the session timeout", d.get("access_token") and claims(d["access_token"])["exp"] - claims(d["access_token"])["iat"] <= 120 * 60, d.get("access_token") and claims(d["access_token"]))

r = cs.post(f"{B}/api/v1/users/custom-roles", headers=CH, json={"name": "Alerts only", "permissions": ["alerts:read"]}); role = j(r)
check("client admin creates a custom role", r.status_code == 201 and role.get("client_id") == cid, (r.status_code, str(role)[:200]))
r = cs.put(f"{B}/api/v1/users/{op['id']}/custom-role", headers=CH, json={"custom_role_id": role.get("id")})
check("custom role assigned", r.status_code == 200, (r.status_code, r.text[:200]))

# ── Audit access (least privilege)
r = cs.get(f"{B}/api/v1/audit/", headers=CH, params={"page_size": 100}); d = j(r)
check("client admin reads own client's audit entries only", r.status_code == 200 and all((i.get("tenant_id") in (cid, None)) for i in d.get("items", [])) and d.get("items"), (r.status_code, str(d)[:300]))
r = S.get(f"{B}/api/v1/audit/", headers=H)
check("platform admin reads the audit log", r.status_code == 200, r.status_code)

# ── GDPR
r = cs.get(f"{B}/api/v1/users/{op['id']}/data-export", headers=CH)
check("client admin exports a user's personal data", r.status_code == 200 and op_email in r.text, r.status_code)
r = cs.get(f"{B}/api/v1/users/me/data-export", headers=CH)
check("user downloads own data", r.status_code == 200 and ca_email in r.text, r.status_code)
r = cs.post(f"{B}/api/v1/users/{op['id']}/erase", headers=CH)
check("client admin erases a user", r.status_code == 200 and j(r).get("erased") is True, (r.status_code, r.text[:200]))
r = S.get(f"{B}/api/v1/users/{op['id']}", headers=H)
check("erased user anonymised", r.status_code == 200 and op_email not in r.text, (r.status_code, r.text[:200]))

# ── Operations: maintenance windows, on-call, groups, SMS policy
now = datetime.now(timezone.utc)
r = cs.post(f"{B}/api/v1/alerts/maintenance-windows", headers=CH, json={"client_id": cid, "name": "Patch night", "starts_at": now.isoformat(), "ends_at": (now + timedelta(hours=2)).isoformat()})
check("maintenance window created", r.status_code == 201 and j(r).get("active") is True, (r.status_code, r.text[:200]))
r = cs.get(f"{B}/api/v1/alerts/maintenance-windows", headers=CH)
check("maintenance windows listed", r.status_code == 200 and any(w["name"] == "Patch night" for w in j(r)), r.status_code)
r = cs.post(f"{B}/api/v1/alerts/oncall", headers=CH, json={"client_id": cid, "name": "Infra", "rotation_hours": 24, "starts_at": now.isoformat(), "members": [{"name": "Ada", "phone": "+447700900123"}, {"name": "Ben"}]})
check("on-call rotation created with current shift", r.status_code == 201 and (j(r).get("current") or {}).get("primary", {}).get("name") == "Ada", (r.status_code, r.text[:200]))
r = cs.get(f"{B}/api/v1/alerts/groups", headers=CH)
check("alert groups listed", r.status_code == 200 and "items" in j(r), r.status_code)
r = cs.post(f"{B}/api/v1/alerts/policies/", headers=CH, json={"client_id": cid, "name": "SMS critical", "severity_filter": "critical", "notify_channels": ["sms", "whatsapp", "email"]})
check("alert policy with SMS and WhatsApp", r.status_code == 201 and "sms" in j(r).get("notify_channels", []), (r.status_code, r.text[:200]))

# ── Report export
r = S.get(f"{B}/api/v1/reports/", headers=H, params={"page_size": 50})
done = [x for x in j(r).get("items", []) if x.get("status") == "completed"]
if done:
    rid = done[0]["id"]
    for fmt, ctype in (("json", "json"), ("csv", "csv"), ("xlsx", "spreadsheet")):
        r = S.get(f"{B}/api/v1/reports/{rid}/export", headers=H, params={"format": fmt, "section": "assets"})
        check(f"report export {fmt}", r.status_code == 200 and ctype in r.headers.get("content-type", ""), (r.status_code, r.headers.get("content-type"), r.text[:150]))
else:
    check("a completed report exists for export", False, j(r))

# ── Upload limit
r = S.get(f"{B}/api/v1/upload/limits", headers=H); d = j(r)
check("upload limit is 500 MB", r.status_code == 200 and d.get("max_upload_size_mb") == 500 and ".tar.gz" in d.get("diagnostic_extensions", []), (r.status_code, str(d)[:200]))
out = subprocess.run(["docker", "exec", PFX + "nginx", "sh", "-c", "grep -rh client_max_body_size /etc/nginx/ | sort -u"], capture_output=True, text=True).stdout
check("nginx body limit matches (500m)", "500m" in out.lower() or "500M" in out, out[:300])

# ── Frontend: QR code generated locally
r = requests.get(f"{B}/", verify=False)
csp = r.headers.get("content-security-policy", "")
check("CSP allows no third-party image host", "qrserver" not in csp and "img-src 'self' data: blob:" in csp, csp[:300])

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
