"""Tests for recallops.pattern_ml.

All corpora here are synthetic and template-generated (see the module
docstring); these tests check mechanics, separation, and sanity thresholds,
not real-world accuracy.
"""
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from recallops import pattern_ml
from recallops.seed_data import BENCHMARK_CASES, SCENARIOS, SEED_MEMORIES

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def model():
    return pattern_ml.train_model()


@pytest.fixture(scope="module")
def corpora():
    train = pattern_ml.generate_training_corpus()
    held_out = pattern_ml.generate_evaluation_corpus()
    return train, held_out


def _external_texts():
    texts = []
    for memory in SEED_MEMORIES:
        texts.append(memory["title"] + " " + memory["symptoms"])
        texts.append(memory["symptoms"])
    texts.extend(case["symptoms"] for case in BENCHMARK_CASES)
    texts.extend(s["title"] + " " + s["symptoms"] for s in SCENARIOS)
    return texts


def test_corpus_sizes_and_balance(corpora):
    train, held_out = corpora
    assert len(train) == 6400
    assert Counter(ex["label"] for ex in train) == {
        slug: 200 for slug in pattern_ml.CATEGORIES}
    assert len(held_out["examples"]) == 1600
    assert Counter(ex["label"] for ex in held_out["examples"]) == {
        slug: 50 for slug in pattern_ml.CATEGORIES}
    assert len(held_out["ood_texts"]) == 240
    assert len({ex["text"] for ex in train}) == len(train)
    assert not ({ex["text"] for ex in train}
                & {ex["text"] for ex in held_out["examples"]})


def test_training_is_deterministic(model):
    again = pattern_ml.train_model()
    assert again.metadata == model.metadata
    assert again.to_dict() == model.to_dict()
    text = "cache hot key expired and crowds rebuild it from the origin"
    assert again.predict(text) == model.predict(text)


def test_metadata_shape(model):
    meta = model.metadata
    assert meta["version"] == pattern_ml.MODEL_VERSION
    assert meta["trained_at"] is None  # deterministic; no wall clock
    assert meta["train_size"] == 6400
    assert meta["category_count"] == 32
    assert meta["advisory_only"] is True and meta["auto_execute"] is False
    assert meta["vocab_size"] > 5000
    assert sorted(meta["categories"]) == sorted(pattern_ml.CATEGORIES)
    assert meta["metrics"]["total"] == 1600


def test_held_out_metrics_thresholds(model):
    metrics = model.metadata["metrics"]
    # Synthetic held-out set: threshold is a sanity floor, not a claim
    # about real incidents (actual value is reported by the CLI).
    assert metrics["accuracy"] > 0.90
    assert metrics["top3_accuracy"] >= metrics["accuracy"]
    assert metrics["top3_accuracy"] > 0.95
    assert metrics["ood"]["rejection_rate"] >= 0.95
    assert metrics["ood"]["total"] == 240
    assert metrics["temporary_fix_risk"]["accuracy"] > 0.8
    assert set(metrics["per_category"]) == set(pattern_ml.CATEGORIES)
    for stats in metrics["per_category"].values():
        assert stats["support"] == 50
        assert 0.0 <= stats["f1"] <= 1.0
        assert 0.0 <= stats["precision"] <= 1.0
        assert 0.0 <= stats["recall"] <= 1.0
    for pair in metrics["confusion_pairs"]:
        assert pair["expected"] in pattern_ml.CATEGORIES
        assert pair["count"] >= 1


def test_no_leakage_against_seed_or_benchmark(corpora):
    train, held_out = corpora
    report = pattern_ml.leakage_report(
        [ex["text"] for ex in train],
        [ex["text"] for ex in held_out["examples"]],
        external_texts=_external_texts(),
    )
    assert report["passed"]
    for key in ("train_eval", "train_external", "eval_external"):
        assert report[key]["max_jaccard"] <= pattern_ml.LEAKAGE_THRESHOLD
        assert report[key]["exact_token_set_matches"] == 0
        assert report[key]["pairs_above_threshold"] == 0


def test_predict_shape_and_top3(model):
    result = model.predict(
        "Workers cannot obtain a database handle; the connection pool "
        "reports no available slots and session checkout waits balloon.")
    assert result["ood"] is False
    assert result["pattern"] == "database_connection_exhaustion"
    assert result["label"] == "Database connection exhaustion"
    assert 0.0 < result["confidence"] <= 1.0
    assert len(result["top3"]) == 3
    confidences = [c["confidence"] for c in result["top3"]]
    assert confidences == sorted(confidences, reverse=True)
    assert result["top3"][0]["pattern"] == result["pattern"]
    assert result["supporting_signals"]
    assert result["advisory"]
    assert result["advisory_only"] is True
    assert result["auto_execute"] is False
    risk = result["temporary_fix_risk"]
    assert risk["level"] in pattern_ml.RISK_LEVELS
    assert risk["basis"] == "category_prior"
    assert sum(risk["distribution"].values()) == pytest.approx(1.0, abs=0.01)


@pytest.mark.parametrize("text,expected", [
    ("HTTP 429 from the partner, Retry-After header set, quota exhausted "
     "during peak calling", "rate_limit_throttling"),
    ("TLS handshake failures after the certificate expired; DNS lookups "
     "return NXDOMAIN for internal hosts", "network_dns_tls"),
    ("Volume full, ENOSPC on write, log archives consumed all disk "
     "headroom", "disk_resource_exhaustion"),
    ("Heap baseline rises daily and workers are OOM-killed, exit code 137",
     "memory_leak_oom"),
    ("Valid users rejected, bearer tokens fail signature verification, "
     "401 invalid_token", "auth_token_failure"),
    ("Queue depth climbing, consumer lag in the thousands, dead letter "
     "pile growing", "queue_backlog"),
    # Phase-2 categories, fresh wording (not corpus templates).
    ("Customers charged twice for one order and refunds are stuck",
     "payment_processing_failure"),
    ("Pods in CrashLoopBackOff, ImagePullBackOff in the cluster",
     "container_orchestration_failure"),
    ("CPU saturation, load average huge, run queue lengthening",
     "cpu_saturation"),
    ("Deadlock detected, lock wait timeout, blocking session",
     "database_locking_deadlock"),
    ("Webhook signature verification failing and events dropped",
     "webhook_delivery_failure"),
    ("Search index lag, new items not appearing in results",
     "search_index_failure"),
    ("Admins get 403 forbidden, role permission denied",
     "permission_authorization"),
    ("Secret rotated, vault token expired, api key revoked",
     "config_secrets_failure"),
    ("The nightly cron job did not run, scheduler missed it",
     "background_job_scheduler_failure"),
    ("Stale cache, old prices still showing after the update",
     "cache_stale_invalidation"),
    ("Websocket disconnects, live chat freezing for users",
     "websocket_realtime_failure"),
    ("Replication lag, replica behind primary, stale reads",
     "database_replication_lag"),
    ("db conn pool exausted, app waiting for a connection",
     "database_connection_exhaustion"),
])
def test_predict_known_patterns(model, text, expected):
    result = model.predict(text)
    assert result["ood"] is False
    assert result["pattern"] == expected


def test_predict_accepts_signals(model):
    result = model.predict(
        "Requests are being shed at peak and callers must slow down",
        signals={"http_status": 429, "service_type": "api"})
    assert result["pattern"] == "rate_limit_throttling"
    listed = model.predict(
        "Requests are being shed at peak and callers must slow down",
        signals=["http 429", "retry-after"])
    assert listed["pattern"] == "rate_limit_throttling"


@pytest.mark.parametrize("text", [
    "The book club discussed a novel about sailing and shared lemon cake.",
    "Visitors queued at the bakery counter for sourdough loaves.",
    "She kept a cache of sunflower seeds in the garden shed.",
    "Gardeners pruned the roses before the spring flower show.",
    "The office printer keeps jamming on thick paper.",
    "The quarterly board meeting moved to Tuesday afternoon.",
    "",
    "   ",
])
def test_ood_rejection(model, text):
    result = model.predict(text)
    assert result["ood"] is True
    assert result["pattern"] is None
    assert "out of distribution" in result["label"].lower()
    assert len(result["top3"]) == 3  # candidates still shown, not acted on


def test_temporary_fix_risk_from_proposed_fix(model):
    text = ("Popular cached entry expired and crowds of requests rebuild "
            "it together, flooding the origin.")
    band_aid = model.predict(text, proposed_fix="restart the cache and monitor")
    durable = model.predict(
        text,
        proposed_fix="add request coalescing plus jitter, bound the "
                     "resource, and regression test the expiry path")
    assert band_aid["temporary_fix_risk"]["level"] == "high"
    assert band_aid["temporary_fix_risk"]["basis"] == "proposed_fix_model"
    assert durable["temporary_fix_risk"]["level"] == "low"


def test_serialization_roundtrip(model):
    payload = json.dumps(model.to_dict())  # must be JSON-serialisable
    restored = pattern_ml.PatternModel.from_dict(json.loads(payload))
    assert restored.metadata == model.metadata
    for text in (
        "connection pool exhausted, idle sessions never returned",
        "the choir rehearsed harmonies for the winter concert",
        "upstream vendor returning 502 bad gateway on every request",
    ):
        assert restored.predict(text) == model.predict(text)
    with pytest.raises(ValueError):
        pattern_ml.PatternModel.from_dict({"version": "pattern-ml-0.0.0"})


def test_module_level_predict(model):
    result = pattern_ml.predict(
        "consumer lag climbing, oldest queued job aged hours", model=model)
    assert result["pattern"] == "queue_backlog"


def test_evaluate_standalone(model):
    metrics = pattern_ml.evaluate(model)
    assert metrics == model.metadata["metrics"]


def test_cli_prints_metrics_json():
    proc = subprocess.run(
        [sys.executable, "-m", "recallops.pattern_ml"],
        cwd=REPO_ROOT, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["metadata"]["version"] == pattern_ml.MODEL_VERSION
    assert payload["evaluation"]["accuracy"] > 0.90
    assert payload["evaluation"]["leakage"]["passed"] is True


def test_taxonomy_phase2_breadth():
    # 32 categories; original ten slugs unchanged for stored predictions.
    assert len(pattern_ml.CATEGORIES) == 32
    original = {
        "database_connection_exhaustion", "dependency_outage",
        "bad_deploy_config", "cache_stampede", "queue_backlog",
        "auth_token_failure", "disk_resource_exhaustion",
        "network_dns_tls", "memory_leak_oom", "rate_limit_throttling",
    }
    assert original <= set(pattern_ml.CATEGORIES)
    for slug in ("cpu_saturation", "database_locking_deadlock",
                 "database_migration_failure", "feature_flag_rollout",
                 "payment_processing_failure",
                 "email_notification_delivery", "search_index_failure",
                 "file_upload_storage", "concurrency_race_condition",
                 "timezone_clock_skew", "data_corruption_integrity",
                 "permission_authorization", "scaling_autoscaling_failure",
                 "container_orchestration_failure", "cdn_edge_failure",
                 "websocket_realtime_failure",
                 "background_job_scheduler_failure",
                 "config_secrets_failure", "cache_stale_invalidation",
                 "webhook_delivery_failure"):
        assert slug in pattern_ml.CATEGORIES


def test_tokenize_abbreviations_and_stemming():
    assert pattern_ml.tokenize("db connection") == \
        pattern_ml.tokenize("database connection")
    assert pattern_ml.tokenize("k8s") == pattern_ml.tokenize("kubernetes")
    assert pattern_ml.tokenize("queue queued cache cached time timed") == \
        ["queu", "queu", "cach", "cach", "tim", "tim"]
    assert pattern_ml.tokenize("msgs") == pattern_ml.tokenize("messages")


def test_signal_trigger_prefilter_matches_direct_scan(corpora):
    # The necessary-substring prefilter must not change signal features.
    import re as _re
    train, held_out = corpora
    texts = [ex["text"] for ex in train[::37]]
    texts += [ex["text"] for ex in held_out["examples"][::13]]
    texts += held_out["ood_texts"][::7]
    texts += ["HTTP 429 quota, webhook signature, CrashLoopBackOff, "
              "deadlock, stale cache purge, cpu throttling"]
    for text in texts:
        lowered = text.lower()
        direct = {f"sig:{name}" for pattern, name
                  in pattern_ml._ERROR_PATTERNS
                  if _re.search(pattern, lowered)}
        got = {k for k in pattern_ml._signal_features(text)
               if not k.startswith("sig:svc_")}
        assert got == direct, text


def test_max_jaccard_bitset_matches_brute_force():
    import random
    rng = random.Random(20261217)
    words = ("alpha beta gamma delta epsilon zeta eta theta iota kappa "
             "lambda mu nu xi omicron pi rho sigma tau").split()
    for _ in range(25):
        texts_a = [" ".join(rng.choices(words, k=rng.randint(0, 14)))
                   for _ in range(30)]
        texts_b = [" ".join(rng.choices(words, k=rng.randint(0, 14)))
                   for _ in range(25)]
        report = pattern_ml._max_jaccard(texts_a, texts_b)
        best, above = 0.0, 0
        for a in texts_a:
            set_a = pattern_ml.normalized_token_set(a)
            for b in texts_b:
                set_b = pattern_ml.normalized_token_set(b)
                sim = pattern_ml.jaccard(set_a, set_b) if set_a and set_b \
                    else 0.0
                best = max(best, sim)
                above += sim > pattern_ml.LEAKAGE_THRESHOLD
        assert report["max_jaccard"] == round(best, 4)
        assert report["pairs_above_threshold"] == above


def test_calibration_and_weakest_reporting(model):
    metrics = model.metadata["metrics"]
    calibration = metrics["calibration"]
    assert sum(b["count"] for b in calibration["bins"]) == metrics["total"]
    assert 0.0 <= calibration["expected_calibration_error"] <= 1.0
    for bucket in calibration["bins"]:
        assert 0.0 <= bucket["mean_confidence"] <= 1.0
        assert 0.0 <= bucket["accuracy"] <= 1.0
    weakest = metrics["weakest_categories"]
    assert len(weakest) == 5
    recalls = [w["recall"] for w in weakest]
    assert recalls == sorted(recalls)
    assert 0.0 <= metrics["macro_f1"] <= 1.0
