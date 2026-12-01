"""
Security surface checks that run over EVERY route, so a new endpoint cannot quietly ship without protection.

1. Without a login, every route except a short named list answers 401.
2. Tokens that are not access tokens (refresh, two-step 'mfa' token, garbage) never open a route.
3. Authorization matrix: every route is called with a token of each role. 403/401 means 'denied', anything else 'allowed'.
   The result is compared with tests/auth_matrix.json. If you add or change an endpoint the test fails and shows the difference:
   read it (is this role meant to reach this route?) and then refresh the file:  UPDATE_MATRIX=1 pytest tests/test_security_surface.py
4. No route crashes (HTTP 500) when called with an unknown id and an empty body.
"""
import json
import os
import uuid
from pathlib import Path

from app.core.security import create_mfa_token
from app.main import app
from tests.conftest import PW, _email, hdr, login

API = "/api/v1"
MATRIX = Path(__file__).parent / "auth_matrix.json"
ROLES = ["nurse", "reception", "lab_tech", "radiology_tech", "patient", "admin"]

# Routes that are open on purpose (they do their own checking: passwords, one-time links, instrument keys, rate limits).
OPEN = {
    ("GET", "/health"), ("GET", "/health/ready"),
    ("POST", f"{API}/auth/register"), ("POST", f"{API}/auth/login"), ("POST", f"{API}/auth/refresh"), ("POST", f"{API}/auth/mfa/verify"),
    ("POST", f"{API}/auth/logout"), ("POST", f"{API}/auth/forgot-password"), ("POST", f"{API}/auth/reset-password"), ("POST", f"{API}/auth/verify-email"), ("POST", f"{API}/auth/resend-verification"),
    ("GET", f"{API}/public/verify/{{order_id}}/{{code}}"), ("GET", f"{API}/public/privacy-notice"),
}
# Skipped in the matrix because calling them changes the caller's own session.
SKIP_MATRIX = {("POST", f"{API}/auth/logout")}


def _routes():
    """Every method+path, taken from the OpenAPI schema (framework versions differ in how they list routes; the schema is complete)."""
    out = []
    for path, ops in app.openapi()["paths"].items():
        for method in ops:
            if method.upper() in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                out.append((method.upper(), path))
    assert len(out) >= 100, "The route list looks too short: the security checks would be meaningless"
    return sorted(out)


def _fill(path: str) -> str:
    out = path
    for part in [p for p in path.split("/") if p.startswith("{")]:
        name = part.strip("{}").split(":")[0]
        out = out.replace(part, str(uuid.uuid4()) if "id" in name else "x1")
    return out


def _call(client, method, path, headers):
    kw = {"json": {}} if method in ("POST", "PUT", "PATCH") else {}
    return client.request(method, _fill(path), headers=headers, **kw)


def test_every_route_without_a_login_is_refused(client):
    open_but_unprotected, wrong = [], []
    for m, p in _routes():
        r = _call(client, m, p, {})
        if (m, p) in OPEN:
            assert r.status_code != 500, (m, p)
        elif r.status_code != 401:
            wrong.append((m, p, r.status_code))
    assert not wrong, f"These routes answer without a login: {wrong}"


def test_only_real_access_tokens_open_routes(client, staff):
    bad = {"Authorization": "Bearer not-a-token"}
    mfa = {"Authorization": "Bearer " + create_mfa_token("00000000-0000-0000-0000-000000000000", "admin")}
    samples = [("GET", f"{API}/auth/me"), ("GET", f"{API}/lab/orders"), ("GET", f"{API}/patients"), ("GET", f"{API}/admin/users"), ("GET", f"{API}/billing/invoices")]
    for h in (bad, mfa, {"Authorization": "Basic abc"}, {"Authorization": "Bearer "}):
        for m, p in samples:
            assert client.request(m, p, headers=h).status_code == 401, (m, p, h)
    # a refresh token is not an access token
    e = _email("reftok")
    client.post(f"{API}/auth/register", json={"email": e, "password": PW, "full_name": "Token Test", "lab": "default"})
    t = client.post(f"{API}/auth/login", json={"email": e, "password": PW}).json()
    assert client.get(f"{API}/auth/me", headers={"Authorization": "Bearer " + t["refresh_token"]}).status_code == 401
    assert client.get(f"{API}/auth/me", headers=hdr(t)).status_code == 200


def _tokens(client, admin):
    out = {"admin": admin}
    for role in ROLES:
        if role in out:
            continue
        if role == "patient":
            e = _email("mat")
            client.post(f"{API}/auth/register", json={"email": e, "password": PW, "full_name": "Matrix Patient", "lab": "default"})
            out[role] = hdr(login(client, e))
            continue
        e = _email(role)
        temp = client.post(f"{API}/admin/users", json={"email": e, "full_name": f"Matrix {role}", "role": role}, headers=admin).json()["temporary_password"]
        t = login(client, e, temp)
        client.post(f"{API}/auth/change-password", json={"current_password": temp, "new_password": PW}, headers=hdr(t))
        out[role] = hdr(login(client, e))
    return out


def test_authorization_matrix_and_no_route_crashes(client, admin):
    toks = _tokens(client, admin)
    got, crashes = {}, []
    for m, p in _routes():
        if (m, p) in OPEN or (m, p) in SKIP_MATRIX:
            continue
        row = {}
        for role in ROLES:
            r = _call(client, m, p, toks[role])
            if r.status_code >= 500:
                crashes.append((m, p, role, r.status_code))
            row[role] = "deny" if r.status_code in (401, 403) else "allow"
        got[f"{m} {p}"] = row
    assert not crashes, f"These routes crash (HTTP 5xx) with an unknown id and an empty body: {crashes}"
    if os.environ.get("UPDATE_MATRIX") == "1" or not MATRIX.exists():
        MATRIX.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n")
    want = json.loads(MATRIX.read_text())
    diff = {k: {"expected": want.get(k), "now": got.get(k)} for k in sorted(set(got) | set(want)) if got.get(k) != want.get(k)}
    assert not diff, "The permission matrix changed. If intended, run UPDATE_MATRIX=1 pytest tests/test_security_surface.py and review the diff in git:\n" + json.dumps(diff, indent=1)[:3000]
