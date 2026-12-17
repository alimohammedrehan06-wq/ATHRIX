"""Retrain the pattern ML model and persist it + evaluation in SQLite.

Usage:  python scripts/retrain_pattern_model.py
Training data is synthetic, generated from pattern templates distinct
from the 78 seed stories and 26 benchmark cases. Leakage against both
is measured and stored with the evaluation record.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from recallops.pattern_ml import (MODEL_VERSION,  # noqa: E402
                                  generate_evaluation_corpus,
                                  generate_training_corpus, leakage_report,
                                  train_model)
from recallops.seed_data import BENCHMARK_CASES, SCENARIOS, SEED_MEMORIES  # noqa: E402
from recallops.stores import SQLiteStore  # noqa: E402


def main():
    store = SQLiteStore()
    model = train_model()
    metrics = dict(model.metadata.get("metrics") or {})
    train_texts = [e["text"] for e in generate_training_corpus()]
    external = [f"{m.get('title', '')} {m.get('symptoms', '')} "
                f"{m.get('root_cause', '')} {m.get('fix_attempted', '')}"
                for m in SEED_MEMORIES]
    external += [f"{c.get('service', '')} {c.get('symptoms', '')}"
                 for c in BENCHMARK_CASES]
    external += [f"{x.get('service', '')} {x.get('title', '')} "
                 f"{x.get('symptoms', '')}" for x in SCENARIOS]
    eval_texts = [e["text"] for e in generate_evaluation_corpus()["examples"]]
    metrics["external_leakage"] = leakage_report(
        train_texts, eval_texts, external_texts=external)
    if not metrics["external_leakage"].get("passed"):
        raise SystemExit("Leakage check failed; model not persisted.")
    metrics["ood_rejection_rate"] = (metrics.get("ood") or {}).get(
        "rejection_rate")
    metrics["evaluation_examples"] = (metrics.get("leakage") or {}).get("eval_size")
    metrics["max_train_eval_similarity"] = (
        ((metrics.get("leakage") or {}).get("train_eval") or {})
        .get("max_jaccard"))
    metrics["max_train_seed_similarity"] = (
        (metrics["external_leakage"].get("train_external") or {})
        .get("max_jaccard"))
    record = store.save_ml_model(
        model_key="pattern-ml", version=MODEL_VERSION,
        algorithm=model.metadata.get("algorithm", ""),
        artifact=model.to_dict(), metrics=metrics,
        training_examples=model.metadata.get("train_size", 0),
        vocabulary_size=model.metadata.get("vocab_size", 0),
        categories=model.metadata.get("categories", []),
        data_note="Synthetic pattern-template corpus, distinct from seed "
                  "stories and benchmark cases; advisory only.")
    store.record_ml_evaluation(record["id"], metrics)
    print(json.dumps({"model": record["version"],
                      "training_examples": record["training_examples"],
                      "accuracy": metrics.get("accuracy"),
                      "top3_accuracy": metrics.get("top3_accuracy"),
                      "ood_rejection_rate":
                          (metrics.get("ood") or {}).get("rejection_rate"),
                      "max_train_eval_similarity":
                          metrics["max_train_eval_similarity"],
                      "max_train_seed_similarity":
                          metrics["max_train_seed_similarity"]}, indent=2))


if __name__ == "__main__":
    main()
