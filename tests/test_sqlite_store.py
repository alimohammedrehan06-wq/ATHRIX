"""Persistent local SQLite store tests (temp databases only, never the
repo's athrix.db). No live Hindsight or Groq call anywhere: mock TF-IDF
recomputes from stored records and is never presented as Hindsight."""
import hashlib
import json
import os
import pathlib
import sqlite3
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import recallops.main as main  # noqa: E402
from recallops.memory import MockMemory  # noqa: E402
from recallops.seed_data import SEED_MEMORIES  # noqa: E402
from recallops.stores import (SQLiteStore, StoreError, now_iso,  # noqa: E402
                              resolve_db_path)

PASSWORD = "correct-horse-123"


def store(tmp_path, **kw):
    return SQLiteStore(tmp_path / "athrix.db", **kw)


def signup(s, email="a@example.com", org="Org A"):
    return s.signup("Engineer A", email, PASSWORD, org)


def incident(**over):
    now = now_iso()
    body = {"scenario_id": "custom", "arc": "", "service": "Payments",
            "title": "Checkout pool exhausted",
            "symptoms": "Checkout requests time out waiting for a database "
                        "connection; idle sessions keep climbing.",
            "description": "Checkout requests time out waiting for a "
                           "database connection.",
            "environment": "production", "severity": "critical",
            "occurred_at": now, "client_request_id": None,
            "recent_change": "No deploy today",
            "logs": ["ERROR pool 200/200", "WARN idle sessions climbing"],
            "status": "open", "created_at_text": now, "updated_at_text": now}
    body.update(over)
    return body


def create(s, token, **over):
    body = incident(**over)
    return s.create_incident(token, body, {
        "kind": "incident", "title": f"Incident created: {body['title']}",
        "detail": body["service"], "event_at": now_iso()})


def outcome(state="verified_successful", **over):
    now = now_iso()
    body = {"memory_key": f"INC-{uuid.uuid4().hex[:8].upper()}",
            "fix_attempted": "Close database connections on failed "
                             "checkout paths",
            "outcome": {"verified_successful": "worked", "failed": "failed",
                        "inconclusive": "inconclusive"}[state],
            "outcome_state": state, "root_cause": "Connection leak",
            "recurrence": "", "evidence": "Idle sessions flat for one hour",
            "action_id": None, "client_request_id": None,
            "dangerous": False, "confirmed_at": now, "occurred_at": now,
            "timeline_kind": ("memory_retained"
                              if state == "verified_successful"
                              else "belief_corrected"),
            "timeline_detail": f"outcome -> {state}"}
    body.update(over)
    return body


def test_schema_real_tables_columns_indexes_and_wal(tmp_path):
    s = store(tmp_path)
    conn = sqlite3.connect(s.path)
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"organisations", "users", "sessions", "incidents",
            "incident_memories", "notes", "actions", "timeline",
            "audit"} <= tables
    indexes = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='index'")}
    assert {"idx_users_org", "idx_sessions_user", "idx_incidents_org",
            "idx_incidents_idempotency", "idx_memories_org",
            "idx_memories_idempotency", "idx_notes_org_incident",
            "idx_actions_org_incident", "idx_timeline_org",
            "idx_audit_org"} <= indexes
    # email and the session-token hash are unique (hence indexed) columns
    schema = " ".join(r[0] for r in conn.execute(
        "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL"))
    assert "email TEXT NOT NULL UNIQUE" in schema
    assert "token_hash TEXT NOT NULL UNIQUE" in schema
    assert "REFERENCES organisations(id)" in schema
    # JSON columns: incident logs + ML artifact/metrics/prediction payloads
    # (genuinely flexible, never queried by key); everything else is a
    # real column.
    assert schema.lower().count("_json") == 12  # + advanced: scopes/filters/steps/guardrails/payload
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    cols = {r[1] for r in conn.execute("PRAGMA table_info(incident_memories)")}
    assert {"memory_key", "outcome_state", "evidence", "confirmed_by_name",
            "source_incident_id", "simulated"} <= cols


def test_db_path_default_env_and_relative(monkeypatch, tmp_path):
    monkeypatch.delenv("ATHRIX_DB_PATH", raising=False)
    assert resolve_db_path() == ROOT / "athrix.db"
    monkeypatch.setenv("ATHRIX_DB_PATH", "data/mine.db")
    assert resolve_db_path() == ROOT / "data" / "mine.db"  # not the cwd
    # Absolute path, Windows-neutral: "/tmp/..." is drive-relative on
    # Windows (not absolute), so build the absolute path from tmp_path,
    # which is absolute on every platform.
    elsewhere = tmp_path / "elsewhere.db"
    assert elsewhere.is_absolute()
    monkeypatch.setenv("ATHRIX_DB_PATH", str(elsewhere))
    assert resolve_db_path() == elsewhere


def test_restart_new_instance_session_login_and_mock_recompute(tmp_path):
    s = store(tmp_path)
    a = signup(s)
    s.bulk_seed(a["token"], SEED_MEMORIES)
    inc = create(s, a["token"])["incident"]
    s.add_note(a["token"], inc["id"],
               {"note": "Idle sessions belong to Payments",
                "created_at_text": now_iso()})
    act = s.add_action(a["token"], inc["id"], {
        "action_text": "Count idle sessions by service", "state": "attempted",
        "source": "engineer", "dangerous": False,
        "created_at_text": now_iso()})["action"]
    out = s.record_outcome(a["token"], inc["id"],
                           outcome(action_id=act["id"]))

    restarted = SQLiteStore(s.path)  # new instance, same file = restart
    boot = restarted.bootstrap(a["token"])  # pre-restart session still valid
    assert boot["organisation"]["name"] == "Org A"
    assert len(boot["memories"]) == 79 and len(boot["incidents"]) == 1
    assert boot["incidents"][0]["logs"] == ["ERROR pool 200/200",
                                            "WARN idle sessions climbing"]
    assert boot["incidents"][0]["status"] == "resolved"
    assert boot["notes"][0]["note"].startswith("Idle sessions")
    assert boot["actions"][0]["state"] == "verified_successful"
    assert {t["kind"] for t in boot["timeline"]} >= {
        "incident", "note", "action_attempted", "memory_retained"}
    conn = sqlite3.connect(s.path)
    assert conn.execute("SELECT count(*) FROM audit").fetchone()[0] == \
        len(boot["timeline"])
    assert restarted.login("A@Example.com", PASSWORD)["user"]["id"] == \
        a["user"]["id"]
    # Mock memory is not persistence of its own: TF-IDF recomputes from the
    # stored records, and says plainly that it is not Hindsight.
    provider = MockMemory(boot["memories"], boot["organisation"]["id"])
    hits = provider.recall("database connection pool exhausted idle sessions")
    assert hits and provider.is_hindsight is False
    assert out["memory"]["id"] in {m["id"] for m in boot["memories"]}


def test_structured_records_survive_a_fresh_process(tmp_path):
    s = store(tmp_path)
    a = signup(s)
    inc = create(s, a["token"])["incident"]
    s.record_outcome(a["token"], inc["id"], outcome())
    # A genuinely separate process boots the whole app on the same file,
    # logs in over the API and reads the records back.
    script = (
        "import json\n"
        "from fastapi.testclient import TestClient\n"
        "from recallops.main import app\n"
        "c = TestClient(app)\n"
        "cfg = c.get('/api/config').json()\n"
        "tok = c.post('/api/auth/login', json={'email': 'a@example.com',"
        " 'password': '" + PASSWORD + "'}).json()['token']\n"
        "b = c.get('/api/bootstrap',"
        " headers={'Authorization': f'Bearer {tok}'}).json()\n"
        "print(json.dumps({'data_mode': cfg['data_mode'],"
        " 'incidents': [i['title'] for i in b['incidents']],"
        " 'logs': b['incidents'][0]['logs'],"
        " 'memories': [m['outcome_state'] for m in b['memories']],"
        " 'timeline': len(b['timeline'])}))\n")
    env = {**os.environ, "ATHRIX_DB_PATH": str(s.path),
           "MEMORY_MODE": "mock"}
    env.pop("LLM_MODE", None)
    r = subprocess.run([sys.executable, "-c", script], cwd=ROOT, env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    got = json.loads(r.stdout.strip().splitlines()[-1])
    assert got == {"data_mode": "sqlite",
                   "incidents": ["Checkout pool exhausted"],
                   "logs": ["ERROR pool 200/200", "WARN idle sessions climbing"],
                   "memories": ["verified_successful"], "timeline": 2}


def test_password_never_plaintext_and_token_stored_only_hashed(tmp_path):
    s = store(tmp_path)
    a = signup(s)
    conn = sqlite3.connect(s.path)
    salt, digest, iterations = conn.execute(
        "SELECT password_salt, password_hash, password_iterations "
        "FROM users").fetchone()
    assert digest != PASSWORD and len(salt) == 32 and iterations >= 200_000
    assert digest == hashlib.pbkdf2_hmac(
        "sha256", PASSWORD.encode(), bytes.fromhex(salt), iterations).hex()
    (token_hash,) = conn.execute("SELECT token_hash FROM sessions").fetchone()
    assert token_hash == hashlib.sha256(a["token"].encode()).hexdigest()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    raw = s.path.read_bytes()
    assert PASSWORD.encode() not in raw and a["token"].encode() not in raw


def test_session_expiry_and_bad_credentials(tmp_path):
    expired = store(tmp_path, session_ttl_seconds=-10)
    a = signup(expired)
    with pytest.raises(StoreError) as e:
        expired.bootstrap(a["token"])
    assert e.value.status == 401
    s = SQLiteStore(expired.path)  # normal TTL: a fresh login works
    assert s.bootstrap(s.login("a@example.com", PASSWORD)["token"])
    for email, pw in (("a@example.com", "wrong-password"),
                      ("nobody@example.com", PASSWORD)):
        with pytest.raises(StoreError) as e:
            s.login(email, pw)
        assert e.value.status == 401  # same answer either way
    with pytest.raises(StoreError) as e:  # duplicate email, any case
        s.signup("B", "A@EXAMPLE.COM", PASSWORD, "Org B")
    assert e.value.status == 400


def test_tenant_isolation_is_404_everywhere(tmp_path):
    s = store(tmp_path)
    a, b = signup(s), signup(s, "b@example.com", "Org B")
    inc = create(s, a["token"])["incident"]
    act = s.add_action(a["token"], inc["id"], {
        "action_text": "x", "state": "suggested", "source": "engineer",
        "dangerous": False, "created_at_text": now_iso()})["action"]
    assert s.bootstrap(b["token"])["incidents"] == []
    calls = [lambda: s.add_note(b["token"], inc["id"],
                                {"note": "n", "created_at_text": now_iso()}),
             lambda: s.add_action(b["token"], inc["id"], {
                 "action_text": "x", "state": "attempted",
                 "source": "engineer", "dangerous": False,
                 "created_at_text": now_iso()}),
             lambda: s.attempt_action(b["token"], inc["id"], act["id"], {}),
             lambda: s.record_outcome(b["token"], inc["id"], outcome())]
    for call in calls:
        with pytest.raises(StoreError) as e:
            call()
        assert e.value.status == 404  # never 403: existence is not leaked


def test_idempotency_incident_outcome_and_seed_across_restart(tmp_path):
    s = store(tmp_path)
    a = signup(s)
    first = create(s, a["token"], client_request_id="req-incident-1")
    again = create(s, a["token"], client_request_id="req-incident-1",
                   title="A different title on the retry")
    assert again["duplicate"] is True
    assert again["incident"]["id"] == first["incident"]["id"]
    assert again["incident"]["title"] == "Checkout pool exhausted"
    iid = first["incident"]["id"]
    out = s.record_outcome(a["token"], iid,
                           outcome(client_request_id="req-outcome-1"))
    restarted = SQLiteStore(s.path)
    retry = restarted.record_outcome(
        a["token"], iid, outcome(client_request_id="req-outcome-1"))
    assert retry["duplicate"] is True
    assert retry["memory"]["id"] == out["memory"]["id"]
    assert restarted.bulk_seed(a["token"], SEED_MEMORIES)["created"] == 78
    assert restarted.bulk_seed(a["token"], SEED_MEMORIES) == \
        {"created": 0, "skipped": 78}
    boot = restarted.bootstrap(a["token"])
    assert len(boot["incidents"]) == 1 and len(boot["memories"]) == 79


def test_five_outcome_states_server_enforced(tmp_path):
    s = store(tmp_path)
    a = signup(s)
    inc = create(s, a["token"])["incident"]
    suggested = s.add_action(a["token"], inc["id"], {
        "action_text": "Restart the database", "state": "suggested",
        "source": "ai_suggestion", "dangerous": False,
        "created_at_text": now_iso()})["action"]
    s.add_action(a["token"], inc["id"], {  # stays Suggested
        "action_text": "Read the deploy diff", "state": "suggested",
        "source": "ai_suggestion", "dangerous": False,
        "created_at_text": now_iso()})
    with pytest.raises(StoreError) as e:  # Suggested cannot be confirmed
        s.record_outcome(a["token"], inc["id"],
                         outcome(action_id=suggested["id"]))
    assert e.value.status == 409
    attempted = s.attempt_action(a["token"], inc["id"], suggested["id"],
                                 {"attempted_at": now_iso()})["action"]
    assert attempted["state"] == "attempted"
    with pytest.raises(StoreError) as e:  # and cannot be attempted twice
        s.attempt_action(a["token"], inc["id"], suggested["id"], {})
    assert e.value.status == 409
    s.add_action(a["token"], inc["id"], {  # stays Attempted
        "action_text": "Watch idle sessions", "state": "attempted",
        "source": "engineer", "dangerous": False,
        "created_at_text": now_iso()})
    s.record_outcome(a["token"], inc["id"],
                     outcome(action_id=suggested["id"]))
    for state in ("failed", "inconclusive"):
        other = create(s, a["token"], title=f"Incident {state}")["incident"]
        s.record_outcome(a["token"], other["id"], outcome(state))
    boot = s.bootstrap(a["token"])
    assert {x["state"] for x in boot["actions"]} == {
        "suggested", "attempted", "verified_successful", "failed",
        "inconclusive"}
    # Only confirmed outcomes became memories.
    assert {m["outcome_state"] for m in boot["memories"]} == {
        "verified_successful", "failed", "inconclusive"}


def test_corrupt_and_unavailable_database_are_honest_503s(tmp_path):
    corrupt = tmp_path / "corrupt.db"
    corrupt.write_bytes(b"this is not a sqlite database" * 40)
    with pytest.raises(StoreError) as e:
        SQLiteStore(corrupt)
    assert e.value.status == 503 and "corrupt" in str(e.value)
    assert "nothing was" in str(e.value)
    with pytest.raises(StoreError) as e:  # a directory is not a database
        SQLiteStore(tmp_path)
    assert e.value.status == 503
    blocker = tmp_path / "blocker"
    blocker.write_text("a file where a directory should be")
    with pytest.raises(StoreError) as e:
        SQLiteStore(blocker / "db" / "athrix.db")
    assert e.value.status == 503


def test_concurrent_writers_do_not_corrupt_or_lose_records(tmp_path):
    s = store(tmp_path)
    a = signup(s)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(
            lambda n: create(s, a["token"], title=f"Incident {n}",
                             client_request_id=f"req-thread-{n}"),
            range(16)))
    assert len({r["incident"]["id"] for r in results}) == 16
    assert len(s.bootstrap(a["token"])["incidents"]) == 16


def test_api_sqlite_mode_and_removed_rate_limit_fields():
    c = TestClient(main.app)
    cfg = c.get("/api/config").json()
    assert cfg["data_mode"] == "sqlite" and "xano_free_limit" not in cfg
    assert main.store.path != ROOT / "athrix.db"  # tests use a temp DB
    email = f"sqlite-{uuid.uuid4().hex[:10]}@example.com"
    tok = c.post("/api/auth/signup", json={
        "name": "A", "email": email, "password": PASSWORD,
        "org_name": "API org", "seed_demo": False}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    created = c.post("/api/incidents", headers=h, json={
        "service": "Payments", "title": "Pool exhausted",
        "description": "Checkout times out waiting for a connection",
        "client_request_id": uuid.uuid4().hex}).json()
    iid = created["incident"]["id"]
    payloads = [created, c.get("/api/health").json(),
                c.get("/api/service-status").json(),
                c.post(f"/api/incidents/{iid}/analysis", headers=h).json(),
                c.post("/api/memory/recall", headers=h,
                       json={"query": "pool"}).json(),
                c.post("/api/memory/reflect", headers=h, json={}).json()]
    for payload in payloads:
        assert "xano_calls" not in payload and "xano_free_limit" not in payload


def test_seed_script_logs_in_to_local_sqlite_and_is_idempotent(tmp_path,
                                                                monkeypatch,
                                                                capsys):
    from scripts import seed
    s = store(tmp_path)
    a = signup(s)
    monkeypatch.setenv("ATHRIX_DB_PATH", str(s.path))
    monkeypatch.setenv("SEED_EMAIL", "a@example.com")
    monkeypatch.setenv("SEED_PASSWORD", PASSWORD)
    monkeypatch.setattr(sys, "argv", ["seed"])  # no --hindsight: nothing live
    seed.main()
    seed.main()
    out = capsys.readouterr().out
    assert "Local SQLite bulk seed" in out and PASSWORD not in out
    assert len(s.bootstrap(a["token"])["memories"]) == 78
