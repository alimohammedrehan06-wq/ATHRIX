# Evidence — live verification record filed 2026-12-17

PROJECT-K. Team: Dasari Sumith — Team Leader, Mohammad Rehan Ali,
G. Sree Satvik Reddy.

**This folder contains one filed record:**
`hindsight-live-2026-12-17.md` — a redacted record of live Hindsight
verification reported PASSED on 2026-12-17 on Rehan's laptop (VS Code
Copilot report; not run in this workspace; throwaway bank
`recallops-verify-test-edc006b7`, both synthetic Retains
`is_hindsight=True`, Recall verified rank 1 score 0.85 + failed rank 3
score 0.5412, Reflect cited records in 8.43s, fresh-process read-only
persistence passed, app via `run.bat` with no mock banner and status
"Hindsight (configured)", fresh org honestly no relevant history).
No keys/secrets are in that file. Primary screenshots/raw logs from
that laptop, and a re-run on the final build/demo bank, are still to
attach (see `CHECKLIST.md`). No live Groq verification is claimed and
nothing is claimed deployed. Do not fill this folder with mock,
simulated-provider, fake-transport or invented material labelled as
real. Simulated *incident data* in a real Hindsight run is fine if
labelled simulated; a mock TF-IDF run is NOT Hindsight evidence, and a
local SQLite restart proves structured-record persistence only, not
Hindsight persistence.

## Redaction rules (apply before saving anything)
- Never include API keys, tokens, passwords, `.env` contents, auth headers,
  private tabs/notifications, or personal email addresses beyond what the
  team deliberately approves for audit display.
- Crop/blur secrets rather than covering them reversibly; check terminal
  scrollback and URL query strings; re-open the saved file to verify.
- Keep mode labels, timestamps, references, outcome labels and simulated
  labels visible — evidence without its labels is not evidence.
- Record date/time, mode, base URL host (not key), bank id, app commit or
  version if one exists, and who ran it.

## Fallback recording plan (distinguished from live)
A real verification run has been reported (above); next, record the
final demo-bank flow exactly as rehearsed, label the file and
the spoken intro "recorded live run on [date], not live now", keep it
local on two laptops, and use it only if live connectivity fails. A mock
recording, if ever made, must be labelled mock/NOT Hindsight throughout and
never substituted silently. See `../docs/demo-day-plan.md`.

Files: `hindsight-live-2026-12-17.md`, `CHECKLIST.md`, `TEMPLATE_hindsight-operations.md`,
`TEMPLATE_test-results.md`, `TEMPLATE_reflection-traceability.md`.
