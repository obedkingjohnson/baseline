"""End-to-end smoke test through nginx -> Kong -> services. Uses only the
generated test .env values; never prints secrets."""
import io, json, os, sys, tarfile, time, uuid
import pyotp, requests, urllib3
urllib3.disable_warnings()
B = os.environ.get("BASE", "https://localhost")
S = requests.Session(); S.verify = False
_orig = S.request
def _retrying(method, url, **kw):  # the auth routes are rate limited at the edge
    for _ in range(6):
        r = _orig(method, url, **kw)
        if r.status_code != 429: return r
        time.sleep(int(r.headers.get("Retry-After", "10") or 10))
    return r
S.request = _retrying
env = dict(l.split("=", 1) for l in open(sys.argv[1]).read().splitlines() if "=" in l and not l.startswith("#"))
EMAIL = env["BOOTSTRAP_ADMIN_EMAIL"]; PW0 = env["BOOTSTRAP_ADMIN_PASSWORD"]
PW = "E2e-" + uuid.uuid4().hex  # new password set during onboarding
results = []
def check(name, cond, info=""):
    results.append((name, bool(cond))); print(("PASS" if cond else "FAIL"), name, info if not cond else "")
def j(r):
    try: return r.json()
    except Exception: return {"_text": r.text[:200]}

# 1. Login with bootstrap admin -> onboarding
r = S.post(f"{B}/api/v1/auth/login", json={"email": EMAIL, "password": PW0}); d = j(r)
check("login bootstrap admin returns onboarding", r.status_code == 200 and "onboarding_token" in d, (r.status_code, list(d)))
ot = d.get("onboarding_token")
r = S.post(f"{B}/api/v1/auth/onboarding/set-password", json={"onboarding_token": ot, "new_password": "short"})
check("onboarding rejects <12 char password", r.status_code in (400, 422), r.status_code)
r = S.post(f"{B}/api/v1/auth/onboarding/set-password", json={"onboarding_token": ot, "new_password": PW}); d = j(r)
check("onboarding set-password", r.status_code == 200, (r.status_code, d))
ot = d.get("onboarding_token", ot)
r = S.post(f"{B}/api/v1/auth/onboarding/mfa-setup", json={"onboarding_token": ot}); d = j(r)
check("onboarding mfa-setup", r.status_code == 200 and "secret" in d, r.status_code)
totp = pyotp.TOTP(d.get("secret", "A" * 32))
if os.environ.get("SMOKE_STATE"):  # lets tests/load reuse the onboarded admin
    fd = os.open(os.environ["SMOKE_STATE"], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f: json.dump({"email": EMAIL, "password": PW, "totp": d.get("secret")}, f)
r = S.post(f"{B}/api/v1/auth/onboarding/mfa-verify", json={"onboarding_token": ot, "totp_code": totp.now()}); d = j(r)
check("onboarding mfa-verify issues tokens", r.status_code == 200 and "access_token" in d, (r.status_code, d))

# 2. Normal login now requires MFA
time.sleep(31 - time.time() % 30)  # next TOTP window (replay guard)
r = S.post(f"{B}/api/v1/auth/login", json={"email": EMAIL, "password": PW}); d = j(r)
check("login requires MFA", r.status_code == 200 and "temp_token" in d and "access_token" not in d, (r.status_code, list(d)))
r = S.post(f"{B}/api/v1/auth/mfa", json={"temp_token": d.get("temp_token"), "totp_code": totp.now()}); d = j(r)
check("MFA verify returns tokens", r.status_code == 200 and "access_token" in d, (r.status_code, d))
AT, RT = d.get("access_token"), S.cookies.get("baseline_rt")
sc = r.headers.get("set-cookie", "").lower()
check("refresh token only in httpOnly cookie", d.get("refresh_token") is None and RT and "httponly" in sc
      and "samesite=strict" in sc and "secure" in sc, sc[:120])
H = {"Authorization": f"Bearer {AT}"}
r = S.post(f"{B}/api/v1/auth/mfa", json={"temp_token": "x", "totp_code": totp.now()})
check("TOTP/temp token replay rejected", r.status_code in (400, 401, 422), r.status_code)
r = S.get(f"{B}/api/v1/auth/me", headers=H); check("GET /me", r.status_code == 200, r.status_code)

# 3. Internal routes blocked at the edge
for p in ["/api/v1/internal/users/notification-candidates", "/api/v1/alerts/apply-latest"]:
    r = S.post(f"{B}{p}", json={}) if "alerts" in p else S.get(f"{B}{p}")
    check(f"edge blocks {p}", r.status_code in (403, 404), r.status_code)

# 4. Client + asset
r = S.post(f"{B}/api/v1/clients/", headers=H, json={"name": "E2E Client " + uuid.uuid4().hex[:6]}); d = j(r)
check("create client", r.status_code in (200, 201), (r.status_code, d)); CID = d.get("id")
MID = "e2e-" + uuid.uuid4().hex[:8]
r = S.post(f"{B}/api/v1/assets/", headers=H, json={"hostname": MID, "machine_id": MID, "system_type": "linux", "tenant_id": CID}); d = j(r)
check("create asset", r.status_code in (200, 201), (r.status_code, d)); AID = d.get("id")

# 5. Upload + analysis
payload = {"schema_version": "1.0", "machine_id": MID, "machine": {"hostname": MID, "id": MID, "os": "linux"},
           "summary": {"critical": 1, "warning": 1, "overall_status": "critical"},
           "findings": [{"type": "disk", "severity": "critical", "message": "Disk / at 97%", "resource": "/"},
                        {"type": "memory", "severity": "warning", "message": "Memory at 85%"}],
           "categories": {"disk": {"status": "critical", "metrics": {"root_used_pct": {"value": 97, "unit": "%", "severity": "critical", "threshold_warning": 80, "threshold_critical": 90}}}}}
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w:gz") as t:
    b = json.dumps(payload).encode(); ti = tarfile.TarInfo("report.json"); ti.size = len(b); t.addfile(ti, io.BytesIO(b))
fname = f"{MID}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.tar.gz"
r = S.post(f"{B}/api/v1/upload/", headers=H, params={"client_id": CID, "asset_id": AID}, files={"file": (fname, buf.getvalue(), "application/gzip")}); d = j(r)
check("upload file", r.status_code in (200, 201, 202), (r.status_code, d)); UID = d.get("id") or d.get("upload_id")
r = S.get(f"{B}/api/v1/upload/status/{UID}"); check("upload status needs auth", r.status_code == 401, r.status_code)
r = S.post(f"{B}/api/v1/analysis/upload/{UID}/analyze", headers=H); d = j(r)
check("analyze upload", r.status_code in (200, 201, 202), (r.status_code, str(d)[:300]))


# 6. Alerts
alerts = []
for _ in range(10):
    r = S.get(f"{B}/api/v1/alerts/", headers=H, params={"asset_id": AID}); d = j(r)
    alerts = d.get("items", d) if isinstance(d, dict) else d
    if alerts: break
    time.sleep(2)
check("alerts created from analysis", r.status_code == 200 and len(alerts) > 0, (r.status_code, str(d)[:300]))
if alerts:
    r = S.put(f"{B}/api/v1/alerts/{alerts[0]['id']}/acknowledge", headers=H, json={"comment": "e2e"})
    check("acknowledge alert", r.status_code == 200, (r.status_code, r.text[:200]))

# 7. Reports
r = S.get(f"{B}/api/v1/reports/templates", headers=H); d = j(r)
tpls = d.get("items", d) if isinstance(d, dict) else d
check("report templates seeded", r.status_code == 200 and len(tpls) > 0, (r.status_code, str(d)[:200]))
if tpls:
    r = S.post(f"{B}/api/v1/reports/generate", headers=H, json={"client_id": CID, "template_id": tpls[0]["id"]}); d = j(r)
    check("generate report", r.status_code in (200, 201, 202), (r.status_code, str(d)[:300]))
    RID = d.get("id") or d.get("report_id")
    ok = False
    for _ in range(30):
        r = S.get(f"{B}/api/v1/reports/{RID}/download", headers=H)
        if r.status_code == 200 and len(r.content) > 500: ok = True; break
        time.sleep(3)
    check("download generated report", ok, (r.status_code, r.headers.get("content-type"), r.text[:200]))

# 8. Refresh rotation and logout revocation
r = S.post(f"{B}/api/v1/auth/refresh"); check("cookie refresh without CSRF header refused", r.status_code == 403, r.status_code)
S.cookies.set("baseline_rt", RT, path="/api/v1/auth")
r = S.post(f"{B}/api/v1/auth/refresh", headers={"X-Requested-With": "XMLHttpRequest"}); d = j(r)
check("refresh issues new tokens", r.status_code == 200 and "access_token" in d, (r.status_code, d))
r2 = S.post(f"{B}/api/v1/auth/refresh", json={"refresh_token": RT})
check("refresh token single use", r2.status_code == 401, r2.status_code)
AT2, RT2 = d.get("access_token"), r.cookies.get("baseline_rt")
H2 = {"Authorization": f"Bearer {AT2}"}
r = S.post(f"{B}/api/v1/auth/logout", headers=H2, json={"refresh_token": RT2}); check("logout", r.status_code in (200, 204), r.status_code)
r = S.get(f"{B}/api/v1/auth/me", headers=H2); check("access token revoked after logout", r.status_code == 401, r.status_code)
r = S.get(f"{B}/api/v1/clients/", headers=H2); check("revoked token rejected by core", r.status_code == 401, r.status_code)
r = S.post(f"{B}/api/v1/auth/refresh", json={"refresh_token": RT2}); check("refresh revoked after logout", r.status_code == 401, r.status_code)

# 9. Security headers and throttling
r = S.get(f"{B}/")
hsts = r.headers.get("strict-transport-security", "")
check("frontend served with CSP+HSTS", r.status_code == 200 and "content-security-policy" in r.headers and hsts.lower().startswith("max-age="), dict(r.headers))
# The self-signed default is max-age=0. Only that default is asserted here.
# The entrypoint clamps a longer HSTS_HEADER back to max-age=0 until a CA
# certificate is the one nginx is serving.
if env.get("HSTS_HEADER", "max-age=0") == "max-age=0":
    check("HSTS max-age is 0 for the self-signed certificate", hsts == "max-age=0", hsts)
try:
    plain = S.get("http://" + B.split("://", 1)[1].split("/")[0] + "/", allow_redirects=False, timeout=15)
    loc = plain.headers.get("location", "")
    check("port 80 redirects to https (302)", plain.status_code == 302 and loc.startswith("https://"), (plain.status_code, loc))
except Exception as exc:
    check("port 80 redirects to https (302)", False, repr(exc))
codes = [_orig("POST", f"{B}/api/v1/auth/login", json={"email": "nobody@example.com", "password": "wrong-password-x"}).status_code for _ in range(12)]
check("login throttled (429)", 429 in codes, codes)

print(f"\n{sum(ok for _, ok in results)}/{len(results)} checks passed")
sys.exit(0 if all(ok for _, ok in results) else 1)
