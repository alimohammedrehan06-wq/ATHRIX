"""Phase 7 QA: API end-to-end flow, measured performance bounds,
version consistency. Browser e2e is not available in this Linux
workspace (no Chromium); this is HTTP-level e2e through the real
FastAPI app and is labelled as such in the repair report."""
import time
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from recallops.main import VERSION, app

client = TestClient(app)
ROOT = Path(__file__).resolve().parent.parent


def test_api_e2e_complete_flow():
    email = f"e2e-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/api/auth/signup", json={
        "name": "E2E", "email": email, "password": "password-1234",
        "org_name": "E2E Org", "seed_demo": True})
    assert r.status_code == 200, r.text
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/bootstrap", headers=h).status_code == 200
    inc = client.post("/api/incidents", headers=h, json={
        "service": "Payments",
        "title": "Checkout 502 connection pool exhausted",
        "symptoms": "502s after deploy, pool exhausted",
        "severity": "critical"})
    assert inc.status_code == 200, inc.text
    iid = inc.json()["incident"]["id"]
    assert inc.json().get("diagnosis") is not None
    out = client.post(f"/api/incidents/{iid}/outcome", headers=h,
                      json={"fix_attempted": "Raised pool to 50",
                            "outcome_state": "verified_successful",
                            "root_cause": "pool too small",
                            "evidence": "error rate back to baseline",
                            "engineer_confirmed": True})
    assert out.status_code in (200, 201), out.text
    exp = client.get("/api/export/incidents?format=csv", headers=h)
    assert exp.status_code == 200
    assert client.get("/api/health").json()["version"] == "2.0.0"


def test_performance_bootstrap_and_incident_create():
    email = f"perf-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/api/auth/signup", json={
        "name": "Perf", "email": email,
        "password": "password-1234", "org_name": "Perf Org",
        "seed_demo": True})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    start = time.perf_counter()
    for _ in range(5):
        assert client.get("/api/bootstrap",
                          headers=h).status_code == 200
    avg_bootstrap = (time.perf_counter() - start) / 5
    start = time.perf_counter()
    assert client.post("/api/incidents", headers=h, json={
        "service": "Payments", "title": "Perf probe incident",
        "symptoms": "latency", "severity": "medium"}
    ).status_code == 200
    create_s = time.perf_counter() - start
    # Generous bounds for shared CI; exact measured values are
    # recorded in the repair report from a dedicated probe run.
    assert avg_bootstrap < 2.0, avg_bootstrap
    assert create_s < 5.0, create_s


def test_version_consistency():
    assert VERSION == "2.0.0"
    for rel in ("README.md", "START_HERE.md"):
        text = (ROOT / rel).read_text(errors="ignore")
        assert "4.0.0-athrix-enterprise" not in text, rel
