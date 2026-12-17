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
    assert len(train) == 1200
    assert Counter(ex["label"] for ex in train) == {
        slug: 120 for slug in pattern_ml.CATEGORIES}
    assert len(held_out["examples"]) == 400
    assert Counter(ex["label"] for ex in held_out["examples"]) == {
        slug: 40 for slug in pattern_ml.CATEGORIES}
    assert len(held_out["ood_texts"]) == 60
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
    assert meta["train_size"] == 1200
    assert meta["vocab_size"] > 500
    assert sorted(meta["categories"]) == sorted(pattern_ml.CATEGORIES)
    assert meta["metrics"]["total"] == 400


def test_held_out_metrics_thresholds(model):
    metrics = model.metadata["metrics"]
    # Synthetic held-out set: threshold is a sanity floor, not a claim
    # about real incidents (actual value is reported by the CLI).
    assert metrics["accuracy"] > 0.7
    assert metrics["top3_accuracy"] >= metrics["accuracy"]
    assert metrics["top3_accuracy"] > 0.85
    assert metrics["ood"]["rejection_rate"] >= 0.8
    assert metrics["temporary_fix_risk"]["accuracy"] > 0.6
    assert set(metrics["per_category"]) == set(pattern_ml.CATEGORIES)
    for stats in metrics["per_category"].values():
        assert stats["support"] == 40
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
    assert payload["evaluation"]["accuracy"] > 0.7
    assert payload["evaluation"]["leakage"]["passed"] is True
