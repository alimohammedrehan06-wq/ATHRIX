# Live Hindsight verification — reported 2026-12-17 (redacted)

PROJECT-K — AI-Powered Self-Learning Incident Intelligence Agent.
Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali,
G. Sree Satvik Reddy. HackwithHyderabad 4.0, Hindsight hackathon.

## Provenance — read this first

This is a **redacted record of a result reported from Rehan's laptop**
(VS Code Copilot report, 2026-12-17). It was **not run in this
workspace**, and no raw terminal output, screenshot, API key, token,
password, `.env` contents or other secret is included here. Do not
present this file as independently re-verified in this workspace.
Before submission, the team should attach or link the original
redacted output/screenshots from that laptop run if the organisers
require primary artefacts, and re-check that nothing secret is visible.

Data used: synthetic / simulated only, labelled as such.
Throwaway verification bank: `recallops-verify-test-edc006b7`
(this is a test bank, not the demo organisation's bank).

## Reported results

| Check | Reported result |
|---|---|
| Verification run | **PASSED** (2026-12-17, Rehan's laptop) |
| Bank | Throwaway bank `recallops-verify-test-edc006b7` |
| Retain (synthetic, verified experience) | `is_hindsight=True` |
| Retain (synthetic, failed experience) | `is_hindsight=True` |
| Recall (differently worded query) | Verified experience at **rank 1, score 0.85**; failed experience at **rank 3, score 0.5412** |
| Reflect | Cited the retained records; took **8.43s** |
| Fresh-process persistence | **Passed** — a fresh process, read-only check, still recalled/reflected the retained records |
| App start | Started via `run.bat` on the laptop |
| Mock banner | **Absent** (app was not in bannered mock mode) |
| Service status shown | `Hindsight (configured)` |
| Fresh organisation, new incident | Honestly showed **no relevant history** (no invented cause) |

## What this does and does not prove

- It supports: live Retain, Recall and Reflect worked end to end on
  that laptop on 2026-12-17 with synthetic data, Recall ranked the
  verified experience first and still surfaced the failed experience,
  Reflect cited records, and retained memory survived into a fresh
  process (read-only). The app also ran in real mode with no mock
  banner, and a fresh organisation got an honest "no relevant
  history" result.
- It does **not** by itself prove: production readiness, real-world
  incident accuracy, demo-bank seeding quality, threshold tuning for
  every paraphrase, observation consolidation, or that the exact
  final submission build/bank was the one tested. Re-run the demo
  flow on the final build and demo bank before recording/submitting,
  and record that run separately.
- `Hindsight (configured)` is the app's service-status wording. It is
  not, on its own, the verification — the verification above is.
- A local SQLite restart still proves structured-record persistence
  only. The fresh-process check above is the Hindsight persistence
  evidence; keep the two labelled separately.
- Mock mode, if ever shown, remains bannered TF-IDF memory and is
  **NOT Hindsight**. Simulated seed/fixture data remains labelled
  simulated.
- No live Groq verification is claimed here. The optional Groq layer
  remains disabled by default unless the team deliberately enables
  and verifies it.

## Redaction

No keys, secrets, passwords, tokens, auth headers, `.env` contents,
personal email addresses or private tabs are recorded in this file.
The throwaway bank id and the scores/timing above are the only run
identifiers kept, because they are the evidence. If screenshots or
raw logs are added later, apply the redaction rules in `README.md`
in this folder and re-open the saved files to verify before sharing.
