# Keys — Hindsight (and optional Groq)

> PROJECT-K — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Persistent local SQLite for structured records (no account needed locally); no live Hindsight/Groq call from the app yet; `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. See `../HANDOFF_REPORT.md`.

No key in this repo, in `dist/`, in chat, in slides, or in git. Ever.

**Structured data needs no key and no account.** The only structured
store is local SQLite (`PROJECT_K_DB_PATH`, default `project-k.db` in
the repo root). Protect the file itself: it holds pbkdf2 password hashes
and hashed session tokens, so never commit it, share it, or put it in a
screenshot. Backup/reset: stop the app first (`deployment.md`).

**Hindsight** (adapter verified against official docs + hindsight-client
1.3.2 signatures; **no live call made from the app yet**):
1. Hindsight Cloud account + API key for the app; check hackathon
   credits first. (A separate Muse Hindsight connection was checked
   read-only and showed 0 banks — that is not this app's integration
   and does not give the app a key.)
2. In the app's `.env` (copied from `.env.example`, never committed):
   `MEMORY_MODE=hindsight`, `HINDSIGHT_BASE_URL=https://api.hindsight.ai`,
   `HINDSIGHT_API_KEY` (from your password manager), and optionally
   `HINDSIGHT_BANK_PREFIX`, `HINDSIGHT_TIMEOUT_SECONDS`,
   `HINDSIGHT_MAX_RETRIES`. Banks are per organisation:
   `recallops-{organisation_id}`.
3. Run the verification script below first. Then seed from a laptop,
   never live on stage: it takes minutes + credits and upserts by stable
   `document_id`. Laptop-only `SEED_EMAIL`/`SEED_PASSWORD` in `.env` if
   the seed script asks for the demo account; never reuse a personal
   password.
4. Tune `HINDSIGHT_EVIDENCE_THRESHOLD` / `HINDSIGHT_MIN_TOP_SCORE` in
   `recallops/memory.py` against real ranking (novel must stay "no
   history"), re-run the benchmark, quote only measured numbers.

Docs: https://hindsight.ai/oss/sdks/python ·
https://hindsight.ai/oss/developer/api/retain ·
https://hindsight.ai/oss/developer/api/recall ·
https://hindsight.ai/oss/developer/api/reflect

Mock memory is TF-IDF and bannered. Never present it as Hindsight.

## Optional Groq LLM (disabled by default)

No Groq key is needed for the core app. Only if the team chooses it:
server-side env `LLM_MODE=groq`, `GROQ_API_KEY` (the app's own working
key, in a password manager / `.env` only, never chat, git, slides or
`dist/`), optional `GROQ_MODEL` (default `openai/gpt-oss-120b`),
`GROQ_BASE_URL`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`. Without both
`LLM_MODE=groq` and the key, no call is made. Output is strict-validated
investigation leads over redacted retrieved evidence only; unknown
citations discard the whole output. Fake-transport tested only — no live
Groq call has been made from the app, and a configured LLM is
`verified: null` until a real analysis succeeds. Separate Muse-side
Groq connection checks returned 403 Forbidden three times and no
generation was run, so do not assume an existing Groq key works: verify
the app's own key deliberately, or leave Groq disabled.

## First live Hindsight check (once the app's own key exists)

`scripts/verify_hindsight.py` is UNTESTED LIVE; only its refusal guards
are tested. From a laptop, never on stage, with the key only in the
environment:

```bash
HINDSIGHT_BASE_URL=https://api.hindsight.ai HINDSIGHT_API_KEY=<from password manager> \
    python -m scripts.verify_hindsight --i-understand-this-writes-to-hindsight
```

It refuses without the explicit write flag, key and base URL; writes only
synthetic data to a throwaway `{prefix}-verify-test-{run}` bank; retains a
verified and a failed experience; recalls a differently worded query;
reflects; and prints references/timestamps. Then run the exact
fresh-process `--check-persistence --bank-id <printed bank id>` command it
prints (recall/reflect only). Record real output in `../evidence/` with
secrets redacted. A failure is a result: do not tune the script into a
pass or present mock output as Hindsight.
