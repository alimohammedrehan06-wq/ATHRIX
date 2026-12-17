"""Seed simulated stories into local SQLite, and separately and only when
asked, retain them into Hindsight.

  SEED_EMAIL=... SEED_PASSWORD=... python -m scripts.seed
      # log in to the local SQLite database (PROJECT_K_DB_PATH, default
      # project-k.db) and bulk-seed the 78 simulated stories (idempotent)
  ... MEMORY_MODE=hindsight HINDSIGHT_API_KEY=... \
      python -m scripts.seed --hindsight  # + retain into the org bank

Sign up in the app first; this script logs in as that existing owner and
never creates an account. Hindsight seeding calls an LLM per story
server-side: expect minutes and some credit use. Never seed live on stage.
Re-running is an upsert (document_id). Credentials come from env only and
are never printed. The Hindsight half has NOT been run live yet.
"""
import argparse
import os
import sys

from recallops.memory import get_provider
from recallops.safety import redact
from recallops.seed_data import SEED_MEMORIES
from recallops.stores import SQLiteStore


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hindsight", action="store_true",
                    help="also retain into Hindsight (minutes + credits)")
    args = ap.parse_args()
    email, password = os.getenv("SEED_EMAIL"), os.getenv("SEED_PASSWORD")
    if not email or not password:
        sys.exit("Set SEED_EMAIL / SEED_PASSWORD for the organisation owner "
                 "(sign up in the app first).")
    store = SQLiteStore()
    auth = store.login(email, password)
    try:
        _seed(store, auth, args)
    finally:
        store.logout(auth["token"])  # never leave a live session behind


def _seed(store, auth, args):
    print("Local SQLite bulk seed:", store.bulk_seed(auth["token"], SEED_MEMORIES))
    if args.hindsight:
        if os.getenv("MEMORY_MODE") != "hindsight":
            sys.exit("Set MEMORY_MODE=hindsight + Hindsight env vars first.")
        org_id = (auth.get("organisation") or {}).get("id")
        provider = get_provider(SEED_MEMORIES, org_id)
        print(f"Retaining {len(SEED_MEMORIES)} simulated stories into bank "
              f"{provider.bank_id} — minutes and credits, do not do this live.")
        failures = []
        try:
            provider.ensure_bank()
            for m in SEED_MEMORIES:
                try:
                    provider.retain(m)
                except Exception as e:  # noqa: BLE001 - report per item
                    failures.append((m["id"], redact(str(e))[:200]))
        finally:
            provider.close()
        print(f"retained {len(SEED_MEMORIES)-len(failures)}, failed {len(failures)}")
        for f in failures:
            print("  FAILED", *f)


if __name__ == "__main__":
    main()
