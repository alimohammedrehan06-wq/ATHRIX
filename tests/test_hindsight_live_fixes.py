"""Regression tests for the live-Hindsight fixes (ported equivalently
from the VS Code Copilot session that live-verified Hindsight on
2026-12-17 on a team laptop, throwaway bank
recallops-verify-test-edc006b7).

Fake Hindsight client ONLY: no test here makes a live call, creates a
real bank, or uses a real key. Covered: consistent worker-thread
affinity for SDK calls, first-use bank creation (once per process per
bank, explicit ensure_bank still writes, already-exists is success),
read-only persistence mode (no create/retain), client cleanup in
memory.py, provider cleanup after operations in main.py, and honest
verify-script status text. The Windows-neutral absolute DB path test
lives in tests/test_sqlite_store.py.
"""
import os
import pathlib
import sys
import threading
import time
import uuid
from types import SimpleNamespace

os.environ["MEMORY_MODE"] = "mock"
os.environ.pop("LLM_MODE", None)
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import recallops.main as main  # noqa: E402
import recallops.memory as memory  # noqa: E402
from recallops.memory import (HindsightMemory, MemoryUnavailable,  # noqa: E402
                              MockMemory)
from scripts import verify_hindsight  # noqa: E402

FAKE_KEY = "test-key-not-real"
MEMORY = {"id": "INC-LIVE-1", "arc": "custom-1", "service": "Payments",
          "title": "Checkout database connection pool exhausted",
          "symptoms": "Checkout requests time out waiting for a database "
                      "connection; idle sessions keep climbing.",
          "recent_change": "No deploy today",
          "fix_attempted": "Close connections on failed checkout paths",
          "outcome": "worked", "outcome_state": "verified_successful",
          "root_cause": "Connection leak on failed checkout paths",
          "recommended_fix": "Close connections on failed paths",
          "evidence": "Idle sessions flat for one hour",
          "environment": "simulated", "severity": "critical",
          "simulated": True, "source": "live-outcome"}


class FakeHindsight:
    """Records (operation, thread_id) for every SDK call."""

    def __init__(self, fail=None, fail_ops=()):
        self.calls = []          # [(name, thread_id)]
        self.kwargs = {}         # name -> last kwargs
        self.fail = fail         # exception raised by fail_ops (or all)
        self.fail_ops = set(fail_ops)
        self.closed = threading.Event()

    def _record(self, name, kw):
        self.calls.append((name, threading.get_ident()))
        self.kwargs[name] = kw
        if self.fail and (not self.fail_ops or name in self.fail_ops):
            raise self.fail

    def names(self):
        return [n for n, _ in self.calls]

    def create_bank(self, **kw):
        self._record("create_bank", kw)
        return SimpleNamespace(bank_id=kw.get("bank_id"))

    def retain(self, **kw):
        self._record("retain", kw)
        return SimpleNamespace(id="provider-side-id")

    def recall(self, **kw):
        self._record("recall", kw)
        return SimpleNamespace(results=[
            SimpleNamespace(metadata={"incident_id": MEMORY["id"]},
                            document_id="recallops-INC-LIVE-1",
                            text="fact")])

    def reflect(self, **kw):
        self._record("reflect", kw)
        return SimpleNamespace(
            text="Observed: INC-LIVE-1.",
            based_on=SimpleNamespace(memories=[
                {"id": "m1", "document_id": "recallops-INC-LIVE-1",
                 "metadata": {"incident_id": MEMORY["id"]}, "text": "fact"}]))

    def close(self):
        self.calls.append(("close", threading.get_ident()))
        self.closed.set()


def provider(fake, monkeypatch, **over):
    """Unique bank per test: first-use creation is process-wide, so
    tests must not share a bank or they would see each other's ensure."""
    monkeypatch.setenv("HINDSIGHT_API_KEY", FAKE_KEY)
    monkeypatch.setenv("HINDSIGHT_BASE_URL", "https://api.hindsight.ai")
    p = HindsightMemory([MEMORY],
                        bank_id=f"recallops-test-{uuid.uuid4().hex[:12]}",
                        **over)
    p._client, p.max_retries = fake, 0
    return p


# ---- worker-thread affinity ----

def test_all_sdk_calls_and_close_share_one_worker_thread(monkeypatch):
    fake = FakeHindsight()
    p = provider(fake, monkeypatch)
    p.retain(MEMORY)
    assert [h["memory"]["id"] for h in p.recall("pool timeouts")] == \
        ["INC-LIVE-1"]
    p.reflect("patterns?", [], mode="patterns")
    p.observations()
    assert p.close() is True
    assert fake.names() == ["create_bank", "retain", "recall", "reflect",
                            "recall", "close"]  # observations = recall
    threads = {tid for _, tid in fake.calls}
    assert len(threads) == 1                       # one consistent worker
    assert threads != {threading.get_ident()}      # never the caller thread


def test_retries_stay_on_the_same_worker_thread(monkeypatch):
    monkeypatch.setattr(memory.time, "sleep", lambda s: None)
    fake = FakeHindsight(fail=ConnectionError("connection refused"),
                         fail_ops={"recall"})
    p = provider(fake, monkeypatch)
    p.max_retries = 1
    with pytest.raises(MemoryUnavailable):
        p.recall("q")
    assert fake.names() == ["create_bank", "recall", "recall"]
    # Bank created once (not re-created on the retry), same thread.
    assert len({tid for _, tid in fake.calls}) == 1
    assert p.close() is True


# ---- first-use bank creation ----

def test_first_use_creates_bank_once_per_process_per_bank(monkeypatch):
    fake = FakeHindsight()
    p = provider(fake, monkeypatch)
    p.recall("q")
    p.retain(MEMORY)
    p.reflect("q", [])
    assert fake.names().count("create_bank") == 1
    assert fake.names()[0] == "create_bank"  # before the first operation
    kw = fake.kwargs["create_bank"]
    assert kw["bank_id"] == p.bank_id and kw["mission"]
    assert kw["disposition"] == {"skepticism": 4, "literalism": 4,
                                 "empathy": 2}
    assert p.close() is True

    # A new provider for the SAME bank (main.py creates one per request)
    # does not re-create it; a different bank still gets created.
    fake2 = FakeHindsight()
    p2 = provider(fake2, monkeypatch)
    p2.bank_id = p.bank_id
    p2.recall("q")
    assert fake2.names() == ["recall"]
    assert p2.close() is True

    fake3 = FakeHindsight()
    p3 = provider(fake3, monkeypatch)
    p3.recall("q")
    assert fake3.names() == ["create_bank", "recall"]
    assert p3.close() is True


def test_explicit_ensure_bank_always_writes_and_marks_ensured(monkeypatch):
    fake = FakeHindsight()
    p = provider(fake, monkeypatch, auto_create_bank=False)
    p.ensure_bank()                 # explicit call writes even read-only
    p.ensure_bank()                 # and again: caller asked for it
    assert fake.names() == ["create_bank", "create_bank"]
    p.recall("q")                   # read-only: no first-use creation
    assert fake.names() == ["create_bank", "create_bank", "recall"]
    assert p.close() is True


def test_already_existing_bank_is_first_use_success(monkeypatch):
    class Conflict(Exception):
        status_code = 409
    fake = FakeHindsight(fail=Conflict("bank already exists"),
                         fail_ops={"create_bank"})
    p = provider(fake, monkeypatch)
    assert p.recall("q")            # 409 on create does not fail recall
    p.retain(MEMORY)
    assert fake.names().count("create_bank") == 1  # marked ensured
    assert p.close() is True


def test_bank_creation_failure_surfaces_and_is_not_marked(monkeypatch):
    fake = FakeHindsight(fail=Exception(f"401 Unauthorized {FAKE_KEY}"),
                         fail_ops={"create_bank"})
    p = provider(fake, monkeypatch)
    with pytest.raises(MemoryUnavailable) as e:
        p.retain(MEMORY)
    assert "invalid credentials" in str(e.value)
    assert FAKE_KEY not in str(e.value)
    assert fake.names() == ["create_bank"]   # retain never attempted
    fake.fail = None                          # credentials fixed
    p.retain(MEMORY)                          # creation retried, then retain
    assert fake.names() == ["create_bank", "create_bank", "retain"]
    assert p.close() is True


def test_404_forgets_ensured_bank_so_next_use_recreates(monkeypatch):
    class NotFound(Exception):
        status_code = 404
    fake = FakeHindsight()
    p = provider(fake, monkeypatch)
    p.recall("q")
    assert fake.names() == ["create_bank", "recall"]
    fake.fail, fake.fail_ops = NotFound("bank not found"), {"recall"}
    with pytest.raises(MemoryUnavailable):
        p.recall("q")               # bank deleted server-side
    fake.fail = None
    p.recall("q")                   # recreated on next use, not stuck
    assert fake.names() == ["create_bank", "recall", "recall",
                            "create_bank", "recall"]
    assert p.close() is True


# ---- read-only mode / persistence ----

def test_read_only_provider_never_creates_bank(monkeypatch):
    fake = FakeHindsight()
    p = provider(fake, monkeypatch, auto_create_bank=False)
    p.recall("q")
    p.reflect("q", [], mode="patterns")
    assert fake.names() == ["recall", "reflect"]  # no write of any kind
    assert p.close() is True


class FakeVerifyProvider:
    """Stands in for HindsightMemory in verify-script main() tests."""

    def __init__(self):
        self.calls = []

    def ensure_bank(self):
        self.calls.append("ensure_bank")

    def retain(self, memory):
        self.calls.append(f"retain:{memory['id']}")
        return {"reference": f"recallops-{memory['id']}",
                "bank_id": "recallops-verify-test-fake",
                "retained_at": "2026-12-17T00:00:00Z", "is_hindsight": True}

    def recall(self, query, service=None, limit=8):
        self.calls.append("recall")
        return [{"rank": 1, "score": 0.9,
                 "memory": {"id": "VERIFY-VERIFIED-1",
                            "outcome_state": "verified_successful"}}]

    def reflect(self, query, hits, mode="incident"):
        self.calls.append("reflect")
        return {"text": "synthetic reflection",
                "based_on": [{"incident_id": "VERIFY-VERIFIED-1"}]}

    def close(self, timeout=None):
        self.calls.append("close")
        return True


VERIFY_ENV = {"HINDSIGHT_API_KEY": FAKE_KEY,
              "HINDSIGHT_BASE_URL": "https://api.hindsight.ai"}


def test_verify_persistence_is_read_only_and_closes(monkeypatch, capsys):
    fake = FakeVerifyProvider()
    seen = {}

    def fake_provider(bank_id, env, read_only=False):
        seen.update(bank_id=bank_id, read_only=read_only)
        return fake
    monkeypatch.setattr(verify_hindsight, "_provider", fake_provider)
    rc = verify_hindsight.main(
        [verify_hindsight.FLAG, "--check-persistence",
         "--bank-id", "recallops-verify-test-edc006b7"], environ=VERIFY_ENV)
    assert rc == 0
    assert seen == {"bank_id": "recallops-verify-test-edc006b7",
                    "read_only": True}
    # No ensure_bank, no retain: strictly recall/reflect, then cleanup.
    assert fake.calls == ["recall", "reflect", "close"]
    out = capsys.readouterr().out
    assert "read-only" in out and "UNTESTED" not in out
    assert "Live-verified 2026-12-17" in out


def test_verify_writing_run_creates_retains_and_closes(monkeypatch, capsys):
    fake = FakeVerifyProvider()
    seen = {}

    def fake_provider(bank_id, env, read_only=False):
        seen.update(bank_id=bank_id, read_only=read_only)
        return fake
    monkeypatch.setattr(verify_hindsight, "_provider", fake_provider)
    rc = verify_hindsight.main([verify_hindsight.FLAG], environ=VERIFY_ENV)
    assert rc == 0
    assert seen["read_only"] is False
    assert "-verify-test-" in seen["bank_id"]  # throwaway bank only
    assert fake.calls == ["ensure_bank", "retain:VERIFY-VERIFIED-1",
                          "retain:VERIFY-FAILED-1", "recall", "reflect",
                          "close"]
    out = capsys.readouterr().out
    assert "UNTESTED" not in out and "Live-verified 2026-12-17" in out
    assert FAKE_KEY not in out


def test_verify_provider_read_only_disables_first_use_creation(monkeypatch):
    p = verify_hindsight._provider("recallops-verify-test-x", VERIFY_ENV,
                                   read_only=True)
    assert p.auto_create_bank is False
    assert p.close() is True  # never used: no thread, no client, no call
    p = verify_hindsight._provider("recallops-verify-test-x", VERIFY_ENV)
    assert p.auto_create_bank is True
    assert p.close() is True


def test_verify_status_text_is_honest_about_live_verification():
    doc = verify_hindsight.__doc__
    assert "LIVE-VERIFIED 2026-12-17" in doc
    assert "recallops-verify-test-edc006b7" in doc
    assert "UNTESTED" not in doc
    assert "still WRITES synthetic data" in doc  # re-run is not read-only
    assert "strictly read-only" in doc           # persistence mode is


# ---- client cleanup ----

def test_close_is_idempotent_and_releases_client_once(monkeypatch):
    fake = FakeHindsight()
    p = provider(fake, monkeypatch)
    p.recall("q")
    assert p.close() is True
    assert p.close() is True
    assert fake.names().count("close") == 1
    assert p._client is None and p._executor is None


def test_close_when_never_used_spawns_nothing(monkeypatch):
    fake = FakeHindsight()
    p = provider(fake, monkeypatch)
    p._client = None  # as constructed: lazy client, lazy worker
    assert p.close() is True
    assert fake.calls == []
    assert MockMemory([MEMORY]).close() is True
    with MockMemory([MEMORY]) as mock:
        assert mock.recall("pool") is not None


def test_close_after_timeout_is_bounded_and_cleanup_still_runs(monkeypatch):
    fake = FakeHindsight()
    slow_recall = fake.recall

    def slow(**kw):
        time.sleep(0.4)
        return slow_recall(**kw)
    fake.recall = slow
    p = provider(fake, monkeypatch)
    p.timeout = 0.05
    with pytest.raises(MemoryUnavailable) as e:
        p.recall("q")
    assert "timed out" in str(e.value)
    started = time.perf_counter()
    assert p.close(timeout=0.05) is False       # bounded, does not hang
    assert time.perf_counter() - started < 0.35
    assert fake.closed.wait(timeout=2)          # queued cleanup still ran
    assert fake.names()[-1] == "close"


def test_provider_reusable_after_close_without_recreating_bank(monkeypatch):
    fake = FakeHindsight()
    p = provider(fake, monkeypatch)
    p.recall("q")
    assert p.close() is True
    fake2 = FakeHindsight()
    p._client = fake2
    p.recall("q")   # fresh client/worker; bank registry kept server-side
    assert fake2.names() == ["recall"]
    assert p.close() is True


def test_context_manager_closes_provider(monkeypatch):
    fake = FakeHindsight()
    with provider(fake, monkeypatch) as p:
        p.recall("q")
    assert fake.names()[-1] == "close"


# ---- main.py closes providers after operations ----

class TrackingProvider:
    name = "hindsight"
    is_hindsight = True
    evidence_threshold = 0.45
    min_top_score = 0.50
    last_unmapped_count = 0

    def __init__(self, fail_recall=False):
        self.calls = []
        self.fail_recall = fail_recall

    def recall(self, query, service=None, limit=12):
        self.calls.append("recall")
        if self.fail_recall:
            raise MemoryUnavailable("fake recall failure", retryable=True,
                                    operation="recall")
        return []

    def reflect(self, query, hits, mode="incident"):
        self.calls.append("reflect")
        return {"text": "fake reflection", "based_on": [],
                "source": "hindsight", "is_hindsight": True,
                "label": "Hindsight reflect based_on citations"}

    def retain(self, memory):
        self.calls.append("retain")
        return {"retained": memory["id"], "reference": "recallops-x",
                "retained_at": "2026-12-17T00:00:00Z",
                "provider": "hindsight", "is_hindsight": True,
                "bank_id": "recallops-1", "document_id": "recallops-x"}

    def close(self, timeout=None):
        self.calls.append("close")
        return True


def test_main_closes_provider_after_every_operation(monkeypatch):
    created = []

    def fake_get_provider(memories=None, org_id=None):
        p = TrackingProvider()
        created.append(p)
        return p
    monkeypatch.setattr(main, "get_provider", fake_get_provider)
    client = TestClient(main.app)
    email = f"live-{uuid.uuid4().hex[:10]}@example.com"
    token = client.post("/api/auth/signup", json={
        "name": "Test Engineer", "email": email,
        "password": "password-123", "org_name": "Live-fix org",
        "seed_demo": False}).json()["token"]
    hdr = {"Authorization": f"Bearer {token}"}

    # Incident create -> diagnosis (recall+reflect), then outcome retain.
    r = client.post("/api/incidents", headers=hdr, json={
        "service": "Payments", "title": "Pool exhausted",
        "description": "Checkout times out waiting for a connection",
        "client_request_id": uuid.uuid4().hex})
    assert r.status_code == 200, r.text
    iid = r.json()["incident"]["id"]
    r = client.post(f"/api/incidents/{iid}/outcome", headers=hdr, json={
        "fix_attempted": "Close leaked connections",
        "outcome_state": "verified_successful",
        "evidence": "Idle sessions flat for one hour",
        "engineer_confirmed": True})
    assert r.status_code == 200, r.text
    assert client.post("/api/memory/recall", headers=hdr,
                       json={"query": "pool"}).status_code == 200
    assert client.post("/api/memory/reflect", headers=hdr,
                       json={}).status_code == 200
    assert client.post("/api/deploys/risk-check", headers=hdr, json={
        "service": "Payments", "change": "pool size change"}
    ).status_code == 200
    assert client.get("/api/benchmark", headers=hdr).status_code == 200

    # diagnose, retain, recall, reflect, deploy-risk, benchmark
    assert len(created) == 6, [p.calls for p in created]
    for p in created:
        assert p.calls[-1] == "close", p.calls
        assert p.calls.count("close") == 1, p.calls


def test_main_closes_provider_when_operation_fails(monkeypatch):
    created = []

    def fake_get_provider(memories=None, org_id=None):
        p = TrackingProvider(fail_recall=True)
        created.append(p)
        return p
    monkeypatch.setattr(main, "get_provider", fake_get_provider)
    client = TestClient(main.app)
    email = f"live-{uuid.uuid4().hex[:10]}@example.com"
    token = client.post("/api/auth/signup", json={
        "name": "Test Engineer", "email": email,
        "password": "password-123", "org_name": "Live-fix org",
        "seed_demo": False}).json()["token"]
    hdr = {"Authorization": f"Bearer {token}"}
    r = client.post("/api/memory/recall", headers=hdr, json={"query": "x"})
    assert r.status_code == 502
    # Incident create: diagnosis fails, incident still saved, closed too.
    r = client.post("/api/incidents", headers=hdr, json={
        "service": "Payments", "title": "Pool exhausted",
        "description": "Checkout times out waiting for a connection",
        "client_request_id": uuid.uuid4().hex})
    assert r.status_code == 200 and r.json()["diagnosis_error"]
    assert len(created) == 2
    for p in created:
        assert p.calls == ["recall", "close"], p.calls
