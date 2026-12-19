# Demo-day plan — reliability and honest backup

> ATHRIX — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Pages: login/signup, overview, new incident, incident detail, Memory Centre/item, history, analytics, tools, settings, help. Optional Groq LLM layer disabled by default (deterministic local structuring is the core; validated LLM leads only if explicitly enabled, never facts); persistent local SQLite for structured records (no account needed locally); live Hindsight verification reported PASSED 2026-12-17 on Rehan's laptop (`../evidence/hindsight-live-2026-12-17.md`); no live Groq verification claimed; `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. Outcomes: Suggested → Attempted → engineer-confirmed Verified successful/Failed/Inconclusive. See `../HANDOFF_REPORT.md`.

## The rule

If Hindsight or the network is down, say so and show the recorded live run plus code/tests. **Do not switch to mock mode and call it Hindsight. Ever.** Judges forgive latency; they do not forgive being misled.

Stack on the day: local SQLite = structured records/auth/tenant isolation on the demo laptop, FastAPI + static UI, Hindsight server-side only, Memory Off = labelled generic runbook (optional LLM disabled by default; not this baseline). Fallback order: narrate latency once → bannered mock-memory mode (label it NOT Hindsight) → recorded run.

## Day before

- [ ] Code frozen. Only demo-breaking fixes after this, each with a test and a rehearsal
- [ ] Fresh demo organisation signed up locally (78 simulated stories seeded) + fresh Hindsight bank seeded and verified; seed count and one successful recall recorded; `athrix.db` backed up with the app stopped
- [ ] Tenant isolation spot-checked: second organisation sees none of the demo org's data; app restarted once and SQLite records confirmed still there
- [ ] Full click path rehearsed at talking pace; slow/unavailable Hindsight fallback line practised once
- [ ] Real mode confirmed: health endpoint, mock banner absent, citations labelled Hindsight
- [ ] Novel incident still honest; judge-picks paths tested
- [ ] Benchmark run; the saved benchmark response (Tools page (deploy risk & benchmark) / GET /api/benchmark JSON) and report match; numbers in scripts/slides checked
- [ ] Backup video of the exact demo downloaded locally (both laptops) + screenshots in slides
- [ ] Two laptops charged, cables/adapters in one bag, hotspot tested; second laptop has this repo in bannered mock-memory mode running locally as the offline fallback
- [ ] Scripts printed; presenter/driver roles clear; timer for driver only
- [ ] Sleep. A rested presenter beats a graph visualisation

## Morning of

- [ ] Re-verify bank, warm-up call if allowed, know median latency
- [ ] Start the local app a few minutes early, then test the exact click path once, end to end, on the demo laptop and network
- [ ] Browser zoom/font set, notifications off, no keys or private tabs on screen, `.env` never opened on stage
- [ ] Pre-filled inputs ready; nobody types a paragraph live
- [ ] Backup video opens offline; second laptop awake and logged in

## Rehearsals (minimum three)

1. Flow: 60-second wow moment until it is boring to you.
2. Hostile: outsiders ask the Q&A in `judge-qa.md`, pick scenarios, type symptoms.
3. Broken: network off / server killed. Practise the calm fallback line and playing the backup.

## If something breaks

Say once: "The live call is slow, so I'll show you the recorded run of exactly this flow, and the code and tests are in the repo." Then play it. No debugging on stage, no repeated apologies, no pretending.

| Failure | Response |
|---|---|
| Hindsight slow/unavailable | Say so plainly, narrate once, click once. Still down → bannered mock-memory fallback, labelled NOT Hindsight, or the recorded run |
| Slow reflect | Narrate the staged loading; evidence first; move on if it degrades honestly |
| Hindsight/network down | Hotspot once, quickly; else recorded live run + code/tests |
| Wrong diagnosis live | Do not argue with the screen. Show evidence/scores, name it as a limitation, use a tested scenario |
| Laptop/projector | Second laptop, screenshots, printed script |
| Time cut | 60-second script. Protect: red box, On vs Off, honesty line |

## Cut order if time is short

Never cut: real Hindsight, evidence/citations, live learning, honesty case, backup video, rehearsal. Cut breadth before quality.

Update 2026-12-16: primary sequence is the PDF 5-7 minute script in
`demo-scripts.md` with its on-screen evidence checklist. Fallback recording
is distinguished from live (see `../evidence/README.md`); SQLite
records persist across restarts, but that is never a Hindsight
persistence demo, and mock TF-IDF is NOT Hindsight. There is
no shared/hard-coded account — prepare the demo organisation by signup.
