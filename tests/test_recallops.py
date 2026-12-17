"""Local SQLite (temp database, see conftest.py) + mock-memory tests.
NO live Hindsight or Groq call is made anywhere in this suite."""
import json
import os
import pathlib
import re
import sys

os.environ["MEMORY_MODE"] = "mock"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from recallops.main import app  # noqa: E402
from recallops.seed_data import SEED_MEMORIES  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
client = TestClient(app)


def signup(email="a@example.com", org="Org A"):
    r = client.post("/api/auth/signup", json={
        "name": "A", "email": email, "password": "password-123", "org_name": org})
    assert r.status_code == 200, r.text
    return r.json()


def hdr(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def a():
    return signup()


def test_config_sqlite_data_and_mock_memory_banner():
    c = client.get("/api/config").json()
    assert c["data_mode"] == "sqlite" and "xano_free_limit" not in c
    # Real data needs no banner; mock memory still gets one.
    assert "MOCK MEMORY" in c["banner"] and "NOT Hindsight" in c["banner"]
    assert len(c["scenarios"]) == 5
    assert c["service_status"]["data"]["verified"] is True
    assert "xano_calls" not in c["service_status"]
    assert client.get("/api/health").json()["ok"]


def test_auth_required_and_bad_login():
    assert client.get("/api/bootstrap").status_code == 401
    assert client.post("/api/auth/login", json={
        "email": "a@example.com", "password": "wrong-password"}).status_code == 401


def test_signup_seeds_and_bootstrap(a):
    assert a["seed"]["created"] == len(SEED_MEMORIES) == 78
    b = client.get("/api/bootstrap", headers=hdr(a["token"])).json()
    assert len(b["memories"]) == 78 and b["organisation"]["name"] == "Org A"
    assert b["observations"]["is_hindsight"] is False
    assert all(m["simulated"] for m in b["memories"])
    # idempotent bulk seed
    again = client.post("/api/seed-demo", headers=hdr(a["token"])).json()
    assert again == {"created": 0, "skipped": 78}


def test_false_fix_diagnosis_compare_and_outcome(a):
    r = client.post("/api/incidents/inject", headers=hdr(a["token"]),
                    json={"scenario_id": "false_fix_live"}).json()
    d = r["diagnosis"]
    assert d["has_relevant_history"] and d["arc"] == "false_fix"
    assert any("Restart the database" in x["fix"] for x in d["do_not_do"])
    assert d["evidence"] and d["guardrail"]["auto_execute"] is False
    assert r["compare"]["memory_off"]["memory_used"] is False
    out = client.post(f"/api/incidents/{r['incident']['id']}/outcome",
                      headers=hdr(a["token"]), json={
                          "fix_attempted": "Close leaked connections",
                          "outcome": "worked", "root_cause": "Connection leak",
                          "engineer_confirmed": True,
                          "evidence": "Pool back to normal; checkout succeeding"})
    assert out.status_code == 200, out.text
    body = out.json()
    assert body["memory"]["source"] == "live-outcome"
    assert body["incident"]["status"] == "resolved"
    assert body["timeline_event"]["kind"] == "memory_retained"


def test_novel_and_deploy_risk_and_benchmark(a):
    r = client.post("/api/incidents/inject", headers=hdr(a["token"]),
                    json={"scenario_id": "novel_live"}).json()
    assert r["diagnosis"]["has_relevant_history"] is False
    risk = client.post("/api/deploys/risk-check", headers=hdr(a["token"]), json={
        "service": "Orders",
        "change": "Deploy Orders with http-lib upgraded from 2.4 to 3.0"}).json()
    assert risk["has_relevant_history"] and risk["risk_level"] in ("high", "medium")
    bench = client.get("/api/benchmark", headers=hdr(a["token"])).json()
    assert bench["memory_on"]["total"] == 26 and bench["provider"] == "mock"
    assert bench["novel_cases"]["total"] == 4 and "NOT Hindsight" in bench["note"]


def test_tenant_isolation(a):
    b = signup("b@example.com", "Org B")
    boot_b = client.get("/api/bootstrap", headers=hdr(b["token"])).json()
    assert boot_b["incidents"] == [] and boot_b["timeline"] == []
    inc_a = client.get("/api/bootstrap", headers=hdr(a["token"])).json()["incidents"][0]
    # Org B cannot record an outcome on Org A's incident (404, not a leak).
    r = client.post(f"/api/incidents/{inc_a['id']}/outcome", headers=hdr(b["token"]),
                    json={"fix_attempted": "x", "outcome": "worked", "root_cause": "y",
                          "engineer_confirmed": True, "evidence": "checked"})
    assert r.status_code == 404
    assert client.get("/api/bootstrap", headers=hdr("forged-token")).status_code == 401


def test_custom_redaction_and_dangerous_guardrail(a):
    r = client.post("/api/incidents", headers=hdr(a["token"]), json={
        "service": "Payments", "title": "Odd", "symptoms": "api_key=supersecret123 leaked",
        "logs": ["Authorization: Bearer abcdef123456"]}).json()
    assert "supersecret123" not in json.dumps(r) and "abcdef123456" not in json.dumps(r)
    bad = client.post(f"/api/incidents/{r['incident']['id']}/outcome",
                      headers=hdr(a["token"]), json={
                          "fix_attempted": "Drop the users table", "outcome": "worked",
                          "root_cause": "x"})
    assert bad.status_code == 400


def test_local_entrypoint_sqlite_and_no_secrets():
    assert "from recallops.main import app" in (ROOT / "app.py").read_text()
    assert (ROOT / ".python-version").read_text().strip() == "3.12"
    code = "\n".join(q.read_text() for q in (ROOT / "recallops").glob("*.py"))
    assert "sqlite3" in code and "sqlalchemy" not in code.lower()
    for gone in ("xano", "DATA_MODE", "DATABASE_URL", "psycopg"):
        assert gone not in code.lower() if gone == "xano" else gone not in code
    dist = "\n".join(q.read_text() for q in (ROOT / "dist").iterdir())
    assert not re.search(r"(sk|hsk|gsk)-[A-Za-z0-9_-]{8,}|HINDSIGHT_API_KEY\s*=\s*\S",
                         dist)
    assert "xano" not in dist.lower()
    req = (ROOT / "requirements.txt").read_text()
    assert "fastapi==0.168.1" in req and "psycopg" not in req
    assert "*.db" in (ROOT / ".gitignore").read_text()

def test_frontend_served_and_no_polling():
    r = client.get("/")
    assert r.status_code == 200 and "PROJECT-K" in r.text
    js = (ROOT / "dist/app.js").read_text() + (ROOT / "dist/api.js").read_text()
    assert "setInterval" not in js and "Promise.all" not in js
    assert "sessionStorage" not in js and "projectk_csrf" in js  # HttpOnly cookie session
