"""RT-01 (Decepticon-methodology red team, 2026-12-25): production
/api/service-status and /api/config must require a VALID session.
A forged Bearer token or forged session cookie must behave exactly
like no credential (401 / redacted), not unlock full detail."""
import uuid

from fastapi.testclient import TestClient

from recallops import main
from recallops.main import app

client = TestClient(app)
FORGED = {"Authorization": "Bearer forgedforgedforged"}


def _valid_token():
    r = client.post("/api/auth/signup", json={
        "name": "RT Tester",
        "email": f"rt-{uuid.uuid4().hex[:10]}@example.com",
        "password": "password-1234", "org_name": "RT Org",
        "seed_demo": False})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def test_rt01_forged_bearer_service_status_401_in_production(monkeypatch):
    monkeypatch.setattr(main, "_PRODUCTION", True)
    client.cookies.clear()
    assert client.get("/api/service-status",
                      headers=FORGED).status_code == 401


def test_rt01_forged_cookie_service_status_401_in_production(monkeypatch):
    monkeypatch.setattr(main, "_PRODUCTION", True)
    client.cookies.clear()
    client.cookies.set("projectk_session", "forgedforged")
    try:
        assert client.get("/api/service-status").status_code == 401
    finally:
        client.cookies.clear()


def test_rt01_forged_bearer_config_redacted_in_production(monkeypatch):
    monkeypatch.setattr(main, "_PRODUCTION", True)
    client.cookies.clear()
    body = client.get("/api/config", headers=FORGED).json()
    assert body["service_status"] == {"detail": "auth required in production"}


def test_rt01_forged_cookie_config_redacted_in_production(monkeypatch):
    monkeypatch.setattr(main, "_PRODUCTION", True)
    client.cookies.clear()
    client.cookies.set("projectk_session", "forgedforged")
    try:
        body = client.get("/api/config").json()
        assert body["service_status"] == {
            "detail": "auth required in production"}
    finally:
        client.cookies.clear()


def test_rt01_valid_session_still_gets_detail_in_production(monkeypatch):
    token = _valid_token()
    monkeypatch.setattr(main, "_PRODUCTION", True)
    client.cookies.clear()
    h = {"Authorization": f"Bearer {token}"}
    r = client.get("/api/service-status", headers=h)
    assert r.status_code == 200 and "database" in r.json()
    body = client.get("/api/config", headers=h).json()
    assert "database" in body["service_status"]


def test_rt01_local_mode_unchanged(monkeypatch):
    monkeypatch.setattr(main, "_PRODUCTION", False)
    client.cookies.clear()
    assert client.get("/api/service-status").status_code == 200
    assert "database" in client.get("/api/config").json()["service_status"]
