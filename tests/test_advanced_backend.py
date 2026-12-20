"""Advanced backend (schema v5): workflow/SLA, postmortems, runbooks,
intelligence, dependencies, API keys + ingest, notifications, views,
exports, sessions, org settings/retention, outbox, readiness.

Includes explicitly named test_pdf_* tests for the PDF phrases:
remembers past incidents, root causes, resolution steps, runbooks
worked/failed/temporary, postmortem learning retained+recalled,
faster-fix suggestion with time-saved estimate, and production-down
speed (SLA/ack timer, time-to-suggestion).
"""
import sqlite3
import uuid

from fastapi.testclient import TestClient

from recallops import main
from recallops.main import app
from recallops.memory import MemoryUnavailable
from recallops.stores import SQLiteStore

client = TestClient(app)


def signup(seed=False):
    email = f"adv-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/api/auth/signup", json={
        "name": "Advanced Tester", "email": email,
        "password": "password-1234", "org_name": "Advanced Org",
        "seed_demo": seed})
    assert r.status_code == 200, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['token']}"}, email, body


def make_incident(h, service="Payments",
                  title="Checkout 502 connection pool exhausted",
                  severity="critical", **kw):
    body = {"service": service, "title": title,
            "description": kw.pop(
                "description",
                "checkout timeouts waiting for a database connection"),
            "severity": severity,
            "client_request_id": uuid.uuid4().hex, **kw}
    r = client.post("/api/incidents", headers=h, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def confirm_outcome(h, iid, state="verified_successful",
                    fix="Closed leaked connections and raised pool limit",
                    root="Connection leak in checkout worker"):
    r = client.post(f"/api/incidents/{iid}/outcome", headers=h, json={
        "fix_attempted": fix, "outcome_state": state,
        "root_cause": root, "evidence": "Error rate back to zero for 1h",
        "engineer_confirmed": True})
    assert r.status_code == 200, r.text
    return r.json()


def db():
    return sqlite3.connect(main.store.path)


# ---- schema / readiness / bootstrap ----

def test_schema_v7_forty_six_tables_and_ready():
    info = main.store.schema_info()
    assert info["schema_version"] == 8
    assert info["table_count"] == 49
    for table in ("api_keys", "alert_events", "outbox", "notifications",
                  "service_dependencies", "saved_views", "runbooks",
                  "runbook_runs", "postmortems"):
        assert table in info["tables"]
    r = client.get("/api/ready")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ready"] is True
    assert body["checks"]["database"]["table_count"] == 49
    assert body["checks"]["memory_config"]["is_hindsight"] is False
    assert "NOT Hindsight" in body["checks"]["memory_config"]["note"]
    assert body["version"] == "2.0.0"
    status = client.get("/api/service-status").json()
    assert status["ok"] is True
    assert status["database"]["table_count"] == 49


def test_migration_from_v4_shape_backfills_workflow_sla(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE organisations (id INTEGER PRIMARY KEY, name TEXT,
            created_at_text TEXT);
        CREATE TABLE users (id INTEGER PRIMARY KEY, organisation_id INTEGER,
            name TEXT, email TEXT, role TEXT, password_salt TEXT,
            password_hash TEXT, password_iterations INTEGER,
            created_at_text TEXT);
        CREATE TABLE sessions (id INTEGER PRIMARY KEY, user_id INTEGER,
            token_hash TEXT, created_at TEXT, expires_at TEXT);
        CREATE TABLE incidents (id INTEGER PRIMARY KEY,
            organisation_id INTEGER, created_by INTEGER, service TEXT,
            title TEXT, symptoms TEXT DEFAULT '', description TEXT DEFAULT '',
            severity TEXT DEFAULT 'unspecified', status TEXT DEFAULT 'open',
            created_at_text TEXT, updated_at_text TEXT);
        INSERT INTO organisations VALUES (1, 'Old Org', '2026-01-01T00:00:00Z');
        INSERT INTO users VALUES (1, 1, 'Old', 'old@example.com', 'owner',
            'aa', 'bb', 1, '2026-01-01T00:00:00Z');
        INSERT INTO incidents (id, organisation_id, created_by, service,
            title, severity, created_at_text)
            VALUES (1, 1, 1, 'Payments', 'Old outage', 'critical',
                    '2026-01-01T00:00:00Z');
        PRAGMA user_version = 4;
    """)
    conn.commit(); conn.close()
    store = SQLiteStore(path)
    info = store.schema_info()
    assert info["schema_version"] == 8 and info["table_count"] == 49
    conn = sqlite3.connect(path); conn.row_factory = sqlite3.Row
    row = dict(conn.execute("SELECT * FROM incidents WHERE id=1").fetchone())
    assert row["workflow_stage"] == "new"
    assert row["priority"] == "P1"
    assert row["sla_due_at"] == "2026-01-01T01:00:00Z"  # critical = 1h
    assert row["source"] == "manual" and row["escalation_level"] == 0
    org = dict(conn.execute("SELECT * FROM organisations").fetchone())
    assert org["mfa_required"] == 0 and org["retention_days"] == 365


def test_bootstrap_advanced_fields():
    h, _, _ = signup()
    make_incident(h)
    boot = client.get("/api/bootstrap", headers=h).json()
    assert boot["user"]["role"] == "owner"
    assert boot["org_settings"] == {"mfa_required": False,
                                    "retention_days": 365}
    assert "notifications_unread" in boot
    assert boot["intelligence_summary"]["sla"]["open"] == 1
    assert boot["incidents"][0]["sla"]["due_at"]


# ---- workflow / SLA / assign / filters ----

def test_workflow_sla_assign_and_filters():
    h, email, _ = signup()
    created = make_incident(h, severity="high",
                            recent_change="pool size deploy")
    inc = created["incident"]
    assert inc["workflow_stage"] == "new" and inc["priority"] == "P2"
    assert inc["sla"]["breached"] is False
    assert 230 <= inc["sla"]["minutes_remaining"] <= 240  # high = 4h
    iid = inc["id"]
    r = client.post(f"/api/incidents/{iid}/assign", headers=h,
                    json={"assignee_email": email})
    assert r.status_code == 200, r.text
    assert r.json()["incident"]["assignee_email"] == email
    # Assignee must be an org user (same answer for unknown/other-org).
    r = client.post(f"/api/incidents/{iid}/assign", headers=h,
                    json={"assignee_email": "nobody@example.com"})
    assert r.status_code == 422
    r = client.post(f"/api/incidents/{iid}/workflow", headers=h,
                    json={"stage": "acknowledged"})
    body = r.json()["incident"]
    assert body["workflow_stage"] == "acknowledged"
    assert body["acknowledged_at"] and body["sla"]["time_to_ack_minutes"] == 0
    r = client.post(f"/api/incidents/{iid}/workflow", headers=h,
                    json={"stage": "escalated"})
    body = r.json()["incident"]
    assert body["escalation_level"] == 1 and body["escalated_at"]
    client.post(f"/api/incidents/{iid}/workflow", headers=h,
                json={"stage": "escalated"})
    assert client.get(f"/api/incidents/{iid}", headers=h).json(
    )["incident"]["escalation_level"] == 2
    # Filters keep the pagination shape.
    page = client.get("/api/incidents", headers=h, params={
        "q": "checkout", "service": "payments", "severity": "high",
        "status": "open", "workflow_stage": "escalated",
        "assignee_email": email}).json()
    assert page["total"] == 1 and page["items"][0]["id"] == iid
    assert set(page) >= {"items", "total", "limit", "offset", "has_more"}
    assert client.get("/api/incidents", headers=h, params={
        "q": "no-such-thing"}).json()["total"] == 0
    assert client.get("/api/incidents", headers=h, params={
        "workflow_stage": "bogus"}).status_code == 422


def test_pdf_production_down_speed_sla_ack_timer_time_to_suggestion():
    h, _, _ = signup()
    created = make_incident(h, severity="critical")
    inc = created["incident"]
    # Critical: 1h SLA, 15-minute acknowledgement target.
    assert inc["sla"]["ack_target_minutes"] == 15
    assert 50 <= inc["sla"]["minutes_remaining"] <= 60
    assert inc["sla"]["ack_breached"] is False
    assert inc["sla"]["age_minutes"] == 0
    # Suggestion arrives with the create response, timed.
    assert created["time_to_suggestion_ms"] >= 0
    assert created["analysis"]["time_to_suggestion_ms"] >= 0
    assert created["diagnosis"] is not None
    r = client.post(f"/api/incidents/{inc['id']}/workflow", headers=h,
                    json={"stage": "acknowledged"})
    assert r.json()["incident"]["sla"]["time_to_ack_minutes"] is not None


# ---- PDF: memory of past incidents / root causes / resolution steps ----

def test_pdf_remembers_past_incidents_root_causes_resolution_steps():
    h, _, _ = signup()
    first = make_incident(h)["incident"]
    outcome = confirm_outcome(
        h, first["id"],
        fix="Closed leaked connections and raised pool limit",
        root="Connection leak in checkout worker exhausts pool")
    assert outcome["retained"] is True
    assert outcome["retain"]["is_hindsight"] is False  # mock, labelled
    # A similar incident recalls the past incident, its root cause and
    # the resolution steps that worked.
    second = make_incident(
        h, title="Checkout 502 connection pool exhausted again")
    analysis = second["analysis"]
    recalled = analysis["recalled_memories"]
    assert recalled, analysis
    text = str(analysis)
    assert "Connection leak in checkout worker" in text
    assert "Closed leaked connections" in text
    recall = client.post("/api/memory/recall", headers=h, json={
        "query": "checkout connection pool leak root cause"}).json()
    assert recall["is_hindsight"] is False
    assert any("Connection leak" in str(r) for r in recall["results"])


def test_pdf_postmortem_learning_retained_and_recalled():
    h, _, _ = signup()
    inc = make_incident(h)["incident"]
    # Unconfirmed: stored locally, honestly not retained.
    r = client.post(f"/api/incidents/{inc['id']}/postmortem", headers=h,
                    json={"summary": "Checkout down",
                          "root_cause": "quixotic zebra valve leak",
                          "what_worked": "", "what_failed": "restart",
                          "action_items": ["Add pool alert"]})
    assert r.status_code == 200, r.text
    assert r.json()["learning"]["retained"] is False
    assert r.json()["learning"]["status"] == "local_only_unconfirmed"
    confirm_outcome(h, inc["id"], root="quixotic zebra valve leak")
    r = client.post(f"/api/incidents/{inc['id']}/postmortem", headers=h,
                    json={"summary": "Checkout down for 40 minutes",
                          "root_cause": "quixotic zebra valve leak",
                          "what_worked": "Closed leaked connections",
                          "what_failed": "Restart only helped briefly",
                          "action_items": ["Add pool alert",
                                           "Fix connection leak"]})
    body = r.json()
    assert body["learning"]["retained"] is True
    assert body["learning"]["memory_key"].startswith("PM-")
    assert body["queued"] is False
    assert "# Postmortem:" in body["markdown"]
    assert "quixotic zebra valve leak" in body["markdown"]
    got = client.get(f"/api/incidents/{inc['id']}/postmortem",
                     headers=h).json()
    assert got["learning"]["retained"] is True
    assert got["incident_id"] == inc["id"] and got["generated_at"]
    # The retained postmortem learning is recalled for a similar query.
    recall = client.post("/api/memory/recall", headers=h, json={
        "query": "quixotic zebra valve leak checkout"}).json()
    assert any(r.get("incident") == body["learning"]["memory_key"]
               or "quixotic zebra" in str(r) for r in recall["results"]), \
        recall["results"]


# ---- runbooks ----

def _runbook(h, title="Payments pool runbook", service="Payments",
             steps=None, guardrails="Human approval for pool changes"):
    r = client.post("/api/runbooks", headers=h, json={
        "title": title, "service": service,
        "steps": steps or ["Check pool wait queue",
                           "Close leaked connections"],
        "guardrails": guardrails})
    assert r.status_code == 200, r.text
    return r.json()["runbook"]


def _run(h, rb_id, state, minutes, iid=None):
    r = client.post(f"/api/runbooks/{rb_id}/runs", headers=h, json={
        "incident_id": iid, "outcome_state": state, "minutes": minutes,
        "notes": f"run outcome {state}", "engineer_confirmed": True})
    assert r.status_code == 200, r.text
    return r.json()


def test_runbook_starters_guardrail_and_confirmation_required():
    h, _, _ = signup()
    items = client.get("/api/runbooks", headers=h).json()["items"]
    assert len(items) == 3 and all(r["is_starter"] for r in items)
    dangerous = _runbook(h, title="Risky", steps=["Drop table users now"])
    assert dangerous["guardrail_warning"] is True
    assert dangerous["dangerous"] is True
    assert dangerous["auto_execute"] is False
    r = client.post(f"/api/runbooks/{dangerous['id']}/runs", headers=h,
                    json={"outcome_state": "failed",
                          "engineer_confirmed": False})
    assert r.status_code == 422


def test_pdf_runbooks_worked_failed_temporary_effectiveness_math():
    h, _, _ = signup()
    inc = make_incident(h)["incident"]
    rb = _runbook(h)
    _run(h, rb["id"], "verified_successful", 10, inc["id"])   # worked
    _run(h, rb["id"], "verified_successful", 20, inc["id"])   # worked
    _run(h, rb["id"], "failed", 60, inc["id"])                # failed
    temp = _run(h, rb["id"], "temporary", 30, inc["id"])      # temporary
    _run(h, rb["id"], "inconclusive", 45, inc["id"])
    # Temporary is preserved raw, counted as failed, never upgraded.
    assert temp["run"]["raw_outcome"] == "temporary"
    assert temp["run"]["outcome_state"] == "failed"
    eff = client.get("/api/runbooks/effectiveness", headers=h).json()
    entry = next(e for e in eff["items"] if e["runbook_id"] == rb["id"])
    assert entry["runs"] == 5 and entry["verified"] == 2
    assert entry["failed"] == 2 and entry["temporary"] == 1
    assert entry["inconclusive"] == 1
    assert entry["success_rate"] == 0.5       # 2 / (2 verified + 2 failed)
    assert entry["avg_minutes"] == 33.0
    assert entry["verdict"] == "mixed"
    assert entry["last_outcome"] == "inconclusive"
    starters = [e for e in eff["items"] if e["runbook_id"] != rb["id"]]
    assert all(e["verdict"] == "untested" for e in starters)


def test_pdf_faster_fix_suggestion_time_saved_estimate():
    h, _, _ = signup()
    fast = _runbook(h, title="Fast pool fix")
    slow = _runbook(h, title="Slow manual fix")
    _run(h, fast["id"], "verified_successful", 10)
    _run(h, fast["id"], "verified_successful", 20)
    _run(h, slow["id"], "failed", 90)  # baseline pool
    created = make_incident(
        h, title="Checkout pool exhausted once more")
    faster = created["faster_fix"]
    assert faster["runbook_id"] == fast["id"]
    assert faster["avg_minutes"] == 15.0
    assert faster["baseline_minutes"] == 90.0
    assert faster["estimated_minutes_saved"] == 75.0
    assert faster["auto_execute"] is False
    overview = client.get("/api/intelligence/overview", headers=h).json()
    rec = next(r for r in overview["runbook_recommendations"]
               if r["service"] == "Payments")
    assert rec["estimated_minutes_saved"] == 75.0
    assert "verified" in rec["reason"]


# ---- intelligence / dependencies ----

def test_intelligence_overview_and_dependency_blast_radius():
    h, _, _ = signup()
    inc = make_incident(h, recent_change="pool size deploy")["incident"]
    make_incident(h, title="Checkout 502 connection pool exhausted again",
                  recent_change="pool size deploy")
    confirm_outcome(h, inc["id"], state="failed",
                    fix="Restarted checkout service",
                    root="Connection leak in checkout worker")
    for service, depends in (("Payments", "Database"),
                             ("Checkout", "Payments")):
        r = client.post("/api/dependencies", headers=h, json={
            "service": service, "depends_on": depends,
            "criticality": "high", "note": "runtime"})
        assert r.status_code == 200, r.text
    assert client.post("/api/dependencies", headers=h, json={
        "service": "Payments", "depends_on": "Database"}
    ).status_code == 409
    overview = client.get("/api/intelligence/overview", headers=h).json()
    blast = {b["service"]: b for b in overview["blast_radius"]}
    assert blast["Database"]["dependents"] == ["Checkout", "Payments"]
    assert blast["Database"]["score"] > 0
    risk = next(r for r in overview["recurrence_risk"]
                if r["service"] == "Payments")
    assert risk["incidents"] == 2 and risk["failed_fixes"] >= 1
    assert risk["score"] > 0 and risk["reasons"]
    assert overview["similar_graph"]["nodes"]
    assert overview["similar_graph"]["edges"]
    changed = next(c for c in overview["what_changed"]
                   if c["change"] == "pool size deploy")
    assert changed["incidents"] == 2 and changed["services"] == ["Payments"]
    assert overview["sla"]["open"] == 2
    assert overview["outbox"] == {"pending": 0, "failed": 0}
    deps = client.get("/api/dependencies", headers=h).json()["items"]
    dep_id = deps[0]["id"]
    assert client.delete(f"/api/dependencies/{dep_id}",
                         headers=h).status_code == 200
    assert client.delete(f"/api/dependencies/{dep_id}",
                         headers=h).status_code == 404


# ---- API keys + ingest ----

def _api_key(h, **kw):
    r = client.post("/api/api-keys", headers=h,
                    json={"name": "ci", **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_api_key_lifecycle_and_ingest_dedup_auth_failures():
    h, _, _ = signup()
    fresh = TestClient(app)  # no session cookie: API key only
    key = _api_key(h)
    plaintext = key["api_key"]
    assert key["scopes"] == ["ingest:write"] and key["key_prefix"]
    listed = client.get("/api/api-keys", headers=h).json()["items"]
    assert plaintext not in str(listed) and "key_hash" not in str(listed)
    payload = {"service": "Auth", "title": "Login failures spike",
               "severity": "high",
               "description": "errors api_key=supersecretvalue123 seen"}
    r = fresh.post("/api/ingest/alerts",
                   headers={"X-API-Key": plaintext}, json=payload)
    assert r.status_code == 201, r.text
    assert r.json()["duplicate"] is False
    assert r.json()["secret_detected"] is True
    assert "supersecretvalue123" not in str(r.json())
    assert r.json()["incident"]["source"] == "webhook"
    dup = fresh.post("/api/ingest/alerts",
                     headers={"X-API-Key": plaintext}, json=payload)
    assert dup.status_code == 200
    assert dup.json()["duplicate"] is True and dup.json()["count"] == 2
    assert dup.json()["incident_id"] == r.json()["incident_id"]
    # Auth failures: missing / invalid / wrong scope.
    assert fresh.post("/api/ingest/alerts", json=payload).status_code == 401
    assert fresh.post("/api/ingest/alerts",
                      headers={"X-API-Key": "athrix_nope"},
                      json=payload).status_code == 401
    read_only = _api_key(h, scopes=["incidents:read"])
    assert fresh.post("/api/ingest/alerts",
                      headers={"X-API-Key": read_only["api_key"]},
                      json=payload).status_code == 403
    # Rotate: old revoked, new works.
    rotated = client.post(f"/api/api-keys/{key['id']}/rotate",
                          headers=h).json()
    assert rotated["api_key"] != plaintext
    assert fresh.post("/api/ingest/alerts",
                      headers={"X-API-Key": plaintext},
                      json=payload).status_code == 401
    assert fresh.post("/api/ingest/alerts",
                      headers={"X-API-Key": rotated["api_key"]},
                      json=payload).json()["count"] == 3
    # Revoke + expiry.
    client.delete(f"/api/api-keys/{rotated['id']}", headers=h)
    assert fresh.post("/api/ingest/alerts",
                      headers={"X-API-Key": rotated["api_key"]},
                      json=payload).status_code == 401
    expiring = _api_key(h, expires_days=1)
    conn = db()
    conn.execute("UPDATE api_keys SET expires_at='2000-01-01T00:00:00Z' "
                 "WHERE id=?", (expiring["id"],))
    conn.commit(); conn.close()
    assert fresh.post("/api/ingest/alerts",
                      headers={"X-API-Key": expiring["api_key"]},
                      json=payload).status_code == 401


def test_rbac_member_cannot_manage_keys_audit_or_settings():
    h, email, _ = signup()
    conn = db()
    conn.execute("UPDATE users SET role='member' WHERE email=?", (email,))
    conn.commit(); conn.close()
    assert client.post("/api/api-keys", headers=h,
                       json={"name": "x"}).status_code == 403
    assert client.get("/api/api-keys", headers=h).status_code == 403
    assert client.get("/api/audit", headers=h).status_code == 403
    assert client.get("/api/export/audit", headers=h).status_code == 403
    assert client.post("/api/org/settings", headers=h,
                       json={"mfa_required": True}).status_code == 403
    assert client.post("/api/org/retention/purge", headers=h,
                       json={"dry_run": True}).status_code == 403
    # Members can still read org settings / incidents.
    assert client.get("/api/org/settings", headers=h).status_code == 200


# ---- log preview / notifications / views / exports / sessions ----

def test_log_preview_redaction():
    h, _, _ = signup()
    r = client.post("/api/tools/log-preview", headers=h, json={
        "text": "2026 ERROR pool exhausted password=hunter2secret\n"
                "WARN slow query\nINFO recovered\nplain line"})
    body = r.json()
    assert body["levels"] == {"ERROR": 1, "WARN": 1, "INFO": 1,
                              "UNKNOWN": 1}
    assert body["secrets_found"] >= 1
    assert "hunter2secret" not in body["redacted_text"]
    assert body["lines"][0]["redacted"] is True
    assert client.post("/api/tools/log-preview",
                       json={"text": "x"}).status_code in (401, 403)


def test_notifications_and_saved_views():
    h, email, _ = signup()
    inc = make_incident(h)["incident"]
    client.post(f"/api/incidents/{inc['id']}/assign", headers=h,
                json={"assignee_email": email})
    notes = client.get("/api/notifications", headers=h).json()
    assert notes["unread"] >= 1
    assert any(n["kind"] == "incident_assigned" for n in notes["items"])
    first = notes["items"][0]["id"]
    r = client.post("/api/notifications/read", headers=h,
                    json={"ids": [first]})
    assert r.json()["updated"] == 1
    r = client.post("/api/notifications/read", headers=h,
                    json={"all": True})
    assert r.json()["unread"] == 0
    view = client.post("/api/saved-views", headers=h, json={
        "name": "Critical open",
        "filters": {"severity": "critical", "status": "open"}}).json()
    assert view["filters"]["severity"] == "critical"
    views = client.get("/api/saved-views", headers=h).json()["items"]
    assert len(views) == 1
    assert client.delete(f"/api/saved-views/{view['id']}",
                         headers=h).status_code == 200
    assert client.delete(f"/api/saved-views/{view['id']}",
                         headers=h).status_code == 404


def test_exports_and_audit():
    h, _, _ = signup()
    make_incident(h)
    js = client.get("/api/export/incidents", headers=h,
                    params={"format": "json"}).json()
    assert js["format"] == "json" and len(js["items"]) == 1
    assert js["items"][0]["sla"]["due_at"]
    csv_body = client.get("/api/export/incidents", headers=h,
                          params={"format": "csv"}).json()
    assert csv_body["filename"].endswith(".csv")
    assert "workflow_stage" in csv_body["content"].splitlines()[0]
    assert "Checkout 502" in csv_body["content"]
    audit = client.get("/api/audit", headers=h, params={"limit": 5}).json()
    assert audit["items"] and audit["items"][0]["action"]
    audit_csv = client.get("/api/export/audit", headers=h,
                           params={"format": "csv"}).json()
    assert "actor_email" in audit_csv["content"].splitlines()[0]


def test_sessions_list_and_revoke_own():
    h, email, _ = signup()
    r = client.post("/api/auth/login", json={
        "email": email, "password": "password-1234"},
        headers={"User-Agent": "AdvancedTest/2.0"})
    assert r.status_code == 200, r.text
    h2 = {"Authorization": f"Bearer {r.json()['token']}"}
    sessions = client.get("/api/sessions", headers=h2).json()["items"]
    assert len(sessions) == 2
    current = next(s for s in sessions if s["current"])
    assert current["user_agent"] == "AdvancedTest/2.0"
    assert current["created_at"] and current["expires_at"]
    other = next(s for s in sessions if not s["current"])
    assert client.delete(f"/api/sessions/{other['id']}",
                         headers=h2).status_code == 200
    assert client.get("/api/bootstrap", headers=h).status_code == 401
    assert client.delete("/api/sessions/999999",
                         headers=h2).status_code == 404


# ---- org settings / retention ----

def test_org_settings_mfa_flag_and_retention_dry_run_purge():
    h, email, _ = signup()
    inc = make_incident(h)["incident"]
    confirm_outcome(h, inc["id"])
    r = client.post("/api/org/settings", headers=h, json={
        "mfa_required": True, "retention_days": 30})
    assert r.status_code == 200, r.text
    assert r.json()["mfa_required"] is True
    login = client.post("/api/auth/login", json={
        "email": email, "password": "password-1234"}).json()
    # SEC-01: restricted enrolment-only session until MFA enrolled.
    assert login["token"] and login["mfa_enrollment_required"] is True
    h2 = {"Authorization": f"Bearer {login['token']}"}
    assert client.get("/api/bootstrap", headers=h2).status_code == 403
    from recallops import mfa as _mfa
    import time as _time
    enr = client.post("/api/auth/mfa/enroll", headers=h2,
                      json={"password": "password-1234"})
    assert enr.status_code == 200, enr.text
    code = _mfa.totp_at(enr.json()["secret"],
                        int(_time.time() // 30))
    assert client.post("/api/auth/mfa/confirm", headers=h2,
                       json={"code": code}).status_code == 200
    h = h2  # enrolled: full access restored
    # Backdate the resolved incident + its memory beyond retention.
    conn = db()
    conn.execute("UPDATE incidents SET created_at_text="
                 "'2020-01-01T00:00:00Z' WHERE id=?", (inc["id"],))
    conn.execute("UPDATE incident_memories SET occurred_at="
                 "'2020-01-01T00:00:00Z', confirmed_at="
                 "'2020-01-01T00:00:00Z' WHERE source_incident_id=?",
                 (inc["id"],))
    conn.commit(); conn.close()
    dry = client.post("/api/org/retention/purge", headers=h,
                      json={"dry_run": True, "confirm": False}).json()
    assert dry["dry_run"] is True
    assert dry["would_delete"]["incidents"] == 1
    assert dry["would_delete"]["memories"] >= 1
    assert client.get(f"/api/incidents/{inc['id']}",
                      headers=h).status_code == 200  # dry run deletes nil
    refused = client.post("/api/org/retention/purge", headers=h,
                          json={"dry_run": False, "confirm": False})
    assert refused.status_code == 400
    purged = client.post("/api/org/retention/purge", headers=h,
                         json={"dry_run": False, "confirm": True}).json()
    assert purged["deleted"]["incidents"] == 1
    assert client.get(f"/api/incidents/{inc['id']}",
                      headers=h).status_code == 404
    audit = client.get("/api/audit", headers=h).json()["items"]
    assert any(a["action"] == "retention_purge" for a in audit)


# ---- outbox graceful degradation ----

class _FakeProvider:
    name = "fake (test)"
    is_hindsight = False

    def __init__(self, fail):
        self.fail = fail

    def retain(self, memory):
        if self.fail:
            raise MemoryUnavailable("provider down (test)",
                                    operation="retain")
        return {"retained": memory["id"], "provider": self.name,
                "is_hindsight": False}

    def close(self, timeout=2.0):
        return True


def test_outbox_retry_with_fake_provider_failure(monkeypatch):
    h, _, _ = signup()
    inc = make_incident(h)["incident"]
    monkeypatch.setattr(main, "get_provider",
                        lambda memories=None, org_id=None:
                        _FakeProvider(fail=True))
    r = client.post(f"/api/incidents/{inc['id']}/outcome", headers=h,
                    json={"fix_attempted": "Closed leaked connections",
                          "outcome_state": "verified_successful",
                          "root_cause": "leak", "evidence": "errors zero",
                          "engineer_confirmed": True})
    body = r.json()
    # Saved locally, honestly queued instead of lost or faked retained.
    assert r.status_code == 200 and body["queued"] is True
    assert body["retained"] is False and body["outbox_id"]
    outbox = client.get("/api/outbox", headers=h).json()
    assert outbox["pending"] == 1
    retry = client.post("/api/outbox/retry", headers=h).json()
    assert retry["processed"] == 1 and retry["pending"] == 1
    assert retry["results"][0]["attempts"] == 1
    assert retry["results"][0]["next_retry_at"]
    monkeypatch.setattr(main, "get_provider",
                        lambda memories=None, org_id=None:
                        _FakeProvider(fail=False))
    retry = client.post("/api/outbox/retry", headers=h).json()
    assert retry["done"] == 1 and retry["pending"] == 0
    assert retry["results"][0]["status"] == "done"


def test_postmortem_provider_failure_queues_outbox(monkeypatch):
    h, _, _ = signup()
    inc = make_incident(h)["incident"]
    confirm_outcome(h, inc["id"])
    monkeypatch.setattr(main, "get_provider",
                        lambda memories=None, org_id=None:
                        _FakeProvider(fail=True))
    r = client.post(f"/api/incidents/{inc['id']}/postmortem", headers=h,
                    json={"summary": "s", "root_cause": "leak",
                          "what_worked": "closed leaks",
                          "what_failed": "restart", "action_items": []})
    assert r.status_code == 200, r.text
    assert r.json()["queued"] is True
    assert r.json()["learning"]["retained"] is False
    assert client.get("/api/outbox", headers=h).json()["pending"] == 1


# ---- tenant isolation ----

def test_cross_org_isolation_404_everywhere():
    ha, email_a, _ = signup()
    hb, _, _ = signup()
    inc = make_incident(ha)["incident"]
    rb = _runbook(ha)
    dep = client.post("/api/dependencies", headers=ha, json={
        "service": "Payments", "depends_on": "Database"}).json()
    view = client.post("/api/saved-views", headers=ha, json={
        "name": "mine", "filters": {}}).json()
    key = _api_key(ha)
    iid = inc["id"]
    assert client.post(f"/api/incidents/{iid}/assign", headers=hb,
                       json={"assignee_email": email_a}).status_code == 404
    assert client.post(f"/api/incidents/{iid}/workflow", headers=hb,
                       json={"stage": "acknowledged"}).status_code == 404
    assert client.get(f"/api/incidents/{iid}/postmortem",
                      headers=hb).status_code == 404
    assert client.post(f"/api/runbooks/{rb['id']}/runs", headers=hb, json={
        "outcome_state": "failed",
        "engineer_confirmed": True}).status_code == 404
    assert client.delete(f"/api/dependencies/{dep['id']}",
                         headers=hb).status_code == 404
    assert client.delete(f"/api/saved-views/{view['id']}",
                         headers=hb).status_code == 404
    assert client.delete(f"/api/api-keys/{key['id']}",
                         headers=hb).status_code == 404
    assert client.post(f"/api/api-keys/{key['id']}/rotate",
                       headers=hb).status_code == 404
    assert client.get("/api/incidents", headers=hb).json()["total"] == 0
    assert client.get("/api/export/incidents",
                      headers=hb).json()["items"] == []
    overview_b = client.get("/api/intelligence/overview",
                            headers=hb).json()
    assert overview_b["similar_graph"]["nodes"] == []
    assert overview_b["blast_radius"] == []
