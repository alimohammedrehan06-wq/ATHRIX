# Demo scripts — word for word, with clicks

> ATHRIX — AI-Powered Self-Learning Incident Intelligence Agent. Team PROJECT K presents ATHRIX. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Pages: login/signup, overview, new incident, incident detail, Memory Centre/item, history, analytics, tools, settings, help. Optional Groq LLM layer disabled by default (deterministic local structuring is the core; validated LLM leads only if explicitly enabled, never facts); persistent local SQLite for structured records (no account needed locally); live Hindsight verification reported PASSED 2026-12-17 on Rehan's laptop (see `../evidence/hindsight-live-2026-12-17.md`; not run in this workspace; no live Groq verification claimed); `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. Outcomes: Suggested → Attempted → engineer-confirmed Verified successful/Failed/Inconclusive. See `../HANDOFF_REPORT.md`.

Rules: adapt names/numbers to what this build actually does. Do not read a line the app cannot back up. Memory Off in **this version** is a labelled generic runbook baseline (not an LLM, not a same-model ablation) — the optional LLM layer is disabled by default and is not this baseline, so always say "a generic runbook, no memory consulted". All demo/seed data is simulated and labelled; say so before judges ask. Mention guided symptom intake when you show intake. Pattern ML, if mentioned, is advisory only at 98.19% synthetic held-out accuracy, caveated — never real-world accuracy. Test count, if mentioned, is the final count (see `../IMPLEMENTATION_REPORT.md` for the final count) — never quote 289/387/463 as current. Presenter and driver should be different people if team size allows.

Stack truth for every script: **local SQLite** = structured records, auth and tenant isolation on the demo laptop (`athrix.db`, persists across restarts); **FastAPI** serves the API + static UI; **Hindsight** is called server-side only (key never in the browser). The offline fallback is this same repo in bannered mock-memory mode (`MEMORY_MODE=mock`, TF-IDF, NOT Hindsight) plus the recorded run.

**Pace is part of the demo:** click at talking pace and narrate real Hindsight latency instead of hammering Refresh/retry. The UI never polls and bootstrap is reused, so there is no data-service quota to hit; if a Hindsight call is slow or unavailable, say so plainly and use the fallback line below.

Before any script: re-check real Hindsight mode on the local demo laptop that day (live verification was reported PASSED 2026-12-17 on Rehan's laptop — `../evidence/hindsight-live-2026-12-17.md` — but the demo bank/build you show must work on camera), mock banner absent, demo organisation + Hindsight bank seeded and warmed, guided symptom intake reachable, `athrix.db` backed up (app stopped), notifications off, zoom readable, backup video local, this repo in bannered mock-memory mode fallback open on the second laptop, labelled as mock if used.

## RECORD NOW — primary demo video script (about 3 minutes 30 seconds)

This is the script to record first. It assumes the final build is
running locally in real Hindsight mode. Live verification was reported
PASSED on 2026-12-17 on Rehan's laptop (throwaway bank
`recallops-verify-test-edc006b7`; see
`../evidence/hindsight-live-2026-12-17.md`) — still re-check the exact
flow once, off camera, on the demo organisation/bank you will record,
because the recording must show what is on screen that day.

**Before pressing record (2 minutes, not narrated):**

- [ ] App started the way you will show it (for example `run.bat`);
      **no mock banner** visible; status reads "Hindsight (configured)"
- [ ] Logged in to the demo organisation; simulated-data label visible;
      guided symptom intake reachable from New incident
- [ ] Notifications off, no keys/`.env`/private tabs anywhere on screen,
      browser zoom readable on a phone, cursor visible
- [ ] One off-camera click-through done; backup copy of `athrix.db`
      made with the app stopped; this script open on a second screen
- [ ] If anything on screen differs from a line below, change the line,
      not the truth. Never call mock TF-IDF "Hindsight".

**Say the quoted lines word for word. Brackets are screen actions —
do not read them aloud. Pause where a real call is loading; do not cut
a wait to fake instant results (a disclosed cut is fine).**

| Time | Screen action | Narration (word for word) |
|---|---|---|
| 0:00–0:20 | [Title/overview on screen. Point at the simulated-data label and the Hindsight status. No mock banner.] | "Hi, I'm Mohammad Rehan Ali, from Team PROJECT K. Dasari Sumith is our team leader, and G. Sree Satvik Reddy is our third member. This is ATHRIX, our self-learning incident intelligence agent for HackwithHyderabad 4.0. The demo data is simulated, and it is labelled that way on screen." |
| 0:20–0:45 | [Click New incident. Show the guided symptom intake: move slowly through its exact questions — "What were you doing?", "What happened?", "When did it start?", "Did anything change recently?" — plus the paste error/log text field, using the prepared simulated checkout incident. Do not type secrets or long logs.] | "Every team knows this night. Checkout hangs, a tired engineer applies the obvious fix, and three weeks later a different person repeats the same mistake. Our guided symptom intake asks what you were doing, what happened, when it started, and whether anything changed recently — so even an employee who cannot explain the problem can report it, and the incident is structured before any memory is consulted." |
| 0:45–1:10 | [Submit the incident. While it loads, keep the cursor still. If Reflect takes several seconds, use the fill line in the next row and wait.] | "Checkout is timing out, and the database connection pool is saturated. The obvious move is to restart the database. ATHRIX is now recalling prior experience from Hindsight, and reflecting on what it finds. This can take a few seconds, and I am leaving that wait in." |
| 1:10–1:40 | [Diagnosis visible. Point first at the evidence/source incidents, then at the red Do-NOT / warning area, then at the outcome labels.] | "It does not just find the old incident. It remembers the outcome. Restarting the database was temporary last time; the failure came back, because the restart only cleared leaked sessions. The verified fix addressed the connection leak in Payments. So the warning is the product: do not repeat a fix that memory shows only hid the problem. Every claim about the past is cited, and a recalled experience is a possible lead, not proof." |
| 1:40–2:05 | [Show Memory On vs Off / the labelled generic-runbook baseline if visible; otherwise stay on the diagnosis and point at the labels.] | "Without memory, this comparison is a labelled generic runbook, no memory consulted, and the restart is suggested again. With Hindsight memory, the same restart is in the warning area. Memory changed the decision, not just the wording. A human still approves every action; nothing auto-executes." |
| 2:05–2:35 | [Record the outcome live: Suggested, then Attempted, then engineer-confirmed Verified successful with the prepared evidence text. Submit. Open Memory Centre and show the retained record / reference if displayed.] | "Now it learns in front of you. A suggestion is not verification. We mark the action attempted, then an engineer confirms it verified successful, with evidence. Only then is the experience retained into Hindsight, so the next person on call inherits this night, including what failed before." |
| 2:35–3:00 | [Submit or open the prepared differently worded related incident, or show Recall in Memory Centre. Point at score/source/outcome label. Then show the fresh/novel incident result if prepared.] | "A differently worded incident can recall that experience, with its source and outcome label shown. And when there is no relevant history, ATHRIX says so instead of inventing a cause. In an outage, a confident wrong answer is worse than no answer." |
| 3:00–3:20 | [Show Reflect / Memory Centre patterns with source ids, or the analytics/tools view only if it matches the narration. Do not show a benchmark number unless its caveats are on screen.] | "Reflect then summarises patterns across retained experiences, with source references you can audit. Our pattern model is advisory only: ninety-eight point one nine percent on a synthetic held-out set across thirty-two problem categories, with caveats in the repo. That is not real-world accuracy, and it does not replace Hindsight memory." |
| 3:20–3:35 | [Back to overview/title. Simulated label still visible. Stop.] | "Formal interface, local SQLite records, Hindsight memory server-side, and the final test count [presenter: read it from `../IMPLEMENTATION_REPORT.md`
verified count before recording; never read the token aloud]. We don't remember incidents. We remember which fixes failed. Thank you." |

**If a live call fails while recording:** stop, keep the take, and say
on the next take: "That live call did not complete, so I am showing
the recorded run of exactly this flow, labelled as recorded." Never
switch silently to mock mode. If you must show mock, say: "This is
bannered mock TF-IDF memory, NOT Hindsight. It shows the workflow; it
does not prove live Hindsight."

**After recording:** watch the export end to end (no keys, no private
tabs, simulated label visible, captions proofread), upload, check the
link in a private window, and keep a local copy as the demo-day backup.

## RECORD NOW — shorter social video script (about 50 seconds)

Vertical or square is fine; captions on; simulated label visible;
screen-record the same real-mode flow, or film Rehan with the screen
behind him. Say word for word:

| Time | Screen action | Narration (word for word) |
|---|---|---|
| 0:00–0:08 | [Face camera or title + app overview] | "We don't remember incidents. We remember which fixes failed." |
| 0:08–0:22 | [Guided symptom intake, then submit the simulated checkout incident] | "I'm Rehan, from Team PROJECT K, presenting ATHRIX at HackwithHyderabad 4.0. Checkout is hanging, and the obvious fix is restarting the database." |
| 0:22–0:38 | [Diagnosis: evidence, then red warning area] | "ATHRIX remembers that restart was only temporary. The real cause was a connection leak, so it warns us before we repeat the mistake, with evidence cited." |
| 0:38–0:50 | [Outcome confirmed, then Memory Centre] | "An engineer confirms the real fix, Hindsight retains it, and the next person inherits the lesson. Simulated demo data, labelled. Links in the description." |


## 60-second version (live pitch cut)

**[0:00 — New incident page. Click the simulated scenario: "Checkout is hanging" / the false-fix scenario]**
"Checkout is down. Payments is timing out and the database connection pool is saturated. A tired engineer, and a normal AI with no memory, would restart the database."

**[0:15 — Diagnosis loads. If slow, fill: "ATHRIX is recalling past incidents and recent changes from Hindsight, then reflecting on what it found."]**
"ATHRIX remembers what happened last time. Likely cause: a connection leak in Payments, with evidence — INC-1001 and INC-1002. And this red box is the product: do not restart the database. We tried that in INC-1001. It was temporary. The failure came back in two hours, because the restart only cleared the leaked sessions."

**[0:40 — Incident detail: Memory on vs off section]**
"Same incident. Without Hindsight memory — a generic runbook, no memory consulted — the restart is suggested again. With Hindsight, it is in the red box. The data is simulated and labelled; the memory behaviour is the point."

**[0:55 — Face the judges]**
"We don't remember incidents. We remember which fixes failed."

## 3-minute version

**[0:00 — Overview, then New incident]**
"Hi, we're ATHRIX, and this is ATHRIX. Every engineering team has had this night: something breaks, the person on call fixes it at 3 a.m., and three weeks later it breaks again — and a different person makes the exact same mistake. The knowledge existed. It just wasn't there when it mattered. ATHRIX is an incident agent with Hindsight memory, and the important part is what it remembers: not just incidents, but which fixes were engineer-verified, which failed, and which only hid the problem. All the data you'll see is simulated, and it's labelled that way."

**[0:30 — Click: inject the false-fix scenario]**
"Checkout is hanging. Payments is timing out, the database connection pool is saturated, idle sessions are climbing. [While it loads: The agent is recalling past incidents and recent changes from Hindsight — semantic, keyword, graph, and temporal search together — and then reflecting on what it found.]"

**[0:50 — Diagnosis visible. Point at evidence, then the red box]**
"It says the likely cause is a connection leak in Payments, and it shows its evidence: INC-1001 and INC-1002. Confidence comes with reasons, not a made-up percentage. But this red box is the product. Do not restart the database. We tried that in INC-1001. It was temporary. The failure came back in two hours, because the restart only cleared the leaked sessions. A search tool would have found that incident. Only outcome memory stops you repeating it."

**[1:25 — Incident detail: Memory on vs off section]**
"Don't take my word for it. Same incident, both sides labelled on screen. Without Hindsight memory — a generic runbook, no memory consulted — restart the database: the exact mistake from last time. With memory: a possible cause needing verification, evidence, and the warning. Memory changed the decision, not just the wording."

**[1:55 — Click: approve / record outcome. Pre-filled fix, engineer confirms Verified successful with evidence. Submit]**
"Now it learns in front of you. We apply the real fix, confirm Verified successful with evidence (Suggested → Attempted → confirmed; no auto-conversion), and retain the outcome into Hindsight. [Click: Memory Centre.] That memory, and the correction to the old belief that a restart fixes this, are now part of the bank. The next person on call inherits this night."

**[2:20 — Click: Deploy Risk. Pre-filled http-lib upgrade for Orders. Run check]**
"And it doesn't only react. Before we deploy an http-lib upgrade to Orders, we ask ATHRIX. It remembers this dependency caused trouble before, and which response made it worse. It warns us before the outage, not after." [Only keep the middle sentence if the final seed/UI shows exactly that.]

**[2:45 — Close]**
"When it has no relevant history, it says so instead of inventing a cause — we can show you that too. Post-mortems generated and published in ATHRIX are retained as lessons (importing a team's existing post-mortems is future work), no production access needed, and a human approves every action. We don't remember incidents. We remember which fixes failed. Thank you — happy to take questions, or you can pick the next failure yourselves."

## 5-minute version

Use the 3-minute script and insert proof, not new features.

**Insert after diagnosis (about 1:25) — evidence and guardrails, 40s. [Click: an evidence card]**
"Every claim about the past is cited. If I open INC-1002, you can see the actual remembered story: symptoms, fix attempted, outcome, root cause. We built that because an incident agent you cannot audit is an incident agent you should not trust. Our own guardrail code also checks the recommendation against recorded outcomes, so even if a model suggests a fix that failed before, it gets moved into the red box. Destructive actions can never be a routine first step, secrets are redacted before storage, and nothing auto-executes."

**Insert after On vs Off (about 2:30) — novel incident, 35s. [Click: inject the novel scenario]**
"Here is an incident with no history in the bank. Watch what it does. No relevant history found. It will not guess a root cause. That sentence took real work — an evidence threshold with the scores shown, and tests — because the easiest thing for an AI to do is sound confident. In an outage, a confident wrong answer is worse than no answer."

**Insert after live learning (about 3:30) — timeline / observations, 30s**
"Over time, corrections accumulate: belief formed, evidence against it, belief corrected. [Show a real Hindsight observation verbatim with source facts ONLY if your bank produced one. Otherwise say: Hindsight consolidates observations in the background; what you're seeing here is our correction memory, and we won't fake an observation.] That is the difference between storing chats and accumulating expertise."

**Insert before close (about 4:15) — benchmark and limits, 35s. [Tools page: benchmark]**
"We tested it on held-out simulated incidents that are not in the memory bank, memory on and off, including novel cases where the correct answer is 'no history.' [Read only the numbers on screen / in the saved benchmark response (Tools page (deploy risk & benchmark) / GET /api/benchmark JSON), with the mode label.] These are simulated cases, the bank is small, and we are not claiming production impact. What we are claiming is narrower and true: with outcome memory, the agent repeats fewer failed fixes on these cases and cites its evidence." [Delete the last claim if the measured results do not support it; show the failure case and what you fixed instead.]

**Optional judge-picks moment (only if tested that morning):** "Pick a scenario, or type symptoms yourselves." Custom incident form, no long typing live.

**Close as in the 3-minute script.**

## If something breaks live

Say this, calmly, once: "The live call is slow, so I'll show you the recorded run of exactly this flow, and the code and tests are in the repo." Then play the backup (or switch to the bannered mock-memory fallback and say that is what it is). Do not debug on stage, do not apologise three times, do not pretend mock TF-IDF is live Hindsight. Judges forgive latency; they do not forgive being misled.

## PDF Section 11 clean-organisation sequence (verified in mock, 2026-12-16)

Transparent prepared synthetic wording — no answers in code, thresholds unchanged. Verified by `tests/test_final_integration.py` with local SQLite + bannered mock TF-IDF memory (NOT Hindsight):

1. Sign up a clean organisation with seed off; overview is empty.
2. New incident, environment `simulated`: Payments / "Checkout database connection pool exhausted" / "Checkout requests time out waiting for a database connection. Idle database sessions keep climbing after failed payments, and the connection pool reaches its limit." Actual result: no relevant memory, 0 recalled.
3. Record Suggested action, mark Attempted, then engineer-confirm Verified successful with evidence (connection leak on failed checkout paths). Actual: retained via mock provider, labelled simulated, incident resolved. Suggested→Verified directly is blocked (409).
4. Second incident, different wording: "Payments timing out on database pool" / "Payment requests time out waiting for database connections. Idle sessions keep rising until the pool has no connections left." Actual: first memory recalled (top score about 0.57 in probe; exact id is generated). Present it as a possible lead, not proof.
5. Confirm second outcome with evidence; Memory Centre Reflect: local observed counts (2 verified successful), mock interpretation explicitly does not synthesise insight.

Honest limitation found in QA: a looser paraphrase ("Buyers stuck at payment step… unused open sessions") scored 0.2515 top / 0.0838 arc evidence and stayed below the unchanged 0.18 arc threshold, because one memory is averaged over top-3 slots. Do not promise arbitrary paraphrases in mock TF-IDF. Live Hindsight Recall was later reported verified rank 1 (0.85) / failed rank 3 (0.5412) on 2026-12-17 with synthetic data in a throwaway bank; thresholds and paraphrase breadth still need checking on the demo bank. For a real-mode demo, re-verify this exact sequence first and say which mode is on screen.

## PDF 5-7 minute sequence (Hindsight-focused plan, Section 6)

Use this as the primary judged sequence once rehearsed. Synthetic fixture:
`fixtures/two_incident_demo.json`. Click at talking pace; narrate real
Hindsight latency, never hammer Refresh (the UI never polls).

| Time | Action | Say / show |
|---|---|---|
| 0:00-0:40 | Introduce ATHRIX and repeated incidents | "Teams repeatedly investigate similar failures. ATHRIX turns verified investigations into reusable experience. Data is synthetic and labelled." |
| 0:40-1:30 | Submit first synthetic database incident | Structured facts vs hypotheses; initially empty/low-relevance memory, said plainly |
| 1:30-2:20 | Suggested -> Attempted -> engineer-confirmed outcome with evidence | AI suggestion is not verification; a human confirms |
| 2:20-3:00 | Retain; open Memory Centre | Retain panel: reference, timestamp, provider |
| 3:00-4:10 | Differently worded related incident; Recall | Relevance/score components, source incident, "Possible lead, not proof" |
| 4:10-5:00 | Outcome history incl. prepared failed/inconclusive attempt | It remembers what did not work; labels stay distinct |
| 5:00-5:50 | Reflect over multiple memories | Recurring vs non-repeated, source memory/incident ids |
| 5:50-6:30 | Impact, architecture, limitations | "The system learns from verified experience while engineers retain control." |

### On-screen evidence checklist (do not skip, do not fake)

- [ ] Retain reference + `retained_at` timestamp + provider. Real
      Hindsight only if `is_hindsight` is true and document/bank are shown;
      mock shows a local-only reference, null document/bank, NOT Hindsight.
- [ ] Recall relevance explanation/score components + source incident link
      + outcome label of each recalled experience.
- [ ] Outcome labels: Suggested, Attempted, Verified successful, Failed,
      Inconclusive kept distinct.
- [ ] Reflect traceability: recurring and non-repeated arcs with source
      memory/incident ids; local counts vs provider interpretation.
- [ ] Persistence check, labelled exactly: an app restart proves local
      SQLite structured-record persistence; real Hindsight persistence is
      only the fresh-process/session recall after live Retain. Never stage
      a SQLite restart or mock memory as Hindsight persistence.
- [ ] Service status truthful: configured is not verified; optional LLM
      disabled/unavailable/invalid/ok shown as it is.

### Mock vs real wording

Mock: "This is bannered mock TF-IDF memory, NOT Hindsight, over local
SQLite records. It shows the workflow and guardrails; it does not prove
live Hindsight ranking or Hindsight persistence." Real: "Live Hindsight
verification was reported passed on 17 December 2026 on Rehan's laptop,
with synthetic data in a throwaway bank; what you are seeing now is
[the demo organisation/bank, re-checked today]." Only say that second
clause if it is true that day. If any operation is incomplete on
camera, label it and explain the remaining work. The optional Groq LLM is disabled by default; if it is
off, say the analysis is deterministic plus retrieved evidence.

## Advanced-build demo beats (insert into the scripts above)

Keep the simulated label and memory mode stated. Each beat is
optional if time is short; the runbook-effectiveness and
post-mortem learning moments are the two to protect.

**Webhook dedup + SLA/command (30s, opening).** [Show the webhook-
filed incident arriving on the Incident Command Centre, assignee set, SLA
clock running; send the same webhook again.] "Production is down
and every minute counts, so the alert files itself — API-key
authenticated, and deduplicated: that second delivery created no
second incident. It already has an owner and an SLA clock. A human
still decides the fix; the machine only does the filing."
[If live webhook is risky that day, show the recorded delivery and
say so. Never fake a live call.]

**Runbook effectiveness moment (30s, at diagnosis).** [Open the
runbook panel / Analytics effectiveness.] "ATHRIX remembers which
runbooks worked — and which only looked like they worked. This
runbook: verified successful twice, temporary once, and here are
the incidents behind those numbers. No magic score, no hidden
denominator. That is why the restart is in the warning box, not
the suggestion."

**Post-mortem learning moment (40s, after outcome).** [Generate
post-mortem from the incident record, edit one line, publish; show
retain reference or "queued" label; open the differently worded
follow-up incident.] "The post-mortem drafts itself from the
record — timeline, root cause, resolution steps, what failed — a
human edits and publishes it, and publishing retains the lesson
into Hindsight. Watch the next similar incident: it recalls that
lesson and warns us before we repeat the temporary fix. That is
learning from post-mortems, on screen, not in a slide."
[If Hindsight is unavailable: "The retain is queued in the outbox
and labelled queued — not yet learned. We would rather show you
that than fake it."]

**SHIELD / SELF-HEAL / FUTUREGUARD beat (45s).** [Open the Incident
Command Centre; point at SELF-HEAL health, then FUTUREGUARD WHAT
COULD BREAK NEXT?; open Intelligence Dependency Risk Map; open
Settings ATHRIX SHIELD.] "Hindsight remembers, SELF-HEAL repairs
recoverable faults — measured health: Healthy, Degraded, Recovering
or Unavailable, and only allowlisted recovery a human approves; we
do not claim one hundred percent uptime. FUTUREGUARD prepares us:
this is predicted, not confirmed — risk level, signals, historical
evidence, preventive action and a preparation checklist, with no
invented percentage. We acknowledge it, and later record whether it
actually happened, so even a false alarm teaches ATHRIX. The
Dependency Risk Map shows potential blast radius, not a guaranteed
cascade. And SHIELD shows security posture with suspicious kept
separate from confirmed — suspicious is not a breach, and no secret
value is ever on screen." [Only click Retry outbox / allowlisted
recovery / acknowledge / outcome live if the backend that day
supports it and the result is labelled; otherwise show the panels
and say the action is human-approved. Never fake a recovery, an
alert or a prediction.]

**Close line (advanced).** "Formal interface, local SQLite records
— schema version eight, forty-nine tables — Hindsight memory
server-side, pattern model advisory at ninety-eight point one nine
percent synthetic held-out across thirty-two categories, caveated,
and three hundred twenty-seven tests. We don't
remember incidents. We remember which fixes failed, which runbooks
worked, and what the post-mortem taught us."

### Phrase checklist for the presenter (full table: `../PDF_COMPLIANCE_AUDIT.md`)

| PDF phrase | Demo beat that proves it |
|---|---|
| remembers past incidents | Differently worded incident recalls INC-1001/INC-1002 with outcome labels |
| root causes | Diagnosis hypotheses vs engineer-confirmed root cause, cited |
| resolution steps | Actions timeline Suggested → Attempted → confirmed; post-mortem resolution section |
| which runbooks worked (and failed/temporary) | Runbook effectiveness moment above, counts + incident evidence |
| learns from post-mortems | Post-mortem learning moment above, lesson recalled on next incident |
| suggests faster fixes for similar issues | Suggested fix starts from prior verified fix; failed/temporary fix in Do-NOT (no invented MTTR %) |
| production-down speed/value (every minute counts) | Webhook dedup + Incident Command Centre SLA clock + assignment opening beat |
| SHIELD / SELF-HEAL / FUTUREGUARD | SHIELD suspicious vs confirmed (Settings); SELF-HEAL measured health + human-approved recovery; FUTUREGUARD WHAT COULD BREAK NEXT? predicted vs confirmed, no invented %; Dependency Risk Map potential blast radius |
