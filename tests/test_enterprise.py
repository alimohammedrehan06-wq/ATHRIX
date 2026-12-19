"""Enterprise Expansion: Trust/Governance/Shadow/Disaster/GameDay/
Business/Drift/Router/Connect/TimeMachine/Learning."""
from fastapi.testclient import TestClient  # noqa: E402

from recallops import enterprise, main  # noqa: E402

client = TestClient(main.app)


def _auth(email):
    r = client.post("/api/auth/signup", json={
        "name": "Enterprise Tester", "email": email,
        "password": "password-1234", "org_name": "Org " + email,
        "seed_demo": True})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


import uuid
H = _auth("ent-%s@example.com" % uuid.uuid4().hex[:8])
H2 = _auth("ent2-%s@example.com" % uuid.uuid4().hex[:8])


def test_schema_v7():
    info = main.store.schema_info()
    assert info["schema_version"] == 8
    assert info["table_count"] == 49
    for t in ("trust_decisions", "shadow_observations", "integrations"):
        assert t in info["tables"]


def test_trust_decision_challenge_outcome_and_isolation():
    r = client.post("/api/trust/decisions", headers=H, json={
        "recommendation": "Fix the Payments connection leak",
        "service": "Payments"})
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["evidence"]["verification"]["cited_incidents_exist"] is True
    assert d["evidence"]["confidence"] in ("low", "medium", "high")
    r = client.post("/api/trust/decisions/%d/challenge" % d["id"],
                    headers=H, json={"note": "What about the pool size?",
                                     "revised_recommendation": ""})
    assert r.json()["status"] == "challenged"
    r = client.post("/api/trust/decisions/%d/outcome" % d["id"],
                    headers=H, json={"outcome": "confirmed fix worked"})
    assert r.json()["status"] == "verified"
    other = client.get("/api/trust", headers=H2).json()
    assert all(x["id"] != d["id"] for x in other["decisions"])


def test_governance_policy_admin_and_shadow_lifecycle():
    r = client.post("/api/governance/policies", headers=H, json={
        "action": "autopilot_approve", "required_role": "admin",
        "approvals_required": 1})
    assert r.status_code == 200, r.text
    gov = client.get("/api/governance", headers=H).json()
    assert gov["policies"] and "certification" in gov["note"]
    r = client.post("/api/shadow/observations", headers=H, json={
        "service": "Payments", "recommendation": "Warn on pool leak",
        "risk_level": "High"})
    sid = r.json()["id"]
    assert "disabled" in r.json()["production_execution"]
    r = client.post("/api/shadow/observations/%d/evaluate" % sid,
                    headers=H, json={"evaluation": "correct",
                                     "outcome_note": "incident followed"})
    assert r.json()["evaluation"] == "correct"
    shadow = client.get("/api/shadow", headers=H).json()
    assert shadow["accuracy_on_evaluated"] == 1.0


def test_disaster_shield_real_restore_test():
    r = client.post("/api/disaster-shield/restore-tests", headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["result"] == "passed"
    assert r.json()["integrity"] == "ok"
    view = client.get("/api/disaster-shield", headers=H).json()
    assert view["recoverable_claim"] is True
    assert "never because a file exists" in view["note"]


def test_gameday_scenario_and_evaluation():
    r = client.post("/api/game-day/sessions", headers=H,
                    json={"kind": "database", "service": "Payments"})
    assert r.status_code == 201, r.text
    assert r.json()["scenario_detail"]["simulated"] is True
    sid = r.json()["id"]
    r = client.post("/api/game-day/sessions/%d/complete" % sid, headers=H,
                    json={"answers": {"identified_quickly": True,
                                      "diagnosis_correct": True,
                                      "avoided_failed_fix": True}})
    assert 0 < r.json()["evaluation"]["score"] < 1


def test_business_impact_estimate_labelled():
    client.post("/api/business-impact/profiles", headers=H, json={
        "service": "Payments", "business_function": "Checkout payments",
        "hourly_value_estimate": 5000, "currency": "USD"})
    view = client.get("/api/business-impact", headers=H).json()
    assert "never a confirmed loss" in view["note"]
    assert view["profiles"]


def test_drift_watch_detects_and_requires_approval():
    r = client.post("/api/drift-watch/observations", headers=H, json={
        "component": "Payments", "expected": "pool=50",
        "observed": "pool=10"})
    assert r.json()["drifted"] is True
    assert "never overwritten" in r.json()["note"]


def test_router_sensitivity_and_fallback():
    r = client.post("/api/router/route", headers=H, json={
        "task_type": "root_cause", "sensitivity": "restricted"})
    assert r.json()["provider"] == "local"
    decision = enterprise.route_task("root_cause", "internal", False)
    assert decision["fallback_used"] is True
    assert decision["provider"] == "local"


def test_connect_never_claims_connection():
    r = client.post("/api/connect/integrations", headers=H, json={
        "provider": "GitHub", "kind": "github"})
    assert r.json()["status"] == "not_connected"
    iid = r.json()["id"]
    r = client.post("/api/connect/integrations/%d/disconnect" % iid,
                    headers=H)
    assert r.json()["status"] == "disconnected"


def test_time_machine_and_learning_score():
    r = client.post("/api/incidents", headers=H, json={
        "service": "Payments", "title": "Checkout pool exhausted",
        "description": "timeouts waiting for a database connection",
        "severity": "critical",
        "client_request_id": uuid.uuid4().hex})
    assert r.status_code == 200, r.text
    iid = r.json()["incident"]["id"]
    r = client.get("/api/time-machine/%d" % iid, headers=H)
    assert r.status_code == 200, r.text
    assert "known_then" in r.json() and "learned_later" in r.json()
    assert client.get("/api/time-machine/999999",
                      headers=H).status_code == 404
    score = client.get("/api/learning-score", headers=H).json()
    assert score["sample_sizes"]["incidents"] >= 1
    assert "No fabricated metrics" in score["note"]


def test_enterprise_routes_require_auth():
    fresh = TestClient(main.app)
    for path in ("/api/trust", "/api/governance", "/api/shadow",
                 "/api/disaster-shield", "/api/game-day",
                 "/api/business-impact", "/api/drift-watch", "/api/router",
                 "/api/connect", "/api/learning-score"):
        assert fresh.get(path).status_code in (401, 403), path
