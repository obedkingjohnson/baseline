"""Recipients drop alert email for users who objected in the consent ledger."""
import asyncio

from services.shared import testing


def test_withdrawn_alert_email_is_not_sent():
    from app.services import recipient_service as rs

    cid = "11111111-1111-1111-1111-111111111111"

    def handler(req):
        return 200, {"items": [
            {"id": "u1", "email": "keep@example.com", "role": "CLIENT_ADMIN", "client_id": cid,
             "consents": {"alert_email": True}},
            {"id": "u2", "email": "gone@example.com", "role": "CLIENT_ADMIN", "client_id": cid,
             "consents": {"alert_email": False}},
            {"id": "u3", "email": "legacy@example.com", "role": "CLIENT_ADMIN", "client_id": cid},
        ]}

    async def prefs(uid):
        return dict(rs._DEFAULT_PREFS)

    orig = rs._get_user_prefs
    rs._get_user_prefs = prefs
    try:
        with testing.fake_http(handler):
            out = asyncio.run(rs.resolve_recipients(cid))
    finally:
        rs._get_user_prefs = orig
    emails = {r.user_id: r.email for r in out}
    assert emails == {"u1": "keep@example.com", "u2": None, "u3": "legacy@example.com"}
