"""PROJECT-K backend tests (PDF Sections 4/5/7/9/10). Temp local
SQLite + mock memory only — NO live Hindsight or Groq call anywhere."""
import json
import os
import pathlib
import sys
import uuid

os.environ["MEMORY_MODE"] = "mock"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from recallops.main import app  # noqa: E402

client = TestClient(app)


def hdr(t):
    return {"Authorization": f"Bearer {t}"}


def signup(email, seed=True):
    r = client.post("/api/auth/signup", json={
        "name": "Test Engineer", "email": email, "password": "password-123",
        "org_name": f"Org {email}", "seed_demo": seed})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def a():
    return signup("pk-a@example.com")


def make_incident(token, **over):
    body = {"service": "Payments", "title": "Checkout pool exhausted",
            "description": "Checkout requests time out waiting for a database "
                           "connection; idle sessions keep climbing.",
            "environment": "production", "severity": "critical",
            "occurred_at": "2026-12-16T10:30:00Z",
            "recent_change": "No deploy today",
            "log_excerpt": "ERROR pool 200/200\nWARN idle sessions climbing",
            "client_request_id": uuid.uuid4().hex}
    body.update(over)
    r = client.post("/api/incidents", headers=hdr(token), json=body)
    assert r.status_code == 200, r.text
    return r.json(), body


def test_rebrand_status_and_outcome_model():
    c = client.get("/api/config").json()
    assert c["product"] == "PROJECT-K" and c["codename"] == "RecallOps"
    assert [t["name"] for t in c["team"]] == [
        "Dasari Sumith", "Mohammad Rehan Ali", "G. Sree Satvik Reddy"]
    assert c["team"][0]["role"] == "Team Leader"
    assert [s["label"] for s in c["outcome_states"]] == [
        "Suggested", "Attempted", "Verified successful", "Failed",
        "Inconclusive"]
    s = client.get("/api/service-status").json()
    assert "xano_calls" not in s and s["backend"]["verified"] is True
    assert s["data_mode"] == "sqlite" and s["data"]["verified"] is True
    assert "persistent local SQLite" in s["data"]["note"]
    assert "NOT Hindsight" in s["memory"]["note"]
    assert client.get("/api/health").json()["product"] == "PROJECT-K"


def test_incident_fields_idempotency_and_analysis(a):
    r, body = make_incident(a["token"])
    inc = r["incident"]
    assert (inc["environment"], inc["severity"]) == ("production", "critical")
    assert inc["occurred_at"] == "2026-12-16T10:30:00Z"
    assert inc["created_by_name"] == "Test Engineer" and inc["status"] == "open"
    assert inc["updated_at_text"] == inc["created_at_text"]
    assert len(inc["logs"]) == 2 and inc["description"] == inc["symptoms"]
    assert r["duplicate"] is False
    # Same client_request_id -> same incident, no second record/timeline.
    again = client.post("/api/incidents", headers=hdr(a["token"]), json=body)
    assert again.json()["duplicate"] is True
    assert again.json()["incident"]["id"] == inc["id"]
    boot = client.get("/api/bootstrap", headers=hdr(a["token"])).json()
    assert sum(1 for i in boot["incidents"] if i["id"] == inc["id"]) == 1
    # Facts vs hypotheses vs suggestions, nothing invented.
    an = r["analysis"]
    assert {f["label"] for f in an["observed_facts"]} >= {"service", "severity"}
    assert all(f["source"] == "engineer_submitted" for f in an["observed_facts"])
    assert an["extracted_signals"]["error_lines"] == 1
    assert "not an AI-generated" in an["summary_source"]
    assert an["suggestions"][0]["state"] == "suggested"
    if an["hypotheses"]:
        assert "needs verification" in an["hypotheses"][0]["status"]
    for m in an["recalled_memories"]:
        assert m["outcome_state"] in ("verified_successful", "failed",
                                      "inconclusive")
        assert m["relevance"]["score_components"]  # actual evidence only
    # Analysis on demand for the existing incident (one bootstrap inside).
    d = client.post(f"/api/incidents/{inc['id']}/analysis",
                    headers=hdr(a["token"])).json()
    assert d["incident"]["id"] == inc["id"] and "diagnosis" in d
    assert client.get(f"/api/incidents/{inc['id']}",
                      headers=hdr(a["token"])).json()["notes"] == []
    assert client.get("/api/incidents/999999",
                      headers=hdr(a["token"])).status_code == 404


def test_seed_outcome_mapping_is_honest(a):
    boot = client.get("/api/bootstrap", headers=hdr(a["token"])).json()
    seed = [m for m in boot["memories"] if m["source"].startswith("seed")]
    assert len(seed) == 78
    for m in seed:
        assert m["simulated"] and m["confirmed_by_name"] is None
        if m["outcome"] == "temporary":
            assert m["outcome_state"] == "failed"  # never verified
        elif m["outcome"] == "worked":
            assert m["outcome_state"] == "verified_successful"
        elif m["outcome"] == "failed":
            assert m["outcome_state"] == "failed"
    assert boot["memory_stats"]["by_outcome_state"]
    assert "process-local" in boot["memory_activity"]["note"]


def test_validation_and_error_shape(a):
    bad = [
        {"severity": "urgent"}, {"environment": "prod"},
        {"occurred_at": "next Tuesday"}, {"title": "x" * 201},
        {"description": "", "symptoms": ""}, {"logs": "not-a-list"},
        {"logs": ["x" * 1001]}, {"client_request_id": "short"},
    ]
    for over in bad:
        body = {"service": "Payments", "title": "T", "description": "D", **over}
        r = client.post("/api/incidents", headers=hdr(a["token"]), json=body)
        assert r.status_code == 422, (over, r.text)
        assert r.json()["error_type"] == "validation" and r.json()["errors"]
    # Submitted input is never echoed back in validation errors.
    r = client.post("/api/incidents", headers=hdr(a["token"]), json={
        "service": "P", "title": "supersecretvalue" * 30, "description": "D"})
    assert r.status_code == 422 and "supersecretvalue" not in r.text
    assert client.post("/api/incidents", json={}).status_code == 422
    client.cookies.clear()  # drop the HttpOnly session cookie from signup
    assert client.get("/api/bootstrap").json()["error_type"] == "http"


def test_notes_actions_lifecycle_and_confirmation(a):
    r, _ = make_incident(a["token"], title="Lifecycle incident")
    iid = r["incident"]["id"]
    note = client.post(f"/api/incidents/{iid}/notes", headers=hdr(a["token"]),
                       json={"note": "Pool at 200/200; token=abc123secret"})
    assert note.status_code == 200 and "abc123secret" not in note.text
    assert note.json()["note"]["created_by_name"] == "Test Engineer"

    act = client.post(f"/api/incidents/{iid}/actions", headers=hdr(a["token"]),
                      json={"action_text": "Close leaked connections",
                            "state": "suggested", "source": "ai_suggestion"})
    assert act.json()["retained"] is False
    aid = act.json()["action"]["id"]
    assert act.json()["action"]["state_label"] == "Suggested"
    # Suggested cannot jump straight to a confirmed outcome.
    jump = client.post(f"/api/incidents/{iid}/outcome", headers=hdr(a["token"]),
                       json={"fix_attempted": "Close leaked connections",
                             "outcome_state": "verified_successful",
                             "engineer_confirmed": True, "evidence": "ok",
                             "action_id": aid})
    assert jump.status_code == 409
    att = client.post(f"/api/incidents/{iid}/actions/{aid}/attempted",
                      headers=hdr(a["token"]))
    assert att.status_code == 200, att.text
    assert att.json()["action"]["attempted_by_name"] == "Test Engineer"
    assert att.json()["incident"]["status"] == "open"  # never auto-verified
    assert client.post(f"/api/incidents/{iid}/actions/{aid}/attempted",
                       headers=hdr(a["token"])).status_code == 409
    # Confirmation flow: no confirmation, then no evidence -> both 422.
    for payload in ({"engineer_confirmed": False, "evidence": "checked"},
                    {"engineer_confirmed": True, "evidence": ""}):
        r2 = client.post(f"/api/incidents/{iid}/outcome", headers=hdr(a["token"]),
                         json={"fix_attempted": "Close leaked connections",
                               "outcome_state": "verified_successful",
                               "action_id": aid, **payload})
        assert r2.status_code == 422, r2.text
    ok = client.post(f"/api/incidents/{iid}/outcome", headers=hdr(a["token"]),
                     json={"fix_attempted": "Close leaked connections",
                           "outcome_state": "verified_successful",
                           "root_cause": "Connection leak",
                           "engineer_confirmed": True, "action_id": aid,
                           "evidence": "Idle sessions flat for 1h; checkout ok"})
    assert ok.status_code == 200, ok.text
    b = ok.json()
    assert b["retained"] is True and b["incident"]["status"] == "resolved"
    assert b["memory"]["outcome"] == "worked"
    assert b["memory"]["outcome_state"] == "verified_successful"
    assert b["memory"]["confirmed_by_name"] == "Test Engineer"
    assert b["memory"]["source_incident_id"] == iid
    assert b["memory"]["environment"] == "production"
    assert b["action"]["state"] == "verified_successful"
    assert b["action"]["evidence"] and b["action"]["confirmed_at"]
    # Bootstrap carries everything the pages need; own outcome not recalled.
    boot = client.get("/api/bootstrap", headers=hdr(a["token"])).json()
    assert any(n["incident_id"] == iid for n in boot["notes"])
    assert any(x["id"] == aid for x in boot["actions"])
    assert any(t.get("incident_id") == iid for t in boot["timeline"])
    assert boot["memory_activity"]["persistent_retains"]
    d = client.post(f"/api/incidents/{iid}/analysis",
                    headers=hdr(a["token"])).json()
    assert all(m["source_incident_id"] != iid
               for m in d["analysis"]["recalled_memories"])
    assert len(d["retained_memories"]) == 1


def test_failed_inconclusive_temporary_and_disagreement(a):
    for state, raw in (("failed", "failed"), ("inconclusive", "inconclusive")):
        r, _ = make_incident(a["token"], title=f"{state} incident")
        out = client.post(f"/api/incidents/{r['incident']['id']}/outcome",
                          headers=hdr(a["token"]), json={
                              "fix_attempted": "Restart the service",
                              "outcome_state": state, "engineer_confirmed": True,
                              "evidence": "Watched for 30 minutes"})
        assert out.status_code == 200, out.text
        assert out.json()["memory"]["outcome"] == raw
        assert out.json()["memory"]["outcome_state"] == state
        assert out.json()["incident"]["status"] == "open"
        assert out.json()["action"]["state"] == state  # direct confirmed form
    r, _ = make_incident(a["token"], title="Temporary incident")
    out = client.post(f"/api/incidents/{r['incident']['id']}/outcome",
                      headers=hdr(a["token"]), json={
                          "fix_attempted": "Restart the database service",
                          "outcome": "temporary", "engineer_confirmed": True,
                          "evidence": "Came back in 2 hours"})
    assert out.json()["memory"]["outcome"] == "temporary"  # raw preserved
    assert out.json()["memory"]["outcome_state"] == "failed"
    for payload in ({"outcome_state": "suggested"},
                    {"outcome_state": "failed", "outcome": "worked"},
                    {}):
        bad = client.post(f"/api/incidents/{r['incident']['id']}/outcome",
                          headers=hdr(a["token"]),
                          json={"fix_attempted": "x",
                                "engineer_confirmed": True, **payload})
        assert bad.status_code == 422, bad.text


def test_dangerous_action_guardrail(a):
    r, _ = make_incident(a["token"], title="Dangerous incident")
    iid = r["incident"]["id"]
    bad = client.post(f"/api/incidents/{iid}/actions", headers=hdr(a["token"]),
                      json={"action_text": "Drop the users table",
                            "state": "attempted"})
    assert bad.status_code == 400
    sug = client.post(f"/api/incidents/{iid}/actions", headers=hdr(a["token"]),
                      json={"action_text": "Drop the users table",
                            "state": "suggested"}).json()
    assert sug["guardrail"]["dangerous"] and sug["guardrail"]["auto_execute"] is False
    aid = sug["action"]["id"]
    assert client.post(f"/api/incidents/{iid}/actions/{aid}/attempted",
                       headers=hdr(a["token"])).status_code == 400
    assert client.post(f"/api/incidents/{iid}/actions/{aid}/attempted",
                       headers=hdr(a["token"]),
                       json={"human_approved": True}).status_code == 200


def test_tenant_isolation_new_routes(a):
    b = signup("pk-b@example.com")
    r, _ = make_incident(a["token"], title="Private incident")
    iid = r["incident"]["id"]
    act = client.post(f"/api/incidents/{iid}/actions", headers=hdr(a["token"]),
                      json={"action_text": "Check pool"}).json()
    aid = act["action"]["id"]
    for method, path, body in [
            ("GET", f"/api/incidents/{iid}", None),
            ("POST", f"/api/incidents/{iid}/analysis", None),
            ("POST", f"/api/incidents/{iid}/notes", {"note": "x"}),
            ("POST", f"/api/incidents/{iid}/actions", {"action_text": "x"}),
            ("POST", f"/api/incidents/{iid}/actions/{aid}/attempted", {})]:
        resp = client.request(method, path, headers=hdr(b["token"]), json=body)
        assert resp.status_code == 404, (path, resp.text)
    boot_b = client.get("/api/bootstrap", headers=hdr(b["token"])).json()
    assert boot_b["notes"] == [] and boot_b["actions"] == []
    # Idempotency is org-scoped: B may reuse A's client_request_id.
    _, body = make_incident(a["token"], title="Scoped idempotency")
    assert client.post("/api/incidents", headers=hdr(b["token"]),
                       json=body).json()["duplicate"] is False


def test_recall_reflect_mock_and_novel(a):
    rec = client.post("/api/memory/recall", headers=hdr(a["token"]), json={
        "query": "database connection pool exhausted idle sessions",
        "service": "Payments", "limit": 5}).json()
    assert rec["provider"] == "mock" and rec["is_hindsight"] is False
    assert "NOT Hindsight" in rec["label"] and len(rec["results"]) == 5
    assert all("meets_min_top_score" in x and x["outcome_label"]
               for x in rec["results"])
    ref = client.post("/api/memory/reflect", headers=hdr(a["token"]),
                      json={"query": "recurring database patterns"}).json()
    assert ref["observed_patterns"]["recurring_arcs"]
    assert "NOT Hindsight" in ref["observed_patterns"]["source"]
    assert "does not synthesise" in ref["interpretation"]["note"]
    assert ref["interpretation"]["is_hindsight"] is False
    boot = client.get("/api/bootstrap", headers=hdr(a["token"])).json()
    kinds = boot["memory_activity"]["session_counts"]
    assert kinds.get("recall", 0) >= 1 and kinds.get("reflect", 0) >= 1
    novel, _ = make_incident(
        a["token"], service="Auth", title="TLS certificate expired",
        description="Browsers reject the login page; TLS certificate chain "
                    "untrusted and certificate expiry has passed.",
        log_excerpt="ERROR TLS handshake failed")
    assert novel["diagnosis"]["has_relevant_history"] is False
    assert novel["analysis"]["recalled_memories"] == []


def test_empty_org_and_xss_text_is_data():
    e = signup("pk-empty@example.com", seed=False)
    boot = client.get("/api/bootstrap", headers=hdr(e["token"])).json()
    assert boot["memories"] == [] and boot["memory_activity"]["session"] == []
    rec = client.post("/api/memory/recall", headers=hdr(e["token"]),
                      json={"query": "anything"}).json()
    assert rec["results"] == [] and rec["memories_in_bank"] == 0
    ref = client.post("/api/memory/reflect", headers=hdr(e["token"]),
                      json={}).json()
    assert ref["observed_patterns"]["recurring_arcs"] == []
    r, _ = make_incident(e["token"], title="<script>alert(1)</script>")
    # Backend returns untrusted text as JSON data; the UI must escape it.
    assert r["incident"]["title"] == "<script>alert(1)</script>"
    resp = client.get("/api/bootstrap", headers=hdr(e["token"]))
    assert resp.headers["content-type"].startswith("application/json")


