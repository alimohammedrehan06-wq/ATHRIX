"""Live Hindsight verification for the team — LIVE-VERIFIED 2026-12-17.

This script WAS run successfully against real Hindsight on 2026-12-17
on a team laptop (throwaway bank recallops-verify-test-edc006b7):
retain, paraphrase recall, reflect, and fresh-process persistence all
passed. That verifies the integration path on that date with that SDK;
it is not a standing guarantee. Re-run it after SDK/server changes —
but understand a re-run still WRITES synthetic data to a new throwaway
bank (the --check-persistence mode is the read-only one), so run it
from a laptop, never on stage, and only with the app's own key:

  HINDSIGHT_BASE_URL=https://api.hindsight.ai HINDSIGHT_API_KEY=... \\
      python -m scripts.verify_hindsight --i-understand-this-writes-to-hindsight

What it does, in a fresh ``{prefix}-verify-test-{run}`` bank (never an
organisation bank): creates the test bank, retains one synthetic
verified-successful and one synthetic failed experience, recalls with a
differently worded query, reflects, and prints the references and
timestamps to screenshot as evidence (secrets redacted). It then prints
the exact fresh-process persistence command:

  HINDSIGHT_BASE_URL=... HINDSIGHT_API_KEY=... \\
      python -m scripts.verify_hindsight --i-understand-this-writes-to-hindsight \\
      --check-persistence --bank-id <printed bank id>

That second, separate process is strictly read-only: it recalls and
reflects only — no retain, no bank creation (first-use bank creation is
disabled for it, so it cannot write even by accident). If the verified
memory comes back, persistence across processes is proven. Delete the
throwaway bank in the Hindsight dashboard afterwards if you wish.
Exit code is non-zero if any step fails or the verified memory is not
recalled; nothing is faked or retried into a pass.
"""
import argparse
import os
import sys
import uuid

from recallops.memory import HindsightMemory, MemoryUnavailable

FLAG = "--i-understand-this-writes-to-hindsight"
PARAPHRASE = ("Payments requests are timing out while waiting for database "
              "connections and idle sessions keep rising until no "
              "connections are left")

# Synthetic only, labelled simulated, no real incident, person or secret.
SYNTHETIC = [
    {"id": "VERIFY-VERIFIED-1", "arc": "verify_pool", "service": "Payments",
     "title": "Checkout database connection pool exhausted (synthetic)",
     "symptoms": "Checkout requests time out waiting for a database "
                 "connection. Idle database sessions keep climbing after "
                 "failed payments, and the connection pool reaches its limit.",
     "recent_change": "No deploy today",
     "fix_attempted": "Fixed failed checkout paths so database connections "
                      "are always closed, then drained leaked idle sessions",
     "outcome": "worked", "outcome_state": "verified_successful",
     "root_cause": "Connection leak in Payments on failed checkout paths",
     "recommended_fix": "Close connections on failed checkout paths",
     "evidence": "Idle sessions flat and checkout timeouts gone for one "
                 "hour in synthetic test",
     "environment": "simulated", "severity": "critical",
     "simulated": True, "source": "verify-script"},
    {"id": "VERIFY-FAILED-1", "arc": "verify_pool", "service": "Payments",
     "title": "Checkout pool exhausted again (synthetic)",
     "symptoms": "Checkout timed out waiting for database connections; "
                 "idle sessions climbing.",
     "recent_change": "No deploy today",
     "fix_attempted": "Restarted the database service",
     "outcome": "failed", "outcome_state": "failed",
     "root_cause": "Connection leak in Payments on failed checkout paths",
     "recommended_fix": "",
     "evidence": "Pool exhausted again within two hours in synthetic test",
     "recurrence": "Recurred within two hours",
     "environment": "simulated", "severity": "high",
     "simulated": True, "source": "verify-script"},
]


def _provider(bank_id, env, read_only=False):
    # read_only (persistence check): auto_create_bank=False, so the
    # provider's first-use bank creation cannot turn a recall/reflect
    # into a write. The writing run keeps first-use creation on, and
    # also calls ensure_bank() explicitly before retaining.
    provider = HindsightMemory(SYNTHETIC, bank_id=bank_id,
                               auto_create_bank=not read_only)
    provider.base_url = env["HINDSIGHT_BASE_URL"].strip()
    provider.api_key = env["HINDSIGHT_API_KEY"].strip()
    return provider


def _recall_and_reflect(provider):
    hits = provider.recall(PARAPHRASE, service="Payments", limit=8)
    print(f"RECALL (paraphrase) -> {len(hits)} mapped hit(s):")
    for h in hits:
        print(f"  rank {h['rank']}  {h['memory']['id']}  "
              f"outcome_state={h['memory'].get('outcome_state')}  "
              f"score={h['score']}")
    reflection = provider.reflect(
        "What recurring incident patterns should an on-call engineer know?",
        hits, mode="patterns")
    print("REFLECT based_on:", [b.get("incident_id")
                                for b in reflection.get("based_on", [])])
    print("REFLECT text (interpretation, not verified fact):")
    print(" ", (reflection.get("text") or "")[:1000])
    return hits


def main(argv=None, environ=None):
    env = os.environ if environ is None else environ
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(FLAG, action="store_true",
                    help="required: this writes synthetic data to a "
                         "throwaway Hindsight test bank")
    ap.add_argument("--check-persistence", action="store_true",
                    help="fresh-process recall/reflect only, no writes")
    ap.add_argument("--bank-id", default=None,
                    help="bank printed by the first run (persistence check)")
    args = ap.parse_args(argv)
    if not getattr(args, "i_understand_this_writes_to_hindsight"):
        ap.error(f"refusing to run without {FLAG}. This script talks to a "
                 "real Hindsight service; read its docstring first.")
    if not (env.get("HINDSIGHT_API_KEY") or "").strip():
        sys.exit("Refusing: HINDSIGHT_API_KEY is not set. Use the app's own "
                 "key, server-side only; never paste it into chat or git.")
    if not (env.get("HINDSIGHT_BASE_URL") or "").strip():
        sys.exit("Refusing: set HINDSIGHT_BASE_URL explicitly (Cloud: "
                 "https://api.hindsight.ai) so the target is never a guess.")
    if args.check_persistence and not args.bank_id:
        sys.exit("Refusing: --check-persistence needs --bank-id from the "
                 "first run.")
    if args.bank_id and not __import__("re").fullmatch(
            r"[A-Za-z0-9_-]+-verify-test-[A-Za-z0-9_-]+", args.bank_id):
        sys.exit("Refusing: --bank-id must be a throwaway '-verify-test-' "
                 "bank, never an organisation bank.")

    print("Live-verified 2026-12-17 on a team laptop; this run still "
          "uses synthetic data and a throwaway bank, and secrets are "
          "never printed.")
    provider = None
    try:
        if args.check_persistence:
            provider = _provider(args.bank_id, env, read_only=True)
            print(f"Fresh-process persistence check on bank {args.bank_id} "
                  "(read-only: recall/reflect only, no writes):")
            hits = _recall_and_reflect(provider)
        else:
            prefix = env.get("HINDSIGHT_BANK_PREFIX", "recallops")
            bank_id = f"{prefix}-verify-test-{uuid.uuid4().hex[:8]}"
            provider = _provider(bank_id, env)
            print(f"Throwaway test bank: {bank_id}")
            provider.ensure_bank()
            for memory in SYNTHETIC:
                result = provider.retain(memory)
                print(f"RETAIN {memory['id']} ({memory['outcome_state']}): "
                      f"reference={result['reference']} "
                      f"bank_id={result['bank_id']} "
                      f"retained_at={result['retained_at']} "
                      f"is_hindsight={result['is_hindsight']}")
            hits = _recall_and_reflect(provider)
            print("\nNow prove persistence from a FRESH process (new "
                  "terminal, same env vars, key not shown here):\n"
                  f"  python -m scripts.verify_hindsight {FLAG} "
                  f"--check-persistence --bank-id {bank_id}")
    except MemoryUnavailable as e:  # already key-free and friendly
        sys.exit(f"FAILED honestly, nothing faked: {e}")
    finally:
        if provider is not None:
            provider.close()  # client + worker thread, on every path
    if "VERIFY-VERIFIED-1" not in [h["memory"]["id"] for h in hits]:
        sys.exit("FAILED: the verified synthetic memory was not recalled "
                 "for the paraphrase. Record this result; do not tune the "
                 "script into a pass.")
    print("OK: verified synthetic memory recalled with its outcome label.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
