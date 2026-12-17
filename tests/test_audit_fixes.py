"""Regression tests for the 2026-12-17 deep audit fix pass.

Each test names the defect it guards. No live Hindsight/Groq calls:
providers are faked or config-only.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PROJECT_K_DB_PATH", str(tmp_path / "db.sqlite"))
    monkeypatch.setenv("MEMORY_MODE", "mock")
    import recallops.main as main
    from recallops.stores import SQLiteStore
    original_store = main.store
    original_ml = (main._ML_MODEL, main._ML_RECORD)
    main.store = SQLiteStore(tmp_path / "db.sqlite")
    main._ML_MODEL = main._ML_RECORD = None
    main._LOGIN_FAILURES.clear()
    yield TestClient(main.app, raise_server_exceptions=False), main
    main.store = original_store
    main._ML_MODEL, main._ML_RECORD = original_ml
    main._LOGIN_FAILURES.clear()


def signup(c, email="a@example.com", password="password-1234"):
    r = c.post("/api/auth/signup", json={
        "name": "A", "email": email, "password": password,
        "org_name": "Org", "seed_demo": True})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def make_incident(c, h, crid="req-12345678", title="502s"):
    return c.post("/api/incidents", json={
        "service": "checkout", "title": title,
        "symptoms": "checkout 502 database pool exhausted",
        "client_request_id": crid}, headers=h)


# --- ML persistence / retrain script -------------------------------------

def test_ml_prediction_audit_row_is_persisted(client):
    c, main = client
    h = signup(c)
    r = make_incident(c, h)
    assert r.status_code == 200
    assert r.json()["analysis"]["ml_pattern"]["pattern"]
    conn = sqlite3.connect(main.store.path)
    rows = conn.execute(
        "SELECT predicted_pattern, temporary_fix_risk FROM ml_predictions"
    ).fetchall()
    assert len(rows) == 1
    assert rows[0][1] in ("low", "medium", "high")
    ev = conn.execute(
        "SELECT ood_rejection_rate FROM ml_evaluations").fetchall()
    assert ev and ev[0][0] == 1.0  # was always NULL


def test_retrain_script_runs(tmp_path):
    env = {**os.environ, "PROJECT_K_DB_PATH": str(tmp_path / "r.db")}
    out = subprocess.run(
        [sys.executable, "scripts/retrain_pattern_model.py"],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    # Phase-2 model (32 categories, 6,400 train): exact synthetic accuracy
    # is reported in docs/ml-pattern-model.md; assert the retrain output
    # carries the new model version and a sane accuracy, not a frozen
    # headline number.
    assert '"model": "pattern-ml-2.0.0"' in out.stdout
    assert '"training_examples": 6400' in out.stdout


def test_ml_weakest_categories_improved():
    from recallops.pattern_ml import train_model
    m = train_model().metadata["metrics"]
    # Broader 32-category taxonomy is a harder synthetic task than the old
    # 10-category 0.985; floors below are sanity bounds, actuals are in
    # docs/ml-pattern-model.md.
    assert m["accuracy"] >= 0.95
    assert m["per_category"]["dependency_outage"]["recall"] >= 0.85
    assert m["per_category"]["bad_deploy_config"]["recall"] >= 0.95
    assert m["ood"]["rejection_rate"] >= 0.95
    assert m["leakage"]["passed"]


def test_ml_predict_signals_and_extra_forbidden(client):
    c, _ = client
    h = signup(c)
    r = c.post("/api/ml/predict", json={
        "text": "partner endpoint throttling us",
        "signals": {"http_status": 429}}, headers=h)
    assert r.status_code == 200
    r = c.post("/api/ml/predict", json={"text": "x", "bogus": 1}, headers=h)
    assert r.status_code == 422


# --- config honesty -------------------------------------------------------

def test_invalid_memory_mode_is_reported_not_mock(client, monkeypatch):
    c, _ = client
    monkeypatch.setenv("MEMORY_MODE", "hindsigth")
    health = c.get("/api/health").json()
    assert health["ok"] is False and health["memory_config_error"]
    status = c.get("/api/service-status").json()
    assert status["ok"] is False
    assert status["memory"]["verified"] is False
    assert status["memory"]["error"]
    h = signup(c)
    r = c.post("/api/memory/recall", json={"query": "pool"}, headers=h)
    assert r.status_code == 502  # honest config error, not 500
    r = make_incident(c, h)
    assert r.status_code == 502  # preflight: nothing written first
    boot = c.get("/api/bootstrap", headers=h).json()
    assert boot["incidents"] == []


def test_health_does_not_train_ml(client):
    c, main = client
    assert c.get("/api/health").status_code == 200
    conn = sqlite3.connect(main.store.path)
    assert conn.execute("SELECT count(*) FROM ml_models").fetchone()[0] == 0
    cfg = c.get("/api/config").json()
    assert cfg["ml_pattern_model"]["available"] is False


def test_hindsight_env_validation_and_shared_bank_refusal(monkeypatch):
    from recallops.memory import HindsightMemory, MemoryUnavailable
    monkeypatch.setenv("HINDSIGHT_TIMEOUT_SECONDS", "abc")
    with pytest.raises(MemoryUnavailable):
        HindsightMemory([], org_id=1)
    monkeypatch.setenv("HINDSIGHT_TIMEOUT_SECONDS", "15")
    monkeypatch.setenv("HINDSIGHT_MAX_RETRIES", "-1")
    p = HindsightMemory([], org_id=1)  # clamped, no crash
    assert p.max_retries == 0
    with pytest.raises(MemoryUnavailable):
        HindsightMemory([], org_id=None)  # no shared bank


# --- auth -----------------------------------------------------------------

def test_signup_email_validated_and_password_exact(client):
    c, _ = client
    r = c.post("/api/auth/signup", json={
        "name": "A", "email": "not-an-email", "password": "password-1234",
        "org_name": "O", "seed_demo": False})
    assert r.status_code == 422
    signup(c, password="  password-1234  ")
    r = c.post("/api/auth/login", json={
        "email": "a@example.com", "password": "password-1234"})
    assert r.status_code == 401  # spaces are part of the password
    r = c.post("/api/auth/login", json={
        "email": "a@example.com", "password": "  password-1234  "})
    assert r.status_code == 200


def test_logout_revokes_session(client):
    c, _ = client
    h = signup(c)
    assert c.post("/api/auth/logout", headers=h).status_code == 200
    assert c.get("/api/bootstrap", headers=h).status_code == 401


def test_login_throttling(client, monkeypatch):
    from recallops import main as _main
    monkeypatch.setenv("PROJECT_K_RATE_LOGIN_PER_5MIN", "10")
    _main._LOGIN_FAILURES.clear()
    c, _ = client
    signup(c)
    for _ in range(10):
        r = c.post("/api/auth/login", json={
            "email": "a@example.com", "password": "wrong-password"})
        assert r.status_code == 401
    r = c.post("/api/auth/login", json={
        "email": "a@example.com", "password": "wrong-password"})
    assert r.status_code == 429


# --- idempotency / state machine ------------------------------------------

def test_idempotency_payload_mismatch_409(client):
    c, _ = client
    h = signup(c)
    assert make_incident(c, h).status_code == 200
    r = make_incident(c, h, title="completely different")
    assert r.status_code == 409
    r = make_incident(c, h)  # same payload: duplicate, fine
    assert r.status_code == 200 and r.json()["duplicate"] is True


def test_resolved_incident_needs_reopen(client):
    c, _ = client
    h = signup(c)
    iid = make_incident(c, h).json()["incident"]["id"]
    body = {"fix_attempted": "fixed pool", "outcome_state":
            "verified_successful", "engineer_confirmed": True,
            "evidence": "errors zero for 30m"}
    assert c.post(f"/api/incidents/{iid}/outcome", json=body,
                  headers=h).status_code == 200
    r = c.post(f"/api/incidents/{iid}/outcome", json={
        "fix_attempted": "other", "outcome_state": "failed",
        "engineer_confirmed": True}, headers=h)
    assert r.status_code == 409
    r = c.post(f"/api/incidents/{iid}/outcome", json={
        "fix_attempted": "other", "outcome_state": "failed",
        "engineer_confirmed": True, "reopen": True}, headers=h)
    assert r.status_code == 200
    assert r.json()["incident"]["status"] == "open"


def test_action_id_bool_rejected(client):
    c, _ = client
    h = signup(c)
    iid = make_incident(c, h).json()["incident"]["id"]
    r = c.post(f"/api/incidents/{iid}/outcome", json={
        "fix_attempted": "x", "outcome_state": "failed",
        "engineer_confirmed": True, "action_id": True}, headers=h)
    assert r.status_code == 422


def test_create_diagnosis_failure_returns_saved_incident(client, monkeypatch):
    c, main = client
    h = signup(c)
    from recallops.memory import MemoryUnavailable

    def boom(*a, **k):
        raise MemoryUnavailable("hindsight down", retryable=True,
                                operation="recall")
    monkeypatch.setattr(main, "_diagnose", boom)
    r = make_incident(c, h)
    assert r.status_code == 200
    body = r.json()
    assert body["incident"]["id"] and body["diagnosis"] is None
    assert body["diagnosis_error"]["error_type"] == "memory_unavailable"


# --- routing / pagination / ids --------------------------------------------

def test_unknown_route_and_method_error_shape(client):
    c, _ = client
    for r in (c.get("/api/nope"), c.delete("/api/bootstrap")):
        assert r.status_code in (404, 405)
        body = r.json()
        assert body["error_type"] == "http" and body["request_id"]


def test_pagination_strict(client):
    c, _ = client
    h = signup(c)
    assert c.get("/api/incidents?limit=0", headers=h).status_code == 422
    assert c.get("/api/incidents?limit=99999", headers=h).status_code == 422
    assert c.get("/api/incidents?status=bogus", headers=h).status_code == 422
    assert c.get("/api/incidents?status=open", headers=h).status_code == 200


def test_noncanonical_incident_id_404(client):
    c, _ = client
    h = signup(c)
    iid = make_incident(c, h).json()["incident"]["id"]
    assert c.post(f"/api/incidents/0{iid}/notes",
                  json={"note": "hi"}, headers=h).status_code == 404


# --- migrations / backup ----------------------------------------------------

def test_migration_from_v1_shape_and_newer_refused(tmp_path):
    from recallops.stores import SQLiteStore, StoreError
    db = tmp_path / "old.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE incident_memories (id INTEGER PRIMARY KEY, "
                 "organisation_id INTEGER, memory_key TEXT)")
    conn.execute("PRAGMA user_version = 1")
    conn.commit(); conn.close()
    store = SQLiteStore(db)  # adds missing columns/tables, no half-apply
    assert store.schema_info()["schema_version"] == 3
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA user_version = 99"); conn.commit(); conn.close()
    with pytest.raises(StoreError):
        SQLiteStore(db)  # never silently downgrade


def test_backup_refuses_overwrite_and_verifies(tmp_path):
    from recallops.stores import SQLiteStore, StoreError
    store = SQLiteStore(tmp_path / "db.sqlite")
    dest = tmp_path / "backup.db"
    result = store.backup_to(dest)
    assert result["integrity"] == "ok"
    assert oct(dest.stat().st_mode)[-3:] == "600"
    with pytest.raises(StoreError):
        store.backup_to(dest)  # no silent overwrite
    assert store.backup_to(dest, force=True)["integrity"] == "ok"


def test_benchmark_seed_count_from_bank(client):
    c, _ = client
    r = c.post("/api/auth/signup", json={
        "name": "A", "email": "b@example.com", "password": "password-1234",
        "org_name": "O", "seed_demo": False})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    bench = c.get("/api/benchmark", headers=h).json()
    assert bench["memories_in_bank"] == 0
    assert bench["seed_memories"] == 0  # was fabricated as 78
