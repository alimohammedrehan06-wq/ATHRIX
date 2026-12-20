# We built an agent that remembers which fixes failed

> ATHRIX — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Pages: login/signup, overview, new incident, incident detail, Memory Centre/item, history, analytics, tools, settings, help. Optional Groq LLM layer disabled by default (deterministic local structuring is the core; validated LLM leads only if explicitly enabled, never facts); persistent local SQLite for structured records (no account needed locally); live Hindsight verification reported PASSED 2026-12-17 on Rehan's laptop (see `../evidence/hindsight-live-2026-12-17.md`; not run in this workspace; no live Groq verification claimed); `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. Outcomes: Suggested → Attempted → engineer-confirmed Verified successful/Failed/Inconclusive. See `../HANDOFF_REPORT.md`.

*Draft for [PLATFORM]. By [AUTHOR — Dasari Sumith / Mohammad Rehan Ali / G. Sree Satvik Reddy], ATHRIX, HackwithHyderabad 4.0. Fill placeholders, insert only measured numbers, and check the official content guide when organisers share it — we did not have that link when drafting. Ready to personalise and publish once links/screenshots are final; do not publish a number or screenshot the final build does not support.*

Every engineering team knows this night. Something breaks at 3 a.m. The person on call fixes it, or thinks they did, and goes back to sleep. Three weeks later it breaks again. A different person is on call. They try the obvious fix — the same obvious fix that only hid the problem last time.

The knowledge existed. It was in a ticket, a chat thread, maybe a postmortem. It just was not there when the alert fired.

That is the problem we built ATHRIX for: an incident-response agent with Hindsight persistent memory, a formal classic interface, and guided symptom intake that structures service, symptoms, recent change and impact before memory is consulted. Our one insight is simple. **Do not just remember incidents. Remember which fixes worked, which failed, and which were only temporary.**

[SCREENSHOT: red Do-NOT box, simulated-data label visible]

## The moment we designed everything around

Checkout is hanging. Payments is timing out, the database connection pool is saturated. The obvious move is to restart the database.

ATHRIX says no. It remembers INC-1001, where that restart was temporary — the failure returned in two hours, because the restart only cleared leaked sessions. It remembers INC-1002, where the real cause was found: a connection leak in Payments, on failed checkout paths that never closed database connections. So the diagnosis comes with evidence cards, confidence with reasons, and a red box: **Do NOT do this.**

All of our demo data is simulated and labelled that way. We will keep saying that, because honesty is part of the product.

## How the memory works

We use one Hindsight bank per organisation, because the interesting memory is cross-service: a Payments leak can exhaust a Database pool.

- **Retain:** every incident is stored as a full story — symptoms, recent change, fix attempted, outcome, recurrence, root cause — with a stable document ID and metadata. Corrections are their own memories. When a belief turns out wrong, we record that too.
- **Recall:** a new incident queries the bank. Incident response needs semantic search for reworded symptoms, keyword search for exact error codes, graph links for service causality, and temporal search for recent changes. We trust Hindsight's ranking instead of gating it with our own keywords — an early version did that, and removing it taught us a lot.
- **Reflect:** the answer comes with citations, and we show them. An incident agent you cannot audit is one you should not trust.

On top of that sits our own deterministic code: recommendations are checked against recorded outcomes, destructive actions are blocked as routine first steps, secrets are redacted before storage, cited IDs must exist, and a human approves every action. Nothing auto-executes.

The stack is deliberately boring: **local SQLite** holds the structured records, auth and per-organisation tenant isolation in one file, with no account needed to run it; **FastAPI** serves the API plus the static UI on a laptop; **Hindsight** is called server-side only, so its key never reaches the browser. [ONLY IF TRUE AT PUBLISH TIME: It is also hosted at [LIVE URL] on a persistent-disk host.] One honest constraint: one SQLite file means one instance, demo-scale concurrency and manual backups — fine for a hackathon, not a production database. And our Memory Off comparison is a labelled generic runbook, not a same-model ablation — the optional LLM layer is disabled by default and was not used for this comparison, and we would rather say that plainly than dress the baseline up.

## The three behaviours we cared about

1. **Reactive, but specific.** A known failure gets a possible cause needing verification, evidence, and the fix to avoid.
2. **Honest when ignorant.** A novel incident gets "no relevant history", not a confident guess. That sentence took real work: an evidence threshold with scores shown, and tests to protect it.
3. **Proactive.** Before a risky deploy, you can ask ATHRIX what memory says. Warning before the outage beats explaining after it.

And after every incident, the outcome is retained live. Ask again, and the answer changes. That learning loop is the demo we rehearsed most.

## The day it stopped being a mock

On 17 December 2026, live Hindsight verification was reported passed
on Rehan's laptop, using synthetic data in a throwaway bank
(`recallops-verify-test-edc006b7`). Both synthetic Retains — one
verified experience and one failed experience — returned
`is_hindsight=True`. A differently worded Recall ranked the verified
experience first (score 0.85) and still surfaced the failed experience
third (score 0.5412), which is exactly the behaviour we wanted:
remember the fix that worked, and do not hide the one that did not.
Reflect cited the retained records (it took 8.43 seconds — memory is
not instant, and our demo leaves that wait visible). A fresh process
could still recall the records read-only, the app ran via `run.bat`
with no mock banner and status "Hindsight (configured)", and a fresh
organisation honestly got "no relevant history" instead of an invented
cause.

We are careful about what that proves. It was synthetic data in a
throwaway bank, reported from one laptop. It does not prove
production accuracy. It does prove the Retain → Recall → Reflect loop
works live, end to end, with outcome labels intact. Mock mode, when
we use it as an offline fallback, is still bannered TF-IDF and is not
Hindsight, and our simulated seed data stays labelled simulated.

## What we measured, and what we did not

We tested held-out simulated incidents that are not in the memory bank, with memory on and off, including novel cases. [INSERT TABLE/NUMBERS ONLY FROM the saved benchmark response (Tools page (deploy risk & benchmark) / GET /api/benchmark JSON), WITH MODE, DATE, BANK SIZE, AND BASELINE LABEL.]

Limitations, plainly: simulated stories, a small bank, cases written by the same team with wording discipline, a generic-runbook baseline, a single local SQLite file (schema v8, 49 tables; one instance, verified manual backups), and no production validation. Our pattern ML model is advisory only, at 98.19% accuracy on a separate synthetic held-out set with caveats in the repo — that is a synthetic number, not real-world accuracy, and it does not replace Hindsight memory. Test count: see `../IMPLEMENTATION_REPORT.md` for the final count. We are not claiming faster real-world recovery. The narrow claim is: [MEASURED CLAIM ONLY — delete if results do not support it].

[OPTIONAL TRUE STORY: what broke during the build, what the threshold/latency/extraction problem was, and how you fixed it. Specific beats grand.]

## What we would do next

Import a real team's postmortems — that is the adoption path anyway, no production access needed — then pilot with one team and measure repeated incidents. Per-service mental models and real alert import come after that, in that order.

We are ATHRIX: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Coding agents helped us build, as the hackathon allowed; Band AI desktop use: [GENUINE USE ONLY — delete this clause if there is nothing genuine to report yet]. Code: [GITHUB LINK]. Demo: [VIDEO LINK].

We don't remember incidents. We remember which fixes failed.
