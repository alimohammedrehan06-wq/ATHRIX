"""PROJECT-K PDF Phases 2-4 + Section 5 backend tests.

Temp local SQLite, fake Hindsight client and fake Groq transport ONLY. No
test here makes a live Hindsight or Groq call, creates a bank, or uses a
real key. Mock TF-IDF is never Hindsight; the fake-client tests verify the
adapter's mapping and error behaviour, not the live service (that gate is
scripts/verify_hindsight.py, live-verified 2026-12-17 on a team laptop;
regression coverage for those live fixes is in
tests/test_hindsight_live_fixes.py).

Persistence note: structured SQLite records DO survive a restart (proven
in tests/test_sqlite_store.py, including a fresh process). Mock TF-IDF
merely recomputes from those records; Hindsight experience persistence
was verified live 2026-12-17 (fresh-process recall), not by these tests.
"""
import json
import logging
import os
import pathlib
import re
import sys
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
from recallops.agent import diagnose_with_memory  # noqa: E402
from recallops.llm import LLMConfig, LLMReasoner  # noqa: E402
from recallops.memory import (HindsightMemory, MemoryUnavailable,  # noqa: E402
                              MockMemory, memory_metadata, memory_to_text)
from recallops.stores import SQLiteStore, StoreError  # noqa: E402
from scripts import verify_hindsight  # noqa: E402

client = TestClient(main.app)
FIXTURE = json.loads((ROOT / "fixtures" / "two_incident_demo.json").read_text())
FAKE_KEY = "test-key-not-real"


def hdr(t):
    return {"Authorization": f"Bearer {t}"}


def signup(seed=False):
    email = f"pdf-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/api/auth/signup", json={
        "name": "Test Engineer", "email": email, "password": "password-123",
        "org_name": "PDF test org", "seed_demo": seed})
    assert r.status_code == 200, r.text
    return r.json()["token"], email


def create(token, body):
    r = client.post("/api/incidents", headers=hdr(token),
                    json={**body, "client_request_id": uuid.uuid4().hex})
    assert r.status_code == 200, r.text
    return r.json()


# ---- 1. request correlation IDs + safe structured logs ----

def test_request_id_echoed_generated_and_in_errors():
    r = client.get("/api/health", headers={"X-Request-ID": "test-req-123"})
    assert r.headers["x-request-id"] == "test-req-123"
    r = client.get("/api/bootstrap", headers={"X-Request-ID": "test-req-123"})
    assert r.status_code == 401
    assert r.headers["x-request-id"] == "test-req-123"
    assert r.json()["request_id"] == "test-req-123"
    generated = client.get("/api/health").headers["x-request-id"]
    assert re.fullmatch(r"[A-Za-z0-9._-]{1,100}", generated)
    bad = client.get("/api/health",
                     headers={"X-Request-ID": "bad id with spaces!"})
    assert bad.headers["x-request-id"] != "bad id with spaces!"
    v = client.post("/api/incidents", json={})
    assert v.status_code == 422 and v.json()["request_id"]
    assert v.json()["request_id"] == v.headers["x-request-id"]


def test_structured_log_line_has_no_payload_query_or_token(caplog):
    token, _ = signup()
    with caplog.at_level(logging.INFO, logger="recallops.requests"):
        r = client.post("/api/incidents?api_key=querysecret123",
                        headers=hdr(token), json={
                            "service": "Payments", "title": "Log safety",
                            "description": "pool full token=payloadsecret123"})
    assert r.status_code == 200
    lines = [x.getMessage() for x in caplog.records
             if x.name == "recallops.requests"]
    assert lines
    joined = "\n".join(lines)
    for secret in ("querysecret123", "payloadsecret123", token):
        assert secret not in joined
    entry = json.loads(lines[-1])
    assert set(entry) == {"event", "method", "path", "status",
                          "latency_ms", "request_id"}
    assert entry["path"] == "/api/incidents" and entry["status"] == 200


# ---- 2. optional LLM layer (fake transport only) ----

INCIDENT = {"service": "Payments", "title": "Pool exhausted",
            "environment": "simulated", "severity": "high",
            "symptoms": "timeouts token=incidentsecret123",
            "recent_change": "none", "logs": ["ERROR pool"]}
RECALLED = [{"incident": "INC-1", "service": "Payments", "title": "Pool",
             "outcome": "worked", "outcome_state": "verified_successful",
             "root_cause": "leak", "fix_attempted": "close connections",
             "score": 0.5, "simulated": True}]


class FakeTransport:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append((method, url, headers,
                           json.loads(body) if body else None, timeout))
        status, data = self.responses.pop(0)
        if isinstance(data, Exception):
            raise data
        return status, data if isinstance(data, str) else json.dumps(data)


def groq_ok(content):
    return (200, {"choices": [{"message": {"content": json.dumps(content)}}]})


def reasoner(transport, env=None):
    cfg = LLMConfig(env or {"LLM_MODE": "groq", "GROQ_API_KEY": FAKE_KEY})
    return LLMReasoner(cfg, transport=transport, sleep=lambda s: None)


def test_llm_disabled_by_default_and_without_key_makes_no_call():
    def explode(*a):
        raise AssertionError("disabled LLM must not call anything")
    for env in ({}, {"LLM_MODE": "groq"}, {"LLM_MODE": "banana",
                                           "GROQ_API_KEY": FAKE_KEY},
                {"GROQ_API_KEY": FAKE_KEY}):
        out = LLMReasoner(LLMConfig(env), transport=explode).reason(
            INCIDENT, RECALLED)
        assert out["status"] == "disabled" and out["summary"] is None
        assert out["leads"] == [] and out["cited_incident_ids"] == []


def test_llm_ok_validated_evidence_only_and_secret_free_prompt():
    fake = FakeTransport([groq_ok({
        "summary": "Pool timeouts; one verified prior leak.",
        "leads": ["Check idle sessions on failed paths"],
        "missing_evidence": ["First-check result"],
        "cited_incident_ids": ["INC-1"]})])
    out = reasoner(fake).reason(INCIDENT, RECALLED)
    assert out["status"] == "ok" and out["cited_incident_ids"] == ["INC-1"]
    assert out["provider"] == "groq"
    assert out["model"] == "openai/gpt-oss-120b"
    assert "not" in out["note"] and "facts" in out["note"]
    method, url, headers, body, _ = fake.calls[0]
    assert url == "https://api.groq.com/openai/v1/chat/completions"
    assert body["model"] == "openai/gpt-oss-120b" and body["temperature"] == 0
    assert "incidentsecret123" not in json.dumps(body)  # redacted prompt
    assert FAKE_KEY not in json.dumps(body)
    assert headers["Authorization"] == f"Bearer {FAKE_KEY}"
    assert "INC-1" in body["messages"][1]["content"]


@pytest.mark.parametrize("content", [
    "not json at all",
    {"summary": "s", "leads": [], "missing_evidence": [],
     "cited_incident_ids": ["INC-INVENTED"]},          # unknown citation
    {"summary": "s", "leads": "oops", "missing_evidence": [],
     "cited_incident_ids": []},                        # wrong type
    {"summary": "s", "leads": [], "missing_evidence": [],
     "cited_incident_ids": [], "root_cause": "x"},     # extra key
    {"summary": "", "leads": [], "missing_evidence": [],
     "cited_incident_ids": []},                        # empty summary
])
def test_llm_malformed_or_fabricated_output_rejected_whole(content):
    response = (200, {"choices": [{"message": {"content":
                 content if isinstance(content, str) else json.dumps(content)}}]})
    out = reasoner(FakeTransport([response])).reason(INCIDENT, RECALLED)
    assert out["status"] == "invalid_output"
    assert out["summary"] is None and out["leads"] == []


def test_llm_timeout_offline_credentials_and_bounded_retry():
    out = reasoner(FakeTransport([(0, TimeoutError("slow"))])).reason(
        INCIDENT, RECALLED)
    assert out["status"] == "unavailable" and "unchanged" in out["note"]
    out = reasoner(FakeTransport([(0, OSError("refused"))])).reason(
        INCIDENT, RECALLED)
    assert out["status"] == "unavailable"
    fake = FakeTransport([(401, {"error": "bad key " + FAKE_KEY})])
    out = reasoner(fake).reason(INCIDENT, RECALLED)
    assert out["status"] == "unavailable" and "credentials" in out["note"]
    assert FAKE_KEY not in json.dumps(out) and len(fake.calls) == 1  # no retry
    fake = FakeTransport([(503, {}), groq_ok({
        "summary": "s", "leads": [], "missing_evidence": [],
        "cited_incident_ids": []})])
    assert reasoner(fake).reason(INCIDENT, RECALLED)["status"] == "ok"
    assert len(fake.calls) == 2  # one bounded retry for 5xx


def test_llm_status_configured_never_claimed_verified(monkeypatch):
    s = client.get("/api/service-status").json()["llm"]
    assert s["mode"] == "disabled" and s["configured"] is False
    assert s["verified"] is False
    monkeypatch.setenv("LLM_MODE", "groq")
    monkeypatch.setenv("GROQ_API_KEY", FAKE_KEY)
    r = client.get("/api/service-status")
    s = r.json()["llm"]
    assert s["configured"] is True and s["verified"] is None  # not probed
    assert s["model"] == "openai/gpt-oss-120b" and FAKE_KEY not in r.text
    assert client.get("/api/config").json()["llm"]["configured"] is True


def test_llm_unavailable_never_blocks_analysis(monkeypatch):
    fake = FakeTransport([(0, TimeoutError("slow"))])
    monkeypatch.setattr(main, "reason_about",
                        lambda i, e: reasoner(fake).reason(i, e))
    token, _ = signup()
    r = create(token, FIXTURE["first_incident"])
    assert r["analysis"]["llm"]["status"] == "unavailable"
    assert r["analysis"]["suggestions"] and r["incident"]["id"]  # core intact


# ---- 4/5. Hindsight adapter with a fake client (never live) ----

MEMORY = {"id": "INC-T1", "arc": "custom-1", "service": "Payments",
          "title": "Checkout database connection pool exhausted",
          "symptoms": FIXTURE["first_incident"]["description"],
          "recent_change": "No deploy today",
          "fix_attempted": FIXTURE["verified_outcome"]["fix_attempted"],
          "outcome": "worked", "outcome_state": "verified_successful",
          "root_cause": "Connection leak in Payments on failed checkout paths",
          "recommended_fix": "Close connections on failed paths",
          "evidence": "Idle sessions flat for one hour",
          "environment": "simulated", "severity": "critical",
          "source_incident_id": 1, "confirmed_by_name": "Test Engineer",
          "confirmed_by_email": "person@example.com",
          "confirmed_at": "2026-12-16T10:00:00Z",
          "occurred_at": "2026-12-16T10:00:00Z",
          "simulated": True, "source": "live-outcome"}


class FakeHindsight:
    def __init__(self, fail=None):
        self.calls, self.fail = [], fail

    def _maybe_fail(self):
        if self.fail:
            raise self.fail

    def create_bank(self, **kw):
        self.calls.append(("create_bank", kw)); return SimpleNamespace()

    def retain(self, **kw):
        self.calls.append(("retain", kw)); self._maybe_fail()
        return SimpleNamespace(id="provider-side-id")

    def recall(self, **kw):
        self.calls.append(("recall", kw)); self._maybe_fail()
        return SimpleNamespace(results=[
            SimpleNamespace(metadata={"incident_id": "INC-T1"},
                            document_id="recallops-INC-T1", text="fact"),
            SimpleNamespace(metadata={}, document_id="unknown-doc",
                            text="unmappable, kept out of evidence"),
            SimpleNamespace(metadata={"incident_id": "INC-T1"},
                            document_id="recallops-INC-T1", text="dupe")])

    def reflect(self, **kw):
        self.calls.append(("reflect", kw)); self._maybe_fail()
        return SimpleNamespace(
            text="Observed: INC-T1. Interpretation: leaks may recur.",
            based_on=SimpleNamespace(memories=[
                {"id": "m1", "document_id": "recallops-INC-T1",
                 "metadata": {"incident_id": "INC-T1"}, "text": "fact"}]))


def hindsight(fake, monkeypatch, **over):
    monkeypatch.setenv("HINDSIGHT_API_KEY", FAKE_KEY)
    monkeypatch.setenv("HINDSIGHT_BASE_URL", "https://api.hindsight.ai")
    p = HindsightMemory([MEMORY], org_id=7)
    p._client, p.max_retries = fake, 0
    for k, v in over.items():
        setattr(p, k, v)
    return p


def test_hindsight_retain_recall_reflect_happy_paths_fake_client(monkeypatch):
    fake = FakeHindsight()
    p = hindsight(fake, monkeypatch)
    assert p.bank_id.endswith("-7")  # per-organisation bank
    p.ensure_bank()
    out = p.retain({**MEMORY, "symptoms": MEMORY["symptoms"]
                    + " token=retainsecret123"})
    assert out["is_hindsight"] is True and out["provider"] == "hindsight"
    assert out["reference"] == out["document_id"] == "recallops-INC-T1"
    assert out["bank_id"] == p.bank_id and out["retained_at"]
    kw = dict(fake.calls)["retain"]
    assert "retainsecret123" not in kw["content"]  # privacy-screened
    assert "person@example.com" not in kw["content"]  # email never retained
    meta = kw["metadata"]
    assert meta["incident_id"] == meta["memory_id"] == "INC-T1"
    assert meta["environment"] == "simulated"
    assert meta["outcome_state"] == "verified_successful"
    assert meta["source_incident_id"] == "1"
    assert meta["confirmed_by_name"] == "Test Engineer"
    assert meta["verification_evidence"] and meta["simulated"] == "true"
    assert "outcome_state:verified_successful" in kw["tags"]

    hits = p.recall("database pool timeouts", service="Payments")
    assert [h["memory"]["id"] for h in hits] == ["INC-T1"]  # mapped, deduped
    assert hits[0]["rank"] == 1
    assert "no keyword gate" in hits[0]["score_components"]["note"]

    ref = p.reflect("patterns?", hits, mode="patterns")
    assert ref["is_hindsight"] is True
    assert ref["based_on"][0]["incident_id"] == "INC-T1"
    assert ref["based_on"][0]["document_id"] == "recallops-INC-T1"


def test_hindsight_offline_timeout_and_invalid_credentials(monkeypatch):
    p = hindsight(FakeHindsight(ConnectionError("connection refused")),
                  monkeypatch)
    with pytest.raises(MemoryUnavailable) as e:
        p.recall("q")
    assert e.value.retryable is True and e.value.operation == "recall"

    p = hindsight(FakeHindsight(Exception(f"401 Unauthorized {FAKE_KEY}")),
                  monkeypatch)
    with pytest.raises(MemoryUnavailable) as e:
        p.retain(MEMORY)
    assert "invalid credentials" in str(e.value)
    assert e.value.retryable is False and FAKE_KEY not in str(e.value)

    slow = FakeHindsight()
    slow.recall = lambda **kw: time.sleep(0.4)
    p = hindsight(slow, monkeypatch, timeout=0.05)
    with pytest.raises(MemoryUnavailable) as e:
        p.recall("q")
    assert "timed out" in str(e.value) and "no answer was invented" in str(e.value)


def test_mock_retain_is_labelled_not_hindsight_with_reference():
    out = MockMemory([MEMORY]).retain(MEMORY)
    assert out["is_hindsight"] is False and out["document_id"] is None
    assert out["reference"] == "mock:INC-T1" and out["retained_at"]
    assert "NOT Hindsight" in out["note"]
    assert "retainsecret" not in memory_to_text(
        {**MEMORY, "evidence": "api_key=retainsecret123"})
    assert "confirmed_by_email" not in memory_metadata(MEMORY)


def test_observed_patterns_repeated_and_non_repeated_traceable():
    ms = [MEMORY, {**MEMORY, "id": "INC-T2", "source_incident_id": 2,
                   "outcome_state": "failed"},
          {**MEMORY, "id": "INC-T3", "arc": "other", "source_incident_id": 3},
          {**MEMORY, "id": "INC-N", "arc": "noise_1"}]
    p = main._observed_patterns(ms)
    assert p["recurring_arcs"][0]["arc"] == "custom-1"
    assert p["recurring_arcs"][0]["memories"] == 2
    assert p["recurring_arcs"][0]["source_memory_ids"] == ["INC-T1", "INC-T2"]
    assert p["recurring_arcs"][0]["source_incident_ids"] == [1, 2]
    assert [a["arc"] for a in p["non_repeated_arcs"]] == ["other"]


# ---- 6. no hard-coded local account ----

def test_no_hard_coded_local_account_or_banner_credential(tmp_path):
    fresh = SQLiteStore(tmp_path / "fresh.db")
    with pytest.raises(StoreError):  # no built-in account to log in to
        fresh.login("demo@example.com", "password-123")
    for name in ("recallops/stores.py", "recallops/main.py"):
        text = (ROOT / name).read_text()
        assert "demo_token" not in text and "Demo login" not in text
    assert "password" not in client.get("/api/config").json()["banner"].lower()


# ---- 7. verify script refusal guards only (tests never run it live) ----

def test_verify_hindsight_refusal_guards():
    flag = verify_hindsight.FLAG
    with pytest.raises(SystemExit):
        verify_hindsight.main([], environ={})
    with pytest.raises(SystemExit):  # flag but no key
        verify_hindsight.main([flag], environ={})
    with pytest.raises(SystemExit):  # key but no explicit base URL
        verify_hindsight.main([flag], environ={"HINDSIGHT_API_KEY": FAKE_KEY})
    env = {"HINDSIGHT_API_KEY": FAKE_KEY,
           "HINDSIGHT_BASE_URL": "https://api.hindsight.ai"}
    with pytest.raises(SystemExit):  # persistence without a bank
        verify_hindsight.main([flag, "--check-persistence"], environ=env)
    with pytest.raises(SystemExit):  # organisation bank is refused
        verify_hindsight.main([flag, "--check-persistence",
                               "--bank-id", "recallops-7"], environ=env)
    # Live-verified 2026-12-17 on a team laptop; must never again claim
    # the script is untested, and a re-run still writes synthetic data.
    assert "LIVE-VERIFIED 2026-12-17" in verify_hindsight.__doc__
    assert "UNTESTED" not in verify_hindsight.__doc__
    assert "still WRITES synthetic data" in verify_hindsight.__doc__


# ---- Section 5: intake ----

def test_intake_incomplete_malformed_json_and_oversized():
    token, _ = signup()
    assert client.post("/api/incidents", headers=hdr(token),
                       json={"service": "P"}).status_code == 422
    r = client.post("/api/incidents", content=b"{not json",
                    headers={**hdr(token), "Content-Type": "application/json"})
    assert r.status_code == 422 and r.json()["request_id"]
    for over in ({"description": "x" * 5001}, {"log_excerpt": "x" * 20001},
                 {"logs": ["line"] * 201}, {"title": "x" * 201}):
        body = {"service": "P", "title": "T", "description": "D", **over}
        assert client.post("/api/incidents", headers=hdr(token),
                           json=body).status_code == 422, over.keys()
    boot = client.get("/api/bootstrap", headers=hdr(token)).json()
    assert boot["incidents"] == []  # nothing corrupt was created


# ---- Section 5: recall wording (mock TF-IDF, labelled; not Hindsight) ----

@pytest.mark.parametrize("args,relevant", [
    (("Payments", FIXTURE["first_incident"]["description"],
      "No deploy today", ["ERROR connection pool exhausted 200/200"]), True),
    (("Payments", FIXTURE["second_incident"]["description"], "No deploy",
      ["ERROR timeout waiting for connection pool"]), True),   # paraphrase
    (("Payments", "Database migration is blocked by a long-running schema "
      "lock and DDL statements queue behind an open transaction.",
      "Schema migration started",
      ["ERROR lock wait timeout on ALTER TABLE"]), False),     # related, distinct
    (("Office", "The office printer jams on A3 paper and the toner light "
      "stays on.", "None", ["WARN paper jam tray 2"]), False),  # irrelevant
])
def test_recall_exact_paraphrase_related_distinct_irrelevant_mock(args, relevant):
    d = diagnose_with_memory(*args, provider=MockMemory([MEMORY]))
    assert d["has_relevant_history"] is relevant, d["retrieval"]
    assert d["retrieval"]["provider"] == "mock"
    assert [e["incident"] for e in d["evidence"]] == (
        ["INC-T1"] if relevant else [])


# ---- E2E lifecycle (priority 4) + retain states + duplicate + leads ----

def test_e2e_lifecycle_create_retrieve_update_outcomes_recall_reflect():
    token, email = signup()
    r = create(token, FIXTURE["first_incident"])
    iid = r["incident"]["id"]
    assert r["analysis"]["has_relevant_history"] is False
    lead = r["analysis"]["suggestions"][0]
    assert lead["kind"] == "investigation_lead" and lead["auto_execute"] is False
    assert lead["why_relevant"].startswith("no relevant history")
    assert lead["missing_evidence"]
    assert r["analysis"]["llm"]["status"] == "disabled"

    detail = client.get(f"/api/incidents/{iid}", headers=hdr(token)).json()
    assert detail["incident"]["id"] == iid and detail["notes"] == []
    note = client.post(f"/api/incidents/{iid}/notes", headers=hdr(token),
                       json={"note": "Pool at limit; checking idle sessions"})
    assert note.status_code == 200
    assert note.json()["note"]["created_by_email"] == email
    assert note.json()["timeline_event"]["actor_name"] == "Test Engineer"
    assert note.json()["timeline_event"]["actor_email"] == email
    assert note.json()["timeline_event"]["event_at"]

    def attempt(text):
        a = client.post(f"/api/incidents/{iid}/actions", headers=hdr(token),
                        json={"action_text": text, "state": "suggested"}).json()
        aid = a["action"]["id"]
        assert a["retained"] is False
        # Suggested can never jump to a confirmed outcome.
        assert client.post(f"/api/incidents/{iid}/outcome", headers=hdr(token),
                           json={**FIXTURE["failed_outcome"],
                                 "action_id": aid}).status_code == 409
        ok = client.post(f"/api/incidents/{iid}/actions/{aid}/attempted",
                         headers=hdr(token), json={})
        assert ok.status_code == 200
        assert ok.json()["action"]["attempted_by_email"] == email
        return aid

    # Failed, then a duplicate retry of the same outcome request.
    crid = uuid.uuid4().hex
    body = {**FIXTURE["failed_outcome"], "client_request_id": crid,
            "action_id": attempt("Restart the database service")}
    failed = client.post(f"/api/incidents/{iid}/outcome",
                         headers=hdr(token), json=body)
    assert failed.status_code == 200, failed.text
    failed = failed.json()
    assert failed["duplicate"] is False
    assert failed["memory"]["outcome_state"] == "failed"
    assert failed["incident"]["status"] == "open"
    assert failed["retain"]["reference"] and failed["retain"]["retained_at"]
    assert failed["retain"]["is_hindsight"] is False  # mock, said plainly
    again = client.post(f"/api/incidents/{iid}/outcome",
                        headers=hdr(token), json=body).json()
    assert again["duplicate"] is True
    assert again["memory"]["id"] == failed["memory"]["id"]  # same memory

    # Inconclusive stays distinct and open; verified resolves.
    inc = client.post(f"/api/incidents/{iid}/outcome", headers=hdr(token),
                      json={**FIXTURE["inconclusive_outcome"],
                            "action_id": attempt("Raise the pool limit briefly")})
    assert inc.json()["memory"]["outcome_state"] == "inconclusive"
    assert inc.json()["incident"]["status"] == "open"
    ok = client.post(f"/api/incidents/{iid}/outcome", headers=hdr(token),
                     json={**FIXTURE["verified_outcome"],
                           "action_id": attempt("Close leaked connections")})
    assert ok.status_code == 200, ok.text
    ok = ok.json()
    assert ok["incident"]["status"] == "resolved"
    assert ok["memory"]["confirmed_by_name"] == "Test Engineer"
    assert ok["memory"]["confirmed_by_email"] == email
    assert ok["memory"]["confirmed_at"] and ok["memory"]["evidence"]
    boot = client.get("/api/bootstrap", headers=hdr(token)).json()
    assert len(boot["memories"]) == 3  # duplicate added nothing
    assert {m["outcome_state"] for m in boot["memories"]} == {
        "failed", "inconclusive", "verified_successful"}
    assert all(t.get("actor_name") and t.get("event_at")
               for t in boot["timeline"])

    # Differently worded second incident recalls the first experience.
    r2 = create(token, FIXTURE["second_incident"])
    assert r2["analysis"]["has_relevant_history"] is True, r2["analysis"]["retrieval"]
    ids = [m["incident"] for m in r2["analysis"]["recalled_memories"]]
    assert ok["memory"]["id"] in ids
    lead = r2["analysis"]["suggestions"][0]
    assert ok["memory"]["id"] in lead["why_relevant"]
    assert "not proof" in lead["why_relevant"] and lead["missing_evidence"]
    hyp = r2["analysis"]["hypotheses"][0]
    assert hyp["why_relevant"] and hyp["missing_evidence"]

    ref = client.post("/api/memory/reflect", headers=hdr(token),
                      json={}).json()
    assert ref["is_hindsight"] is False
    recurring = ref["observed_patterns"]["recurring_arcs"]
    assert recurring and recurring[0]["memories"] == 3
    assert set(recurring[0]["source_memory_ids"]) == {
        m["id"] for m in boot["memories"]}
    assert recurring[0]["source_incident_ids"] == [iid] * 3
    assert "non_repeated_arcs" in ref["observed_patterns"]
    assert ref["interpretation"]["based_on"] is not None


def test_failure_paths_unauthorised_and_unknown_incident():
    client.cookies.clear()  # shared client may hold a session cookie
    assert client.post("/api/memory/recall",
                       json={"query": "x"}).status_code == 401
    token, _ = signup()
    r = client.post("/api/incidents/999999/outcome", headers=hdr(token),
                    json=FIXTURE["failed_outcome"])
    assert r.status_code == 404 and r.json()["request_id"]


def test_secrets_in_input_redacted_in_retained_text():
    token, _ = signup()
    r = create(token, {**FIXTURE["first_incident"],
                       "description": FIXTURE["first_incident"]["description"]
                       + " token=storedsecret123"})
    out = client.post(f"/api/incidents/{r['incident']['id']}/outcome",
                      headers=hdr(token),
                      json={**FIXTURE["verified_outcome"],
                            "evidence": "flat api_key=evidencesecret123"})
    assert out.status_code == 200
    rec = client.post("/api/memory/recall", headers=hdr(token),
                      json={"query": "database connection pool exhausted"})
    assert "storedsecret123" not in rec.text
    assert "evidencesecret123" not in rec.text
    assert rec.json()["results"]  # the redacted memory is still retrievable


# ---- Section 5: persistence, honestly ----

def test_fresh_session_recalls_and_sqlite_survives_new_store_instance():
    token, email = signup()
    r = create(token, FIXTURE["first_incident"])
    client.post(f"/api/incidents/{r['incident']['id']}/outcome",
                headers=hdr(token), json=FIXTURE["verified_outcome"])
    fresh = client.post("/api/auth/login", json={
        "email": email, "password": "password-123"}).json()["token"]
    assert fresh != token
    rec = client.post("/api/memory/recall", headers=hdr(fresh), json={
        "query": FIXTURE["second_incident"]["description"]}).json()
    assert rec["results"] and rec["is_hindsight"] is False
    # A new store instance on the same file (= restart) still has the
    # structured records, and the pre-restart session still works. Mock
    # TF-IDF would only recompute from them; it is not Hindsight.
    restarted = SQLiteStore(main.store.path)
    boot = restarted.bootstrap(token)
    assert boot["user"]["email"] == email and len(boot["memories"]) == 1
    assert restarted.login(email, "password-123")["user"]["email"] == email


