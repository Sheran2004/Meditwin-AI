"""The demo data script: it fills a separate demo laboratory, never touches the real one, refuses production, and removes everything it made."""
import os
import re
import subprocess
import sys
from pathlib import Path

from tests.conftest import hdr

API = "/api/v1"
BACKEND = Path(__file__).resolve().parents[1]


def _run(*args, env=None):
    e = {**os.environ, **(env or {})}
    return subprocess.run([sys.executable, "-m", "app.demo_data", *args], cwd=BACKEND, env=e, capture_output=True, text=True, timeout=240)


def _login(client, email, pw):
    r = client.post(f"{API}/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return hdr(r.json())


def test_demo_laboratory_is_realistic_isolated_and_removable(client, admin):
    real_users_before = len(client.get(f"{API}/admin/users", headers=admin).json())
    _run("wipe")
    try:
        out = _run("seed")
        assert out.returncode == 0, out.stdout + out.stderr
        creds = {m.group(1): (m.group(2), m.group(3)) for m in re.finditer(r"^\s{2}(\w+)\s+(\S+@demo\.example\.com)\s+(\S+)$", out.stdout, re.M)}
        assert {"admin", "reception", "lab", "nurse", "radiology", "patient1"} <= set(creds) and "mti_" in out.stdout
        assert all(email.endswith("@demo.example.com") for email, _ in creds.values())
        h = {k: _login(client, *creds[k]) for k in ("admin", "reception", "lab", "nurse", "patient1")}

        ov = client.get(f"{API}/analytics/overview", headers=h["admin"]).json()
        assert ov["people"]["patients"] == 24 and sum(ov["lab"]["orders_by_status"].values()) == 36 and ov["lab"]["orders_by_status"].get("released", 0) >= 15
        assert ov["lab"]["critical_results"] >= 1 and sum(ov["imaging"]["studies_by_status"].values()) == 8
        assert client.get(f"{API}/admin/ranges", headers=h["admin"]).json()["unconfirmed"] == 0                       # a demo is not covered in range warnings
        assert len(client.get(f"{API}/admin/users", headers=h["admin"]).json()) == 5 + 24

        work = client.get(f"{API}/lab/orders", headers=h["lab"]).json()
        assert {"ordered", "collected", "in_review", "released"} <= {o["status"] for o in work}
        assert any(o["version"] == 2 for o in work) and any(o["referring_doctor"] for o in work) and all(o["accession_no"].startswith("DEMO-") for o in work)
        box = client.get(f"{API}/lab/analyser-inbox", headers=h["lab"]).json()
        assert {"applied", "unmatched"} <= {m["status"] for m in box}
        rel = next(o for o in work if o["status"] == "released")
        pdf = client.get(f"{API}/lab/orders/{rel['id']}/report.pdf", headers=h["lab"])
        assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"

        board = client.get(f"{API}/vitals/board", headers=h["nurse"]).json()
        assert len(board) == 7 and {"high", "medium", "low"} & {r["news2_band"] for r in board}
        assert max(r["news2_score"] for r in board) >= 7

        s = client.get(f"{API}/billing/summary?days=30", headers=h["reception"]).json()
        assert float(s["invoiced"]) > 0 and float(s["collected"]) > 0 and float(s["outstanding"]) > 0
        states = {i["status"] for i in client.get(f"{API}/billing/invoices", headers=h["reception"]).json()}
        assert {"paid", "partial", "unpaid", "void"} <= states
        reqs = client.get(f"{API}/admin/privacy/requests?state=pending", headers=h["admin"]).json()
        assert len(reqs) == 1 and reqs[0]["retention"]["can_erase"] is False
        me = client.get(f"{API}/patients", headers=h["patient1"]).json()
        assert len(me) == 1 and client.get(f"{API}/patients/{me[0]['id']}/invoices", headers=h["patient1"]).status_code == 200

        # the real laboratory is untouched, and cannot see the demo
        assert len(client.get(f"{API}/admin/users", headers=admin).json()) == real_users_before
        assert all(not u["email"].endswith("@demo.example.com") for u in client.get(f"{API}/admin/users", headers=admin).json())
        assert not any(o["id"] == rel["id"] for o in client.get(f"{API}/lab/orders", headers=admin).json())

        again = _run("seed")
        assert again.returncode == 2 and "already exists" in again.stdout                                              # it never overwrites by accident
    finally:
        gone = _run("wipe")
    assert gone.returncode == 0
    assert client.post(f"{API}/auth/login", json={"email": creds["admin"][0], "password": creds["admin"][1]}).status_code == 401
    assert "demo" not in [o["slug"] for o in client.get(f"{API}/platform/orgs", headers=admin).json()]
    assert len(client.get(f"{API}/admin/users", headers=admin).json()) == real_users_before
    assert "no demo" in _run("wipe").stdout.lower()


def test_demo_data_refuses_to_run_in_production():
    out = _run("seed", env={"ENVIRONMENT": "production", "JWT_SECRET_KEY": "x" * 64})
    assert out.returncode == 3 and "REFUSING" in out.stdout
