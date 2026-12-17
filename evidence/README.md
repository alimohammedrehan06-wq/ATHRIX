# Evidence — EMPTY (templates only)

PROJECT-K. Team: Dasari Sumith — Team Leader, Mohammad Rehan Ali,
G. Sree Satvik Reddy.

**This folder contains no evidence yet.** No live Hindsight or Groq call
has been made from this app and nothing has been deployed, so there are no real screenshots,
log excerpts, memory references or reflection artefacts to put here. Do not
fill it with mock, simulated-provider, fake-transport or invented material
labelled as real. Simulated *incident data* in a real Hindsight run is fine
if labelled simulated; a mock TF-IDF run is NOT Hindsight evidence, and a local SQLite restart proves structured-record persistence only, not Hindsight persistence.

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
Only after a real run succeeds: record that exact flow, label the file and
the spoken intro "recorded live run on [date], not live now", keep it
local on two laptops, and use it only if live connectivity fails. A mock
recording, if ever made, must be labelled mock/NOT Hindsight throughout and
never substituted silently. See `../docs/demo-day-plan.md`.

Files: `CHECKLIST.md`, `TEMPLATE_hindsight-operations.md`,
`TEMPLATE_test-results.md`, `TEMPLATE_reflection-traceability.md`.
