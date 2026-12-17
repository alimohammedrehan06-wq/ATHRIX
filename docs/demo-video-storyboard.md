# Demo video storyboard (2–3 minutes)

> PROJECT-K — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Pages: login/signup, overview, new incident, incident detail, Memory Centre/item, history, analytics, tools, settings, help. Optional Groq LLM layer disabled by default (deterministic local structuring is the core; validated LLM leads only if explicitly enabled, never facts); persistent local SQLite for structured records (no account needed locally); no live Hindsight/Groq call from the app yet; `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. Outcomes: Suggested → Attempted → engineer-confirmed Verified successful/Failed/Inconclusive. See `../HANDOFF_REPORT.md`.

Confirm any official length limit first — the doc we have does not give one. Record in real Hindsight mode on the local app (SQLite records on the laptop — say so). If a segment is mock, simulated, or a recorded live run, label it on screen. Simulated-data label visible throughout. No keys, no notifications, no copyrighted music you do not have rights to. Captions on.

Click at talking pace and never cut out a real wait to imply it did not happen (a disclosed cut for latency is fine). Memory Off narration stays "a generic runbook, no memory consulted" — the optional LLM layer is disabled by default and not used here.

| Time | Shot | Narration (adapt only to true labels/numbers) |
|---|---|---|
| 0:00–0:15 | Title, then Overview → New incident; inject simulated false-fix scenario | "We don't remember incidents. We remember which fixes failed. This is PROJECT-K — simulated demo data, Hindsight memory. Checkout is down." |
| 0:15–0:45 | Diagnosis; zoom red Do-NOT box; evidence cards | "A tired engineer would restart the database. PROJECT-K remembers INC-1001: that restart was temporary, and the failure came back in two hours. The real cause was a connection leak in Payments." |
| 0:45–1:10 | Memory On vs Off, labels readable | "Same incident, both sides labelled. Without Hindsight memory — a generic runbook, no memory consulted — the old mistake. With memory: a possible cause needing verification, evidence, warning." |
| 1:10–1:35 | Evidence card open; citations; confidence reasons | "Every claim about the past is cited. Retain stores the full story, recall finds it, reflect answers with citations — and our guardrails check the recommendation against recorded outcomes." |
| 1:35–1:55 | Record outcome live; Memory Centre updates | "It learns in front of you. The outcome and the corrected belief are retained for the next person on call." |
| 1:55–2:15 | Deploy-risk check, pre-filled | "And it is proactive: before a risky deploy, memory warns from past outcomes — before the outage, not after." |
| 2:15–2:35 | Novel incident; then benchmark table with limitations | "No history means it says so, instead of guessing. Our held-out simulated benchmark, with limitations on screen: [MEASURED NUMBERS ONLY]." |
| 2:35–2:50 | Team / repo / close | "Postmortem import is future work. A human approves every action. We don't remember incidents. We remember which fixes failed." |

## Shot list to capture separately

- Overview → incident detail transition
- Red Do-NOT box close-up (also the README/social screenshot)
- Evidence card + citations
- On vs Off side by side
- Outcome form → Memory Centre update
- Deploy-risk warning + honest no-history check
- Novel incident honesty
- Benchmark with caveats visible
- Optional: 5 seconds of code/tests, no secrets visible

## Recording checklist

- [ ] Real mode verified that day (local SQLite records + Hindsight memory, server-side); mock banner absent; demo organisation + bank seeded/warmed; `project-k.db` backed up (app stopped)
- [ ] Script printed; baseline label and numbers checked against the app and the saved benchmark response (Tools page (deploy risk & benchmark) / GET /api/benchmark JSON)
- [ ] 1080p or better, browser zoom readable on a phone, cursor visible, notifications off
- [ ] Quiet room, mic close, one test take for audio; voiceover scripted, not improvised
- [ ] Pre-filled inputs; no long typing; no waiting in silence — narrate latency or cut honestly (never fake instant live calls; a disclosed cut is fine)
- [ ] Captions added and proofread; names/links correct
- [ ] Watch the export end to end: no keys, no private tabs, simulated label visible
- [ ] Upload, check link in a private browser window, keep a local copy as the demo-day backup

Update 2026-12-16: show the PDF evidence, not just a UI walkthrough —
Retain reference+timestamp+provider, differently worded Recall with score
components/source/outcome label, failed/inconclusive history, Reflect
source ids, and a persistence check labelled exactly (SQLite restart is not Hindsight persistence) (see
`demo-scripts.md` checklist and `../evidence/`). A recorded run must be
labelled recorded; mock must be labelled mock, NOT Hindsight. No live video evidence exists yet.
