"""Authentication, authorisation and platform-security tests (real database)."""
from tests.conftest import PW, _email, hdr, login


def _register(client, email=None, pw=PW, **extra):
    return client.post("/api/v1/auth/register", json={"email": email or _email(), "password": pw, "full_name": "Test Person", "lab": "default", **extra})


def test_password_policy_and_patient_only_registration(client):
    assert _register(client, pw="short1A").status_code == 422
    assert _register(client, pw="alllowercase123").status_code == 422
    r = _register(client, role="admin")            # a client-supplied role must be ignored
    assert r.status_code == 201 and r.json()["role"] == "patient"


def test_duplicate_email(client):
    e = _email()
    assert _register(client, e).status_code == 201
    assert _register(client, e.upper()).status_code == 409


def test_lockout_after_repeated_failures(client):
    e = _email()
    _register(client, e)
    for _ in range(5):
        assert client.post("/api/v1/auth/login", json={"email": e, "password": "Wrong-Pass-1"}).status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": e, "password": PW})      # correct password, but locked
    assert r.status_code == 429


def test_unknown_email_and_wrong_password_look_identical(client):
    e = _email()
    _register(client, e)
    a = client.post("/api/v1/auth/login", json={"email": e, "password": "Wrong-Pass-1"})
    b = client.post("/api/v1/auth/login", json={"email": _email(), "password": "Wrong-Pass-1"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_login_rate_limit(client):
    codes = [client.post("/api/v1/auth/login", json={"email": _email(), "password": "Whatever-1"}).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429


def test_refresh_rotation_and_reuse_detection(client):
    e = _email()
    _register(client, e)
    a = login(client, e)
    b = client.post("/api/v1/auth/refresh", json={"refresh_token": a["refresh_token"]})
    assert b.status_code == 200
    reuse = client.post("/api/v1/auth/refresh", json={"refresh_token": a["refresh_token"]})   # old token replayed
    assert reuse.status_code == 401
    after = client.post("/api/v1/auth/refresh", json={"refresh_token": b.json()["refresh_token"]})
    assert after.status_code == 401                 # the whole session family was revoked


def test_logout_revokes_refresh_token(client):
    e = _email()
    _register(client, e)
    t = login(client, e)
    assert client.post("/api/v1/auth/logout", json={"refresh_token": t["refresh_token"]}).status_code == 204
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401


def test_access_token_cannot_be_used_as_refresh(client):
    e = _email()
    _register(client, e)
    t = login(client, e)
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": t["access_token"]}).status_code == 401


def test_staff_must_change_temporary_password_first(client, admin):
    e = _email("nurse")
    r = client.post("/api/v1/admin/users", json={"email": e, "full_name": "New Nurse", "role": "nurse"}, headers=admin)
    temp = r.json()["temporary_password"]
    t = login(client, e, temp)
    h = hdr(t)
    assert client.get("/api/v1/auth/me", headers=h).status_code == 200
    blocked = client.get("/api/v1/patients", headers=h)
    assert blocked.status_code == 403 and "Password change" in blocked.json()["detail"]
    assert client.post("/api/v1/auth/change-password", json={"current_password": temp, "new_password": "weak"}, headers=h).status_code == 422
    assert client.post("/api/v1/auth/change-password", json={"current_password": temp, "new_password": PW}, headers=h).status_code == 204
    assert client.get("/api/v1/patients", headers=hdr(login(client, e))).status_code == 200


def test_role_isolation(client, staff, patient, admin):
    # patient cannot reach admin or staff tools
    assert client.get("/api/v1/admin/users", headers=patient["h"]).status_code == 403
    assert client.post("/api/v1/lab/orders", json={"patient_id": patient["id"], "panels": ["CBC"]}, headers=patient["h"]).status_code == 403
    assert client.post("/api/v1/imaging/studies", json={"patient_id": patient["id"], "modality": "xray", "body_part": "chest"}, headers=patient["h"]).status_code == 403
    # staff roles are limited to their job
    assert client.get("/api/v1/admin/audit", headers=staff["nurse"]).status_code == 403
    assert client.get("/api/v1/analytics/overview", headers=staff["lab_tech"]).status_code == 403
    assert client.post(f"/api/v1/patients/{patient['id']}/vitals", json={"heart_rate": 70}, headers=staff["reception"]).status_code == 403
    assert client.post("/api/v1/admin/users", json={"email": _email(), "full_name": "X Y", "role": "patient"}, headers=admin).status_code == 422


def test_patient_cannot_read_another_patient(client, patient, staff):
    other_email = _email("other")
    client.post("/api/v1/auth/register", json={"email": other_email, "password": PW, "full_name": "Other Person", "lab": "default"})
    oh = hdr(login(client, other_email))
    prof = client.post("/api/v1/patients", json={"gender": "male"}, headers=oh)
    assert prof.status_code == 201
    assert client.get(f"/api/v1/patients/{patient['id']}", headers=oh).status_code == 403
    assert client.get(f"/api/v1/patients/{patient['id']}/vitals", headers=oh).status_code == 403
    assert client.get(f"/api/v1/patients/{patient['id']}/lab/orders", headers=oh).status_code == 403
    assert len(client.get("/api/v1/patients", headers=oh).json()) == 1          # list shows only themselves


def test_unauthenticated_requests_are_rejected(client):
    for path in ("/api/v1/patients", "/api/v1/lab/orders", "/api/v1/imaging/studies", "/api/v1/vitals/board", "/api/v1/admin/users"):
        assert client.get(path).status_code == 401


def test_security_headers_and_no_public_file_route(client):
    r = client.get("/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert client.get("/storage/reports/anything.pdf").status_code == 404      # v1 exposed uploads publicly; v2 must not


def test_admin_cannot_lock_themselves_out_and_actions_are_audited(client, admin):
    me = client.get("/api/v1/auth/me", headers=admin).json()
    assert client.patch(f"/api/v1/admin/users/{me['id']}", json={"is_active": False}, headers=admin).status_code == 409
    log = client.get("/api/v1/admin/audit?limit=50", headers=admin).json()
    assert any(row["action"] in ("user.create", "user.login") for row in log)


def test_deactivated_user_loses_access(client, admin):
    e = _email()
    _register(client, e)
    t = login(client, e)
    uid = client.get("/api/v1/auth/me", headers=hdr(t)).json()["id"]
    assert client.patch(f"/api/v1/admin/users/{uid}", json={"is_active": False}, headers=admin).status_code == 200
    assert client.get("/api/v1/auth/me", headers=hdr(t)).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401


def test_missing_or_legacy_stored_files_give_a_clear_error(client, staff, patient):
    """A DB row pointing at a file that is gone, outside storage, or not encrypted must not crash with a 500."""
    import pytest
    from app.services.storage import STORAGE_ROOT, load_decrypted
    with pytest.raises(FileNotFoundError):
        load_decrypted("reports/does-not-exist.enc")
    with pytest.raises(FileNotFoundError):
        load_decrypted("../../etc/passwd")
    legacy = STORAGE_ROOT / "reports"
    legacy.mkdir(parents=True, exist_ok=True)
    (legacy / "legacy_plain.pdf").write_bytes(b"%PDF-1.4 not encrypted")      # what v1 wrote
    with pytest.raises(FileNotFoundError):
        load_decrypted("/storage/reports/legacy_plain.pdf")
    with pytest.raises(FileNotFoundError):
        load_decrypted("reports/legacy_plain.pdf")
    (legacy / "legacy_plain.pdf").unlink()


def test_health_endpoints(client):
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/health/ready").json() == {"status": "ready"}
