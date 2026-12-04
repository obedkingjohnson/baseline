"""Log in as the admin that smoke.py onboarded (SMOKE_STATE file)."""
import json, os, time
import pyotp, requests, urllib3
urllib3.disable_warnings()
B = os.environ.get("BASE", "https://localhost")


def login(state_path=None):
    st = json.load(open(state_path or os.environ.get("SMOKE_STATE", "/tmp/baseline-smoke-state.json")))
    s = requests.Session(); s.verify = False
    for _ in range(6):
        time.sleep(31 - time.time() % 30)  # fresh TOTP window (replay guard)
        r = s.post(f"{B}/api/v1/auth/login", json={"email": st["email"], "password": st["password"]})
        if r.status_code == 429:
            time.sleep(int(r.headers.get("Retry-After", "10") or 10)); continue
        r = s.post(f"{B}/api/v1/auth/mfa", json={"temp_token": r.json()["temp_token"],
                                                 "totp_code": pyotp.TOTP(st["totp"]).now()})
        if r.status_code == 200:
            return s, r.json()["access_token"]
    raise SystemExit(f"login failed: {r.status_code}")
