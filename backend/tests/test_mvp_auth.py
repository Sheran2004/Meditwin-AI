"""Forgot password, e-mail verification, two-step verification (TOTP) and notifications."""
import re

import pytest

from app.ai import twilio_client
from app.core.config import settings
from app.services import mailer, mfa
from tests.conftest import PW, _email, hdr, login, run_sql

API = "/api/v1"


def _mail_to(addr: str, contains: str = "") -> dict:
    hits = [m for m in mailer.OUTBOX if m["to"] == addr and contains in m["subject"] + m["body"]]
    assert hits, f"no e-mail to {addr} containing {contains!r}; outbox={[(m['to'], m['subject']) for m in mailer.OUTBOX[-5:]]}"
    return hits[-1]


def _token_from(mail: dict) -> str:
    return re.search(r"token=([\w-]+)", mail["body"]).group(1)


def _staff(client, admin, role="nurse"):
    e = _email(role)
    temp = client.post(f"{API}/admin/users", json={"email": e, "full_name": f"Test {role}", "role": role}, headers=admin).json()["temporary_password"]
    t = login(client, e, temp)
    client.post(f"{API}/auth/change-password", json={"current_password": temp, "new_password": PW}, headers=hdr(t))
    return e


def _register(client, email):
    r = client.post(f"{API}/auth/register", json={"email": email, "password": PW, "full_name": "Self Registered", "lab": "default"})
    assert r.status_code == 201, r.text


# ---------------- forgot / reset password ----------------

def test_forgot_password_does_not_reveal_which_addresses_exist(client):
    e = _email("fp")
    _register(client, e)
    a = client.post(f"{API}/auth/forgot-password", json={"email": e})
    b = client.post(f"{API}/auth/forgot-password", json={"email": _email("ghost")})
    assert a.status_code == b.status_code == 202 and a.json() == b.json()
    assert not any(m["to"] for m in mailer.OUTBOX if "ghost" in m["to"])


def test_reset_password_link_works_once_and_signs_everyone_out(client):
    e = _email("rp")
    _register(client, e)
    old = login(client, e)
    client.post(f"{API}/auth/forgot-password", json={"email": e})
    token = _token_from(_mail_to(e, "Reset"))
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "weak"}).status_code == 422     # policy applies; link stays valid
    assert client.post(f"{API}/auth/reset-password", json={"token": "x" * 40, "new_password": "New-Passw0rd!1"}).status_code == 400
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "New-Passw0rd!1"}).status_code == 204
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "Another-Passw0rd!2"}).status_code == 400   # single use
    assert client.post(f"{API}/auth/login", json={"email": e, "password": PW}).status_code == 401
    assert login(client, e, "New-Passw0rd!1")["access_token"]
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": old["refresh_token"]}).status_code == 401           # old sessions revoked


def test_reset_link_expires_and_a_new_request_replaces_the_old_one(client):
    e = _email("rx")
    _register(client, e)
    client.post(f"{API}/auth/forgot-password", json={"email": e})
    first = _token_from(_mail_to(e, "Reset"))
    client.post(f"{API}/auth/forgot-password", json={"email": e})
    second = _token_from(_mail_to(e, "Reset"))
    assert first != second
    assert client.post(f"{API}/auth/reset-password", json={"token": first, "new_password": "New-Passw0rd!1"}).status_code == 400
    run_sql(f"UPDATE auth_tokens SET expires_at = now() - interval '1 minute' WHERE user_id = (SELECT id FROM users WHERE email = '{e}')")
    assert client.post(f"{API}/auth/reset-password", json={"token": second, "new_password": "New-Passw0rd!1"}).status_code == 400


def test_reset_unlocks_a_locked_account(client):
    e = _email("lk")
    _register(client, e)
    for _ in range(5):
        client.post(f"{API}/auth/login", json={"email": e, "password": "Wrong-Pass-1"})
    assert client.post(f"{API}/auth/login", json={"email": e, "password": PW}).status_code == 429
    client.post(f"{API}/auth/forgot-password", json={"email": e})
    assert client.post(f"{API}/auth/reset-password", json={"token": _token_from(_mail_to(e, "Reset")), "new_password": "New-Passw0rd!1"}).status_code == 204
    assert login(client, e, "New-Passw0rd!1")["access_token"]


def test_forgot_password_is_rate_limited(client):
    codes = [client.post(f"{API}/auth/forgot-password", json={"email": _email()}).status_code for _ in range(6)]
    assert codes[:5] == [202] * 5 and codes[5] == 429


# ---------------- e-mail verification ----------------

def test_email_verification_gate(client, admin, staff, monkeypatch):
    monkeypatch.setattr(settings, "REQUIRE_EMAIL_VERIFICATION", True)
    e = _email("ev")
    _register(client, e)
    blocked = client.post(f"{API}/auth/login", json={"email": e, "password": PW})
    assert blocked.status_code == 403 and "confirm your e-mail" in blocked.json()["detail"]
    token = _token_from(_mail_to(e, "Confirm"))
    assert client.post(f"{API}/auth/verify-email", json={"token": "y" * 40}).status_code == 400
    assert client.post(f"{API}/auth/verify-email", json={"token": token}).status_code == 204
    me = client.get(f"{API}/auth/me", headers=hdr(login(client, e))).json()
    assert me["email_verified"] is True
    # staff-created accounts are vouched for by the staff member, so they are not blocked
    assert login(client, _staff(client, admin, "reception"))["access_token"]
    # a new link on request
    e2 = _email("ev2")
    _register(client, e2)
    n = len([m for m in mailer.OUTBOX if m["to"] == e2])
    assert client.post(f"{API}/auth/resend-verification", json={"email": e2}).status_code == 202
    assert len([m for m in mailer.OUTBOX if m["to"] == e2]) == n + 1


# ---------------- two-step verification ----------------

@pytest.fixture()
def clock(monkeypatch):
    """A controllable clock for TOTP: a code can only be used once, so tests move time forward between uses."""
    import time
    now = [time.time()]
    monkeypatch.setattr(mfa, "current_step", lambda at=None: int((now[0] if at is None else at) // mfa.STEP))

    class Clock:
        def advance(self, seconds: int = 30):
            now[0] += seconds
    return Clock()


def _enrol(client, e, clock):
    t = login(client, e)
    h = hdr(t)
    assert client.post(f"{API}/auth/mfa/setup", json={"password": "Wrong-Pass-1"}, headers=h).status_code == 400
    s = client.post(f"{API}/auth/mfa/setup", json={"password": PW}, headers=h).json()
    assert s["otpauth_uri"].startswith("otpauth://totp/") and "<svg" in s["qr_svg"] and s["secret"] in s["otpauth_uri"]
    assert client.post(f"{API}/auth/mfa/enable", json={"code": "000000"}, headers=h).status_code == 400
    codes = client.post(f"{API}/auth/mfa/enable", json={"code": mfa.totp_now(s["secret"])}, headers=h).json()["recovery_codes"]
    clock.advance()
    return s["secret"], codes


def test_totp_matches_the_rfc_6238_test_vector():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"                       # ASCII "12345678901234567890" in base32
    assert mfa.totp_now(secret, now=59) == "287082"                  # RFC 6238 Appendix B: T=59 -> 94287082 (last 6 digits)
    assert mfa.totp_now(secret, now=1111111109) == "081804"
    assert mfa.verify_totp(secret, "287082", None, now=59) is not None and mfa.verify_totp(secret, "287083", None, now=59) is None


def test_mfa_login_flow_replay_recovery_and_lockout(client, admin, clock):
    e = _staff(client, admin, "nurse")
    secret, recovery = _enrol(client, e, clock)
    assert len(recovery) == 8 and recovery[0].count("-") == 1

    step1 = client.post(f"{API}/auth/login", json={"email": e, "password": PW}).json()
    assert step1["mfa_required"] is True and step1["access_token"] is None and step1["mfa_token"]
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {step1['mfa_token']}"}).status_code == 401          # the password alone gives nothing
    assert client.post(f"{API}/auth/mfa/verify", json={"mfa_token": "bad" * 10, "code": "123456"}).status_code == 401
    assert client.post(f"{API}/auth/mfa/verify", json={"mfa_token": step1["mfa_token"], "code": "000000"}).status_code == 401
    code = mfa.totp_now(secret)
    ok = client.post(f"{API}/auth/mfa/verify", json={"mfa_token": step1["mfa_token"], "code": code})
    assert ok.status_code == 200 and client.get(f"{API}/auth/me", headers=hdr(ok.json())).json()["mfa_enabled"] is True
    again = client.post(f"{API}/auth/login", json={"email": e, "password": PW}).json()
    assert client.post(f"{API}/auth/mfa/verify", json={"mfa_token": again["mfa_token"], "code": code}).status_code == 401      # the same code cannot be replayed
    assert client.post(f"{API}/auth/mfa/verify", json={"mfa_token": again["mfa_token"], "code": recovery[0]}).status_code == 200  # a recovery code works...
    third = client.post(f"{API}/auth/login", json={"email": e, "password": PW}).json()
    assert client.post(f"{API}/auth/mfa/verify", json={"mfa_token": third["mfa_token"], "code": recovery[0]}).status_code == 401  # ...exactly once
    for _ in range(5):
        client.post(f"{API}/auth/mfa/verify", json={"mfa_token": third["mfa_token"], "code": "111111"})
    assert client.post(f"{API}/auth/mfa/verify", json={"mfa_token": third["mfa_token"], "code": recovery[1]}).status_code == 429   # repeated wrong codes lock the account


def test_admin_can_reset_a_lost_authenticator_and_user_can_turn_it_off(client, admin, clock):
    e = _staff(client, admin, "lab_tech")
    _enrol(client, e, clock)
    uid = next(u["id"] for u in client.get(f"{API}/admin/users?q={e}", headers=admin).json())
    assert client.post(f"{API}/admin/users/{uid}/reset-mfa", headers=admin).json()["mfa_enabled"] is False
    assert client.post(f"{API}/auth/login", json={"email": e, "password": PW}).json()["mfa_required"] is False          # back to password only
    secret2, _ = _enrol(client, e, clock)
    step = client.post(f"{API}/auth/login", json={"email": e, "password": PW}).json()
    h = hdr(client.post(f"{API}/auth/mfa/verify", json={"mfa_token": step["mfa_token"], "code": mfa.totp_now(secret2)}).json())
    clock.advance()
    assert client.post(f"{API}/auth/mfa/disable", json={"password": PW, "code": "000000"}, headers=h).status_code == 400
    assert client.post(f"{API}/auth/mfa/disable", json={"password": "Wrong-Pass-1", "code": mfa.totp_now(secret2)}, headers=h).status_code == 400
    assert client.post(f"{API}/auth/mfa/disable", json={"password": PW, "code": mfa.totp_now(secret2)}, headers=h).status_code == 204
    assert client.post(f"{API}/auth/login", json={"email": e, "password": PW}).json()["mfa_required"] is False


def test_staff_must_enrol_when_the_lab_requires_it(client, admin, patient, monkeypatch, clock):
    e = _staff(client, admin, "reception")
    h = hdr(login(client, e))
    monkeypatch.setattr(settings, "REQUIRE_MFA_STAFF", True)
    assert client.get(f"{API}/auth/me", headers=h).json()["mfa_setup_required"] is True
    blocked = client.get(f"{API}/patients", headers=h)
    assert blocked.status_code == 403 and "two-step" in blocked.json()["detail"]
    assert client.get(f"{API}/patients", headers=patient["h"]).status_code == 200                  # patients are not forced
    s = client.post(f"{API}/auth/mfa/setup", json={"password": PW}, headers=h).json()
    assert client.post(f"{API}/auth/mfa/enable", json={"code": mfa.totp_now(s["secret"])}, headers=h).status_code == 200
    assert client.get(f"{API}/patients", headers=h).status_code == 200
    clock.advance()
    assert client.post(f"{API}/auth/mfa/disable", json={"password": PW, "code": mfa.totp_now(s["secret"])}, headers=h).status_code == 409


# ---------------- notifications ----------------

def _release_lab(client, staff, patient, value=6.5, ack=True):
    r = client.post(f"{API}/lab/orders", json={"patient_id": patient["id"], "panels": ["CBC"]}, headers=staff["reception"]).json()
    oid = r["id"]
    client.post(f"{API}/lab/orders/{oid}/collect", json={"confirm_name": "Asha Verma", "confirm_dob": "1985-03-10"}, headers=staff["lab_tech"])
    client.post(f"{API}/lab/orders/{oid}/scan", json={"accession_no": r["accession_no"]}, headers=staff["lab_tech"])
    client.put(f"{API}/lab/orders/{oid}/results", json={"results": [{"code": "HGB", "value": value, "unit": "g/dL"}]}, headers=staff["lab_tech"])
    assert client.post(f"{API}/lab/orders/{oid}/release", json={"summary": "ok", "acknowledge_critical": ack}, headers=staff["lab_tech"]).status_code == 200
    return oid


def test_patients_choose_how_to_be_told_and_messages_never_contain_results(client, staff, patient, admin, monkeypatch):
    prefs = f"{API}/auth/me/notifications"
    assert client.patch(prefs, json={"notify_sms": True}, headers=patient["h"]).status_code == 422                         # SMS needs a number
    assert client.patch(prefs, json={"phone": "98765", "notify_sms": True}, headers=patient["h"]).status_code == 422       # needs country code
    ok = client.patch(prefs, json={"phone": "+919876543210", "notify_email": True, "notify_sms": True, "notify_whatsapp": True}, headers=patient["h"])
    assert ok.status_code == 200 and ok.json()["notify_whatsapp"] is True

    sent = []
    monkeypatch.setattr(twilio_client, "send_whatsapp", lambda to, body: sent.append((to, body)) or "SM123")
    _release_lab(client, staff, patient, 6.5)

    mail = _mail_to(patient["email"], "ready")
    assert "Asha" not in mail["body"] and "6.5" not in mail["body"] and "Haemoglobin" not in mail["body"] and "/patient" in mail["body"]
    assert sent and "6.5" not in sent[0][1] and sent[0][0] == "+919876543210"
    log = client.get(f"{API}/admin/notifications", headers=admin).json()
    by_channel = {n["channel"]: n for n in log if n["template"] == "report_ready"}
    assert by_channel["whatsapp"]["status"] == "sent" and by_channel["email"]["status"] == "failed"          # no SMTP in tests
    assert by_channel["sms"]["status"] == "failed" and "Twilio" in by_channel["sms"]["error"]                    # not configured: recorded, release still succeeded
    assert "***" in by_channel["sms"]["to"] and "9876543210" not in str(log)

    # a corrected report sends a different message
    oid = _release_lab(client, staff, patient, 7.0)
    client.post(f"{API}/lab/orders/{oid}/amend", json={"reason": "Re-run on analyser, value changed"}, headers=staff["lab_tech"])
    client.post(f"{API}/lab/orders/{oid}/release", json={"summary": "ok", "acknowledge_critical": True}, headers=staff["lab_tech"])
    assert _mail_to(patient["email"], "corrected")

    # switching everything off stops messages
    client.patch(prefs, json={"phone": None, "notify_email": False, "notify_sms": False, "notify_whatsapp": False}, headers=patient["h"])
    n = len(mailer.OUTBOX)
    _release_lab(client, staff, patient, 12.0, ack=False)
    assert len(mailer.OUTBOX) == n


def test_reception_can_record_a_walk_in_patients_number_and_choices(client, staff):
    e = _email("walk")
    r = client.post(f"{API}/patients/register", headers=staff["reception"], json={"email": e, "full_name": "Walk In", "phone": "+919811112222", "notify_sms": True, "notify_whatsapp": True})
    assert r.status_code == 201, r.text
    assert client.post(f"{API}/patients/register", headers=staff["reception"], json={"email": _email("walk"), "full_name": "Bad Num", "phone": "12345"}).status_code == 422
    t = login(client, e, r.json()["temporary_password"])
    me = client.get(f"{API}/auth/me", headers=hdr(t)).json()
    assert me["phone"] == "+919811112222" and me["notify_sms"] and me["notify_whatsapp"] and not me["notify_email"] and me["email_verified"]
