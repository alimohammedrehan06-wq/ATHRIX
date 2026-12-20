"""P0 audit repairs SEC-01..SEC-04 regression tests (2026-12-20)."""
import sqlite3
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from recallops import mfa
from recallops.main import app, store

client = TestClient(app)
PW = "correct-horse-battery-123"
FAKE = "gsk_abc123456789xyzFAKE"


def signup():
    email = f"p0-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/api/auth/signup", json={
        "name": "P0 Tester", "email": email, "password": PW,
        "org_name": "P0 Org", "seed_demo": False})
    assert r.status_code == 200, r.text
    return email, {"Authorization": "Bearer " + r.json()["token"]}


def set_role(email, role):
    conn = sqlite3.connect(store.path)
    conn.execute("UPDATE users SET role=? WHERE email=?", (role, email))
    conn.commit(); conn.close()


# SEC-01
def test_mfa_required_restricts_session_until_enrolled():
    email, h = signup()
    assert client.post("/api/org/settings", headers=h,
                       json={"mfa_required": True}).status_code == 200
    r = TestClient(app).post("/api/auth/login",
                             json={"email": email, "password": PW})
    assert r.status_code == 200 and r.json()["mfa_enrollment_required"]
    h2 = {"Authorization": "Bearer " + r.json()["token"]}
    assert client.get("/api/bootstrap", headers=h2).status_code == 403
    assert client.post("/api/incidents", headers=h2, json={
        "service": "Payments", "title": "x", "symptoms": "y"}
        ).status_code == 403
    # Enrolment-only endpoints still work, then access is restored.
    assert client.get("/api/auth/mfa/status", headers=h2).status_code == 200
    enr = client.post("/api/auth/mfa/enroll", headers=h2,
                      json={"password": PW})
    assert enr.status_code == 200, enr.text
    secret = enr.json()["secret"]
    code = mfa.totp_at(secret, int(time.time() // 30))
    assert client.post("/api/auth/mfa/confirm", headers=h2,
                       json={"code": code}).status_code == 200
    assert client.get("/api/bootstrap", headers=h2).status_code == 200


# SEC-02
def test_viewer_is_read_only():
    email, h = signup()
    set_role(email, "viewer")
    assert client.get("/api/bootstrap", headers=h).status_code == 200
    for method, path, body in [
            ("POST", "/api/incidents",
             {"service": "Payments", "title": "x", "symptoms": "y"}),
            ("POST", "/api/runbooks", {"title": "x", "steps": "y"}),
            ("POST", "/api/shadow/observations",
             {"service": "Payments", "recommendation": "x"}),
            ("POST", "/api/seed-demo", {}),
            ("POST", "/api/selfheal/recover", {"action": "recheck_health"}),
            ("GET", "/api/export/incidents", None)]:
        r = client.request(method, path, headers=h, json=body)
        assert r.status_code == 403, (method, path, r.status_code, r.text)
    # Own session/prefs mutations remain allowed.
    assert client.post("/api/notifications/read", headers=h,
                       json={}).status_code in (200, 422)


def test_member_excludes_export_selfheal_seed_but_can_work():
    email, h = signup()
    set_role(email, "member")
    assert client.post("/api/incidents", headers=h, json={
        "service": "Payments", "title": "pool", "symptoms": "timeouts"}
        ).status_code == 200
    assert client.get("/api/export/incidents", headers=h).status_code == 403
    assert client.post("/api/selfheal/recover", headers=h,
                       json={"action": "recheck_health"}).status_code == 403
    assert client.post("/api/seed-demo", headers=h,
                       json={}).status_code == 403


def test_owner_export_selfheal_seed_still_work():
    email, h = signup()
    assert client.get("/api/export/incidents", headers=h).status_code == 200
    assert client.post("/api/selfheal/recover", headers=h,
                       json={"action": "recheck_health"}).status_code == 200
    assert client.post("/api/seed-demo", headers=h,
                       json={}).status_code == 200


# SEC-03
def test_autopilot_steps_blocked_before_approval_then_allowed():
    email, h = signup()
    run = client.post("/api/autopilot/runs", headers=h, json={
        "level": "approved_execution", "service": "Payments"}
        ).json()["run"]
    for step in run["steps"]:
        r = client.post(f"/api/autopilot/runs/{run['id']}/steps/complete",
                        headers=h, json={"module": step["module"],
                                         "evidence": "x",
                                         "verification": "y"})
        assert r.status_code == 409, (step["module"], r.text)
    assert client.get(f"/api/autopilot/runs/{run['id']}",
                      headers=h).json()["status"] != "completed"
    assert client.post(f"/api/autopilot/runs/{run['id']}/approve",
                       headers=h, json={"approved": True}).status_code == 200
    for step in run["steps"]:
        r = client.post(f"/api/autopilot/runs/{run['id']}/steps/complete",
                        headers=h, json={"module": step["module"],
                                         "evidence": "checked",
                                         "verification": "ok"})
        assert r.status_code == 200, (step["module"], r.text)
    assert client.get(f"/api/autopilot/runs/{run['id']}",
                      headers=h).json()["status"] == "completed"


# SEC-04 (+ typed bodies)
ENTERPRISE_POSTS = [
    ("/api/trust/decisions", {"recommendation": FAKE, "service": "Payments"}),
    ("/api/shadow/observations",
     {"service": "Payments", "recommendation": FAKE}),
    ("/api/drift-watch/observations",
     {"component": "Payments", "expected": FAKE, "observed": "x"}),
    ("/api/connect/integrations", {"provider": FAKE, "kind": "webhook"}),
    ("/api/business-impact/profiles",
     {"service": "Payments", "business_function": FAKE}),
    ("/api/game-day/sessions", {"kind": "database", "service": FAKE}),
    ("/api/disaster-shield/backups", {"location": FAKE}),
    ("/api/global-intelligence/imports",
     {"kind": "postmortem", "title": FAKE, "content": FAKE}),
    ("/api/memory-governance/corrections",
     {"original_belief": FAKE, "corrected_belief": "ok", "reason": FAKE}),
]


@pytest.mark.parametrize("path,body", ENTERPRISE_POSTS)
def test_enterprise_endpoints_redact_secrets(path, body):
    fake = FAKE + uuid.uuid4().hex[:8]
    body = {k: (v.replace(FAKE, fake) if isinstance(v, str) else v)
            for k, v in body.items()}
    email, h = signup()
    r = client.post(path, headers=h, json=body)
    assert r.status_code in (200, 201), (path, r.text)
    assert fake not in r.text, path
    # Stored rows must not contain it either.
    conn = sqlite3.connect(store.path)
    tables = [t[0] for t in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")]
    for t in tables:
        for row in conn.execute(f'SELECT * FROM "{t}"'):
            assert fake not in str(row), (path, t)
    conn.close()


def test_enterprise_wrong_types_and_extra_fields_422():
    email, h = signup()
    assert client.post("/api/governance/policies", headers=h, json={
        "action": "autopilot_approve", "required_role": "admin",
        "approvals_required": "notanint"}).status_code == 422
    assert client.post("/api/disaster-shield/backups", headers=h, json={
        "location": "x", "size_bytes": {}}).status_code == 422
    assert client.post("/api/business-impact/profiles", headers=h, json={
        "service": "Payments", "hourly_value_estimate": []}
        ).status_code == 422
    assert client.post("/api/shadow/observations", headers=h, json={
        "service": "Payments", "recommendation": "x",
        "unknown_field": 1}).status_code == 422
    assert client.post("/api/trust/decisions", headers=h, json={
        "recommendation": "x", "service": "Payments",
        "unknown_field": 1}).status_code == 422
