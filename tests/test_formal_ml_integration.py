"""Formal redesign + ML integration + DB/backend alignment tests."""
import re
from pathlib import Path

from fastapi.testclient import TestClient

from recallops.main import app
from recallops.stores import SQLiteStore

ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)


def _auth(email):
    r = client.post("/api/auth/signup", json={
        "name": "Formal Tester", "email": email, "password": "password-1234",
        "org_name": "Formal Org", "seed_demo": True})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_formal_css_no_neon():
    css = (ROOT / "dist/styles.css").read_text().lower()
    for banned in ("gradient", "glow", "neon", "radial", "backdrop-filter"):
        assert banned not in css
    assert "color-scheme:light" in css.replace(" ", "")
    assert "georgia" in css


def test_schema_version_tables_and_backup(tmp_path):
    store = SQLiteStore(tmp_path / "db.sqlite")
    info = store.schema_info()
    assert info["schema_version"] == 8
    assert info["table_count"] == 49
    assert info["integrity"] == "ok"
    assert info["foreign_key_violations"] == 0
    for table in ("organisations", "users", "sessions", "incidents",
                  "incident_memories", "notes", "actions", "timeline",
                  "audit", "schema_migrations", "ml_models",
                  "ml_evaluations", "ml_predictions",
                  "mfa_recovery_codes", "mfa_challenges", "sso_states"):
        assert table in info["tables"]
    backup = store.backup_to(tmp_path / "backup.db")
    assert backup["bytes"] > 0
    assert SQLiteStore(tmp_path / "backup.db").schema_info()["integrity"] == "ok"


def test_ml_model_endpoint_and_prediction():
    headers = _auth("ml1@example.com")
    r = client.get("/api/ml/model", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["advisory_only"] is True
    assert body["model"]["training_examples"] >= 1000
    metrics = body["metrics"]
    assert metrics["accuracy"] >= 0.8
    assert metrics["max_train_eval_similarity"] <= 0.5
    assert metrics["max_train_seed_similarity"] <= 0.5
    r = client.post("/api/ml/predict", headers=headers, json={
        "text": "database connection pool exhausted, threads waiting for "
                "a free connection, timeouts acquiring connections"})
    assert r.status_code == 200, r.text
    pred = r.json()
    assert pred["advisory_only"] is True and pred["auto_execute"] is False
    assert len(pred["top3"]) == 3


def test_incident_analysis_includes_ml_and_pagination():
    headers = _auth("ml2@example.com")
    r = client.post("/api/incidents", headers=headers, json={
        "title": "Checkout errors", "service": "Payments",
        "description": "connection pool exhausted, requests queue waiting "
                       "for database connections and time out",
        "environment": "production", "severity": "high"})
    assert r.status_code == 200, r.text
    ml = r.json()["analysis"]["ml_pattern"]
    assert ml["advisory_only"] is True
    assert "top3" in ml or ml.get("available") is False
    page = client.get("/api/incidents?limit=1&offset=0", headers=headers)
    assert page.status_code == 200
    assert page.json()["total"] >= 1 and len(page.json()["items"]) == 1
    mem = client.get("/api/memories?limit=5&offset=0", headers=headers)
    assert mem.status_code == 200
    assert mem.json()["total"] == 78 and mem.json()["has_more"] is True
    # tenant isolation on paginated lists
    other = _auth("ml3@example.com")
    assert client.get("/api/incidents", headers=other).json()["total"] == 0


def test_frontend_calls_map_to_routes():
    api = (ROOT / "dist/api.js").read_text()
    main = (ROOT / "recallops/main.py").read_text()
    routes = set(re.findall(r'@app\.(?:get|post|delete|put|patch)\("([^"]+)"', main))
    for call in re.findall(r'"(/api/[^"?]+)', api):
        assert any(call == r or r.startswith(call) for r in routes), call
    assert "/api/ml/model" in routes and "/api/ml/predict" in routes
