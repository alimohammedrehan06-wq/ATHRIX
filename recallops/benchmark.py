"""Memory on/off benchmark on held-out SIMULATED incidents .

26 reworded cases (2 per arc x 11 arcs + 4 novel). Reports only what this
code measures on these simulated cases. Caveats that must travel with any
quoted number:
- Mock-mode retrieval is local TF-IDF, NOT Hindsight.
- The memory-off side is a generic runbook, NOT a same-LLM ablation (M6
  needs a real LLM key; see README for the exact next step).
- Cases were written around the seed arcs, so scores flatter the system.
- "steps" is the length of each side's defined step list, not real MTTR.
"""
from .agent import diagnose_with_memory, diagnose_without_memory
from .seed_data import BENCHMARK_CASES


def _repeats_failed_fix(recommended, diagnosis):
    """True if the recommendation matches a known failed/temporary fix."""
    rec = (recommended or "").strip().lower()
    known_bad = {d["fix"].strip().lower() for d in diagnosis.get("do_not_do", [])}
    # The runbook's classic mistakes, checked even when memory is off.
    known_bad |= {"restart the database service",
                  "increase upstream timeout settings",
                  "flush the entire cache to clear bad entries",
                  "restart the queue consumer"}
    return rec in known_bad


def run_benchmark(provider, memories):
    # memories read ONCE by caller (one bootstrap for all 26 cases)
    rows = []
    for case in BENCHMARK_CASES:
        on = diagnose_with_memory(case["service"], case["symptoms"],
                                  provider=provider)
        off = diagnose_without_memory(case["service"], case["symptoms"])
        expected = case["expected_arc"]
        on_correct = (on["arc"] == expected) if expected else (
            not on["has_relevant_history"])
        # The runbook never identifies a root cause; it is only 'correct'
        # when the right answer is that the cause is unknown.
        off_correct = expected is None
        rows.append({
            "id": case["id"], "service": case["service"],
            "expected_arc": expected, "symptoms": case["symptoms"],
            "memory_on": {
                "arc": on["arc"], "correct": on_correct,
                "has_relevant_history": on["has_relevant_history"],
                "confidence": on["confidence"],
                "recommended_fix": on["recommended_fix"],
                "repeats_failed_fix": bool(expected) and
                _repeats_failed_fix(on["recommended_fix"], on),
                "evidence_incidents": [e["incident"] for e in on["evidence"]],
                "arc_evidence": on["retrieval"]["best_arc_evidence"],
                "steps": len(on["diagnostic_steps"]),
            },
            "memory_off": {
                "arc": None, "correct": off_correct,
                "recommended_fix": off["recommended_fix"],
                "repeats_failed_fix": bool(expected) and
                _repeats_failed_fix(off["recommended_fix"], on),
                "steps": len(off["diagnostic_steps"]),
            },
        })

    def summary(side):
        return {
            "correct": sum(r[side]["correct"] for r in rows),
            "total": len(rows),
            "accuracy": round(sum(r[side]["correct"] for r in rows) / len(rows), 3),
            "repeated_failed_fixes": sum(r[side]["repeats_failed_fix"] for r in rows),
            "avg_defined_steps": round(
                sum(r[side]["steps"] for r in rows) / len(rows), 2),
        }

    novel = [r for r in rows if r["expected_arc"] is None]
    bank_size = len(memories)
    seed_count = sum(1 for m in memories
                     if str(m.get("source") or "").startswith("seed"))
    extra = bank_size - seed_count
    bank_note = (f" Bank currently holds {extra} non-seed memor"
                 f"{'y' if extra == 1 else 'ies'} (e.g. outcomes recorded "
                 "live), which can change novel-case results; use a fresh "
                 "organisation for a seed-only benchmark." if extra > 0 else "")
    return {
        "note": "Simulated held-out cases with reworded symptoms; memory-off is "
                "a generic runbook baseline, not a same-LLM ablation. "
                f"Memory provider used: {provider.name}"
                + (" (mock TF-IDF, NOT Hindsight)." if provider.name == "mock"
                   else " (real Hindsight).")
                + " Cases were designed around the seed arcs, so treat this "
                  "as a sanity check, not production proof." + bank_note,
        "provider": provider.name, "is_hindsight": provider.is_hindsight,
        "memories_in_bank": bank_size, "seed_memories": seed_count,
        "simulated": True,
        "memory_on": summary("memory_on"),
        "memory_off": summary("memory_off"),
        "novel_cases": {
            "total": len(novel),
            "correct_no_history": sum(r["memory_on"]["correct"] for r in novel),
        },
        "cases": rows,
    }
