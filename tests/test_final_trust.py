"""Final Trust Upgrade acceptance tests (section 9)."""
import uuid

from fastapi.testclient import TestClient

from recallops import main

client = TestClient(main.app)


def signup(seed=True):
    email = "trust-%s@example.com" % uuid.uuid4().hex[:10]
    r = client.post("/api/auth/signup", json={
        "name": "Trust Tester", "email": email,
        "password": "password-1234", "org_name": "Trust Org",
        "seed_demo": seed})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def test_schema_v8():
    info = main.store.schema_info()
    assert info["schema_version"] == 8
    assert info["table_count"] == 49


def test_memory_governance_correction_preserves_original():
    h = signup()
    view = client.get("/api/memory-governance", headers=h).json()
    assert view["categories"]["incidents"] >= 1
    assert "never silently modified" in view["history_rule"]
    r = client.post("/api/memory-governance/corrections", headers=h, json={
        "incident_id": 1, "original_belief": "Restart fixed it",
        "corrected_belief": "Restart was temporary; leak was root cause",
        "reason": "Recurrence evidence"})
    assert r.status_code == 201, r.text
    assert r.json()["original_preserved"] is True


def test_zero_trust_admin_only_and_unauthenticated_rejected():
    h = signup()
    assert client.get("/api/zero-trust", headers=h).status_code == 200
    fresh = TestClient(main.app)
    for path in ("/api/zero-trust", "/api/memory-governance",
                 "/api/uncertainty", "/api/global-intelligence",
                 "/api/offline-resilience", "/api/customer-trust-report"):
        assert fresh.get(path).status_code in (401, 403), path


def test_uncertainty_categories_no_percentages():
    h = signup()
    view = client.get("/api/uncertainty", headers=h).json()
    assert "No relevant history" in view["categories"]
    assert "No arbitrary percentages" in view["note"]
    for svc in view["services"]:
        assert svc["category"] in view["categories"]


def test_global_intelligence_sharing_disabled_import_redacted():
    h = signup()
    view = client.get("/api/global-intelligence", headers=h).json()
    assert "disabled" in view["cross_company_sharing"]
    r = client.post("/api/global-intelligence/imports", headers=h, json={
        "kind": "postmortem", "title": "Payments postmortem",
        "content": "Fix failed. api_key = 'sk-live-secretvalue123456'"})
    assert r.status_code == 201, r.text
    assert r.json()["shared"] is False
    assert "sk-live-secretvalue123456" not in str(
        client.get("/api/global-intelligence", headers=h).json())


def test_offline_resilience_states_distinct():
    h = signup()
    view = client.get("/api/offline-resilience", headers=h).json()
    assert view["states"] == ["local", "queued", "remote-confirmed"]
    assert "never presented as real Hindsight" in view["note"]


def test_customer_trust_report_json_and_pdf():
    h = signup()
    report = client.get("/api/customer-trust-report", headers=h).json()
    assert "No certification" in report["scope"]
    assert report["limitations"]
    r = client.get("/api/customer-trust-report.pdf", headers=h)
    assert r.status_code == 200
    assert r.content.startswith(b"%PDF")
    assert b"ATHRIX Customer Trust Report" in r.content


def test_one_click_demo_controls_deterministic_simulated():
    h = signup()
    r = client.post("/api/demo/start", headers=h, json={})
    assert r.status_code == 201, r.text
    demo = r.json()
    assert demo["mode"] == "simulated"
    assert len(demo["steps"]) == 14
    did = demo["id"]
    r = client.post("/api/demo/%d/control" % did, headers=h,
                    json={"action": "advance"})
    assert r.json()["step_index"] == 1
    r = client.post("/api/demo/%d/control" % did, headers=h,
                    json={"action": "pause"})
    assert r.json()["status"] == "paused"
    r = client.post("/api/demo/%d/control" % did, headers=h,
                    json={"action": "advance"})
    assert r.json()["step_index"] == 1  # paused: no advance
    r = client.post("/api/demo/%d/control" % did, headers=h,
                    json={"action": "reset"})
    assert r.json()["step_index"] == 0
    for _ in range(14):
        r = client.post("/api/demo/%d/control" % did, headers=h,
                        json={"action": "advance"})
    assert r.json()["status"] == "completed"
    other = signup()
    assert client.get("/api/demo/%d" % did,
                      headers=other).status_code == 404
