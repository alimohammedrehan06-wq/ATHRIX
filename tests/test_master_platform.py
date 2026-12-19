"""Master Mission: 10 modules + Autopilot, phase-gated tests."""
import uuid

from fastapi.testclient import TestClient

from recallops import platform as P
from recallops.main import app

client = TestClient(app)


def signup(seed=True):
    email = f"master-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/api/auth/signup", json={
        "name": "Master Tester", "email": email,
        "password": "password-1234", "org_name": "Master Org",
        "seed_demo": seed})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def dep(h, service, depends_on):
    r = client.post("/api/dependencies", headers=h, json={
        "service": service, "depends_on": depends_on,
        "criticality": "high", "note": ""})
    assert r.status_code in (200, 201), r.text


# Phase 1: schema
def test_schema_v6_tables():
    from recallops import main
    info = main.store.schema_info()
    assert info["schema_version"] == 8
    assert info["table_count"] == 49


def test_unauthenticated_platform_routes_rejected():
    for path in ("/api/sentinel", "/api/digital-twin",
                 "/api/chaos-predictor", "/api/team-brain",
                 "/api/rootcause-dna", "/api/cost-guard",
                 "/api/commander", "/api/knowledge-graph",
                 "/api/quality-watch", "/api/autopilot"):
        assert client.get(path).status_code in (401, 403), path


# Phase 2: Sentinel / FutureGuard lifecycle
def test_sentinel_events_ack_and_suspicious_not_breach():
    h = signup()
    r = client.post("/api/sentinel/events", headers=h, json={
        "kind": "suspicious_login", "severity": "High",
        "title": "Login from new device", "detail": "review"})
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    body = client.get("/api/sentinel", headers=h).json()
    assert body["summary"]["confirmed_breaches"] == 0
    assert "does not claim a confirmed breach" in body["note"]
    assert any(e["id"] == eid for e in body["recorded_events"])
    r = client.post(f"/api/sentinel/events/{eid}/ack", headers=h)
    assert r.json()["status"] == "acknowledged"
    other = signup()
    assert client.post(f"/api/sentinel/events/{eid}/ack",
                       headers=other).status_code == 404


def test_sentinel_pure_auth_burst():
    audit = [{"action": "login_failed", "detail": "x"}] * 4
    out = P.sentinel_overview(audit, [])
    assert out["alerts"][0]["classification"] == "suspicious"
    assert out["summary"]["failed_logins"] == 4


def test_futureguard_prediction_lifecycle_and_metrics():
    h = signup()
    fg = client.get("/api/futureguard", headers=h).json()
    assert fg["predictions"], "seeded org should predict"
    svc = fg["predictions"][0]["service"]
    r = client.post("/api/futureguard/ack", headers=h,
                    json={"service": svc, "note": "watching"})
    assert r.status_code == 200, r.text
    r = client.post("/api/futureguard/outcome", headers=h, json={
        "service": svc, "outcome": "false_alarm",
        "engineer_confirmed": True, "note": "did not occur"})
    assert r.status_code == 200, r.text
    m = client.get("/api/futureguard/metrics", headers=h).json()
    assert m["disproved"] >= 1
    assert m["precision_on_decided"] is not None


# Phase 3: Graph / DNA / Team Brain
def test_knowledge_graph_nodes_edges_query():
    h = signup()
    dep(h, "Checkout", "Payments")
    body = client.get("/api/knowledge-graph", headers=h).json()
    assert body["nodes"] and body["edges"]
    assert body["counts"].get("service", 0) >= 2
    q = client.get("/api/knowledge-graph?query=Payments",
                   headers=h).json()
    assert any("Payments" in n["label"] for n in q["nodes"])


def test_rootcause_dna_correlation_not_causation():
    h = signup()
    body = client.get("/api/rootcause-dna", headers=h).json()
    assert "not proven causation" in body["note"]
    assert isinstance(body["clusters"], list)


def test_team_brain_note_search_and_isolation():
    h = signup()
    r = client.post("/api/team-brain/notes", headers=h, json={
        "kind": "decision", "title": "Pool sizing decision",
        "body": "Raise Payments pool after load test",
        "service": "Payments"})
    assert r.status_code == 200, r.text
    body = client.get("/api/team-brain?query=pool", headers=h).json()
    assert any("Pool sizing" in (k["title"] or "")
               for k in body["knowledge"])
    assert body["handover_summary"]["open_incidents"] >= 0
    other = signup()
    body2 = client.get("/api/team-brain?query=Pool%20sizing",
                       headers=other).json()
    assert not any("Pool sizing" in (k["title"] or "")
                   for k in body2["knowledge"])


# Phase 4: Twin / Chaos / Deployment Guard
def test_digital_twin_simulation_isolated_and_saved():
    h = signup()
    dep(h, "Checkout", "Payments")
    dep(h, "Payments", "OrdersDB")
    model = client.get("/api/digital-twin", headers=h).json()
    assert model["nodes"] and "cannot modify production" in \
        model["isolation"]
    r = client.post("/api/digital-twin/simulate", headers=h, json={
        "service": "OrdersDB",
        "failure_type": "db_connection_exhaustion"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["simulated"] is True
    affected = {a["service"] for a in
                body["after"]["potentially_affected"]}
    assert {"Payments", "Checkout"} <= affected
    assert body["recovery_strategies"]
    bad = client.post("/api/digital-twin/simulate", headers=h, json={
        "service": "OrdersDB", "failure_type": "nuke_prod"})
    assert bad.status_code == 422


def test_chaos_predictor_scenarios_no_prod_execution():
    h = signup()
    dep(h, "Checkout", "Payments")
    body = client.get("/api/chaos-predictor", headers=h).json()
    assert "No production chaos" in body["note"]
    for s in body["scenarios"]:
        assert s["suggested_simulation"]["where"].startswith(
            "Digital Twin")


def test_deployment_guard_risky_vs_safe_and_secret_redacted():
    h = signup()
    risky = client.post("/api/deployment-guard/assess", headers=h,
                        json={"service": "Payments", "diff":
                              "ALTER TABLE payments DROP TABLE x;\n"
                              "api_key = 'sk-live-secret-value-123456'\n"
                              "auth permission change"}).json()
    assert risky["risk_level"] in ("High", "Critical")
    assert "sk-live-secret-value-123456" not in str(risky)
    assert risky["rollback_recommendation"]
    safe = client.post("/api/deployment-guard/assess", headers=h,
                       json={"service": "DocsSite",
                             "diff": "fix typo in readme"}).json()
    assert safe["risk_level"] == "Low"
    listed = client.get("/api/deployment-guard", headers=h).json()
    assert len(listed["assessments"]) >= 2
    assert "not connected" in listed["integration"]


# Phase 5: Cost / Commander / Quality
def test_cost_guard_simulated_labelled_then_recorded():
    h = signup()
    body = client.get("/api/cost-guard", headers=h).json()
    assert body["simulated"] is True
    assert "SIMULATED" in body["note"]
    r = client.post("/api/cost-guard/observations", headers=h, json={
        "service": "Payments", "amount": 120.5})
    assert r.status_code == 200 and r.json()["simulated"] is False
    body = client.get("/api/cost-guard", headers=h).json()
    assert body["simulated"] is False
    assert any(s["service"] == "Payments" for s in body["services"])


def test_commander_tasks_lifecycle_and_summary():
    h = signup()
    r = client.post("/api/commander/tasks", headers=h, json={
        "title": "Verify pool fix", "assignee_email": "a@example.com"})
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    r = client.post(f"/api/commander/tasks/{tid}", headers=h,
                    json={"status": "acknowledged"})
    assert r.json()["status"] == "acknowledged"
    body = client.get("/api/commander", headers=h).json()
    assert body["management_summary"]
    assert any(t["id"] == tid for t in body["tasks"])
    other = signup()
    assert client.post(f"/api/commander/tasks/{tid}", headers=other,
                       json={"status": "done"}).status_code == 404


def test_quality_watch_checks_repeated_failure_recurrence():
    h = signup()
    for _ in range(2):
        r = client.post("/api/quality-watch/checks", headers=h, json={
            "name": "checkout-regression", "status": "fail",
            "service": "Payments", "detail": "pool timeout"})
        assert r.status_code == 200
    body = client.get("/api/quality-watch", headers=h).json()
    assert any(a["kind"] == "repeated_failure" for a in body["alerts"])
    assert isinstance(body["recurrences"], list)


# Phase 6: Autopilot
def test_autopilot_plan_levels_and_approval_gate():
    h = signup()
    r = client.post("/api/autopilot/runs", headers=h, json={
        "level": "recommend", "service": "Payments"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["cycle"].startswith("DETECT")
    modules = [s["module"] for s in body["run"]["steps"]]
    assert modules[0] == "sentinel" and modules[-1] == "retain"
    heal = next(s for s in body["run"]["steps"]
                if s["module"] == "self_heal")
    assert heal["action"] == "recommend_only"
    run_id = body["run"]["id"]
    r = client.post(f"/api/autopilot/runs/{run_id}/approve", headers=h,
                    json={"approved": True})
    assert r.json()["status"] == "approved"
    r = client.post(f"/api/autopilot/runs/{run_id}/steps/complete",
                    headers=h, json={"module": "sentinel",
                                     "evidence": "checked",
                                     "verification": "no breach"})
    assert r.status_code == 200
    step = next(s for s in r.json()["steps"]
                if s["module"] == "sentinel")
    assert step["status"] == "verified" and step["rollback"]


def test_autopilot_rejected_run_cannot_complete_steps():
    h = signup()
    run = client.post("/api/autopilot/runs", headers=h,
                      json={"level": "observe"}).json()["run"]
    client.post(f"/api/autopilot/runs/{run['id']}/approve", headers=h,
                json={"approved": False})
    r = client.post(f"/api/autopilot/runs/{run['id']}/steps/complete",
                    headers=h, json={"module": "sentinel"})
    assert r.status_code == 409
    other = signup()
    assert client.get(f"/api/autopilot/runs/{run['id']}",
                      headers=other).status_code == 404


def test_autopilot_approved_execution_still_allowlisted():
    plan = P.autopilot_plan("approved_execution")
    heal = next(s for s in plan["steps"] if s["module"] == "self_heal")
    assert heal["action"] == "execute_allowlisted"
    assert heal["requires_human_approval"] is True


# Pure logic guards
def test_cascade_cycle_safe():
    deps = [{"service": "A", "depends_on": "B"},
            {"service": "B", "depends_on": "A"}]
    out = P.cascade(deps, "A")
    assert [o["service"] for o in out] == ["B"]


def test_cost_forecast_uncertainty_labelled():
    out = P.cost_analysis(P.simulated_cost_observations(["Payments"]))
    assert out["simulated"] is True
    assert "±25%" in out["services"][0]["forecast_next_period"][
        "uncertainty"]
