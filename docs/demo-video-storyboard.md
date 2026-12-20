# Demo video storyboard (record-now cut about 3:35; social cut about 0:50)

> ATHRIX — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Pages: login/signup, overview, new incident, incident detail, Memory Centre/item, history, analytics, tools, settings, help. Optional Groq LLM layer disabled by default (deterministic local structuring is the core; validated LLM leads only if explicitly enabled, never facts); persistent local SQLite for structured records (no account needed locally); live Hindsight verification reported PASSED 2026-12-17 on Rehan's laptop (see `../evidence/hindsight-live-2026-12-17.md`; not run in this workspace; no live Groq verification claimed); `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. Outcomes: Suggested → Attempted → engineer-confirmed Verified successful/Failed/Inconclusive. See `../HANDOFF_REPORT.md`.

Confirm any official length limit first — the doc we have does not give one; if a limit is shorter, cut the Memory On/Off and pattern-model rows first, never the simulated label or the warning. The word-for-word narration to record is in `demo-scripts.md` ("RECORD NOW — primary demo video script", about 3:35, plus a 50-second social cut). Record in real Hindsight mode on the local app (SQLite records on the laptop — say so). Live verification was reported PASSED 2026-12-17 on Rehan's laptop (`../evidence/hindsight-live-2026-12-17.md`); re-check the demo bank/build off camera first. If a segment is mock, simulated, or a recorded live run, label it on screen. Simulated-data label visible throughout. No keys, no notifications, no copyrighted music you do not have rights to. Captions on.

Click at talking pace and never cut out a real wait to imply it did not happen (a disclosed cut for latency is fine). Memory Off narration stays "a generic runbook, no memory consulted" — the optional LLM layer is disabled by default and not used here.

| Time | Shot | Narration (adapt only to true labels/numbers) |
|---|---|---|
| 0:00–0:20 | Title/overview; simulated label + Hindsight status, no mock banner | Team intro (Dasari Sumith, Leader; Mohammad Rehan Ali; G. Sree Satvik Reddy), simulated data labelled. Full line in `demo-scripts.md`. |
| 0:20–0:45 | New incident → guided symptom intake prompts (service, symptoms, recent change, impact), prepared simulated checkout incident | Guided intake structures the incident before memory is consulted. |
| 0:15–0:45 | Diagnosis; zoom red Do-NOT box; evidence cards | "A tired engineer would restart the database. ATHRIX remembers INC-1001: that restart was temporary, and the failure came back in two hours. The real cause was a connection leak in Payments." |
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

- [ ] Real mode re-checked that day on the demo build/bank (local SQLite records + Hindsight memory, server-side; 2026-12-17 laptop verification is background, not a substitute); mock banner absent; status "Hindsight (configured)"; demo organisation + bank seeded/warmed; guided symptom intake reachable; `athrix.db` backed up (app stopped)
- [ ] Script printed; baseline label and numbers checked against the app and the saved benchmark response (Tools page (deploy risk & benchmark) / GET /api/benchmark JSON)
- [ ] 1080p or better, browser zoom readable on a phone, cursor visible, notifications off
- [ ] Quiet room, mic close, one test take for audio; voiceover scripted, not improvised
- [ ] Pre-filled inputs; no long typing; no waiting in silence — narrate latency or cut honestly (never fake instant live calls; a disclosed cut is fine)
- [ ] Captions added and proofread; names/links correct
- [ ] Watch the export end to end: no keys, no private tabs, simulated label visible
- [ ] Upload, check link in a private browser window, keep a local copy as the demo-day backup

Update 2026-12-17: live Hindsight verification was reported PASSED on
Rehan's laptop (throwaway bank `recallops-verify-test-edc006b7`, both
synthetic Retains `is_hindsight=True`, Recall verified rank 1 score
0.85 + failed rank 3 score 0.5412, Reflect cited records in 8.43s,
fresh-process read-only persistence passed, `run.bat` no mock banner,
fresh org honestly no relevant history; redacted record in
`../evidence/hindsight-live-2026-12-17.md`). No demo video exists yet —
record it now from `demo-scripts.md`. Show the evidence, not just a UI
walkthrough: guided symptom intake, Retain reference+timestamp+
provider, differently worded Recall with score components/source/
outcome label, failed/inconclusive history, Reflect source ids, and a
persistence check labelled exactly (SQLite restart is not Hindsight
persistence). A recorded run must be labelled recorded; mock must be
labelled mock, NOT Hindsight. Pattern ML, if shown: 98.19% synthetic
held-out accuracy, caveated, advisory only. Tests, if mentioned:
final test count (see `../IMPLEMENTATION_REPORT.md` for the final count; 289/387 are historical counts).

## Social cut (about 50 seconds)

Use the word-for-word social script in `demo-scripts.md`: hook,
guided symptom intake, red warning with evidence, engineer-confirmed
outcome retained, simulated label, links in description. Captions on,
vertical/square acceptable, no keys or private tabs.
