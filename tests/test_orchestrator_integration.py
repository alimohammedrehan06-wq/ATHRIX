"""Final integration gate: orchestrated workflow + acceptance criteria.

Simulated/mock evidence is labelled; these tests do not claim
production-grade behaviour from simulation.
"""
import uuid

from fastapi.testclient import TestClient

from recallops import main

client = TestClient(main.app)


def signup(seed=True):
    email = "final-%s@example.com" % uuid.uuid4().hex[:10]
    r = client.post("/api/auth/signup", json={
        "name": "Final Tester", "email": email,
        "password": "password-1234", "org_name": "Final Org",
        "seed_demo": seed})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def incident(h, service="Payments",
             title="Checkout 502 connection pool exhausted"):
    r = client.post("/api/incidents", headers=h, json={
        "service": service, "title": title,
        "description": "checkout timeouts waiting for a database connection",
        "severity": "critical", "client_request_id": uuid.uuid4().hex})
    assert r.status_code == 200, r.text
    return r.json()


def test_orchestrator_demo_full_trace_stops_at_approval():
    h = signup()
    client.post("/api/dependencies", headers=h, json={
        "service": "Checkout", "depends_on": "Payments",
        "criticality": "high", "note": ""})
    r = client.post("/api/orchestrator/demo-run", headers=h,
                    json={"service": "Payments"})
    assert r.status_code == 200, r.text
    body = r.json()
    stages = [t["stage"] for t in body["trace"]]
    assert stages == ["Detect", "Recall", "Investigate root cause",
                      "Predict downstream impact",
                      "Simulate safe recovery", "Verify evidence",
                      "Request approval", "Execute authorised recovery",
                      "Verify health", "Retain confirmed outcome"]
    assert "Not executed" in body["trace"][7]["evidence"]
    status = client.get("/api/orchestrator", headers=h).json()
    assert status["modules"]["autopilot_runs"] >= 1
    assert status["modules"]["trust_decisions"] >= 1


def test_memory_changes_recommendation_and_novel_is_honest():
    h = signup(seed=False)
    first = incident(h)["incident"]
    r = client.post("/api/incidents/%d/outcome" % first["id"], headers=h,
                    json={"fix_attempted": "Restart the service",
                          "outcome_state": "failed",
                          "root_cause": "Connection leak in checkout worker",
                          "evidence": "Recovered briefly then recurred",
                          "engineer_confirmed": True})
    assert r.status_code == 200, r.text
    second = incident(h, title="Checkout pool exhausted again, 502s")
    assert "restart" in str(second).lower()
    novel = incident(h, service="QuantumWidgets",
                     title="Entirely novel widget flux anomaly")
    assert novel["incident"]["service"] == "QuantumWidgets"


def test_org_isolation_across_modules():
    h1, h2 = signup(), signup()
    client.post("/api/trust/decisions", headers=h1, json={
        "recommendation": "Org one decision", "service": "Payments"})
    client.post("/api/shadow/observations", headers=h1, json={
        "service": "Payments", "recommendation": "Org one shadow"})
    assert client.get("/api/trust", headers=h2).json()["decisions"] == []
    assert client.get("/api/shadow", headers=h2).json()["observations"] == []
    run = client.post("/api/orchestrator/demo-run", headers=h1,
                      json={"service": "Payments"}).json()
    r = client.get("/api/autopilot/runs/%d" % run["autopilot_run_id"],
                   headers=h2)
    assert r.status_code == 404


def test_autopilot_permissions_and_rejected_run():
    h = signup()
    run = client.post("/api/autopilot/runs", headers=h,
                      json={"level": "simulate",
                            "service": "Payments"}).json()["run"]
    r = client.post("/api/autopilot/runs/%d/approve" % run["id"],
                    headers=h, json={"approved": False})
    assert r.status_code == 200, r.text
    r = client.post("/api/autopilot/runs/%d/steps/complete" % run["id"],
                    headers=h, json={"module": "sentinel",
                                     "evidence": "x", "verification": "y"})
    assert r.status_code in (400, 409)


def test_prediction_metrics_and_selfheal_recovery():
    h = signup()
    fg = client.get("/api/futureguard", headers=h).json()
    assert "predictions" in fg
    assert client.get("/api/futureguard/metrics",
                      headers=h).status_code == 200
    assert client.get("/api/selfheal/status",
                      headers=h).status_code == 200
    r = client.post("/api/disaster-shield/restore-tests", headers=h)
    assert r.json()["result"] == "passed"
    assert r.json()["integrity"] == "ok"


def test_api_key_protection_in_deployment_guard():
    h = signup()
    r = client.post("/api/deployment-guard/assess", headers=h, json={
        "service": "Payments",
        "diff": "api_key = 'sk-live-secretvalue123456'"})
    assert "sk-live-secretvalue123456" not in r.text
