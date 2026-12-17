# Social posts — variants per member

> PROJECT-K — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Pages: login/signup, overview, new incident, incident detail, Memory Centre/item, history, analytics, tools, settings, help. Optional Groq LLM layer disabled by default (deterministic local structuring is the core; validated LLM leads only if explicitly enabled, never facts); persistent local SQLite for structured records (no account needed locally); live Hindsight verification reported PASSED 2026-12-17 on Rehan's laptop (see `../evidence/hindsight-live-2026-12-17.md`; not run in this workspace; no live Groq verification claimed); `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. Outcomes: Suggested → Attempted → engineer-confirmed Verified successful/Failed/Inconclusive. See `../HANDOFF_REPORT.md`.

Post after the recorded demo works, not before. Live Hindsight verification was reported PASSED 2026-12-17 on Rehan's laptop (synthetic data, throwaway bank `recallops-verify-test-edc006b7`, Recall verified rank 1 score 0.85 / failed rank 3 score 0.5412, Reflect cited records, fresh-process persistence passed; `../evidence/hindsight-live-2026-12-17.md`) — you may say that, exactly that way; do not upgrade it to production claims. Stack claims must match reality at post time: local SQLite (structured records/auth/tenant isolation) + FastAPI/static UI on a laptop + Hindsight server-side only; only link a live URL once a persistent-disk deployment actually exists; Memory Off is a labelled generic runbook (optional LLM disabled by default; not this baseline). Each member: one specific thing you built or learned, one screenshot (real mode, simulated label visible, no keys), no hype you cannot back up, no invented numbers. Check the official content guide/hashtags/handles when organisers share them — do not invent official tags. Placeholders: [NAME], [ROLE], PROJECT-K, [GITHUB], [VIDEO], [ARTICLE], [HANDLES/HASHTAGS IF OFFICIAL].

## LinkedIn — team / lead variant

We built an agent that remembers which fixes failed.

At HackwithHyderabad 4.0, PROJECT-K built PROJECT-K: an incident-response agent with Hindsight persistent memory. Most tools remember that an outage happened. Ours remembers outcomes — verified successful, failed (including raw temporary), or inconclusive — with suggested/attempted never retained.

So when checkout hangs again, it does not just find the old incident. It warns you: do not restart the database, that lasted two hours last time; the real cause was a connection leak in Payments. Evidence cited, human approval always, and when it has no history, it says so instead of guessing.

On 17 Dec, live Hindsight verification passed on our laptop with synthetic data: the verified fix ranked first in Recall, the failed fix still surfaced, and Reflect cited its records. Guided symptom intake structures the incident first; an engineer confirms every outcome before it is retained.

Demo data is simulated and labelled. Code: [GITHUB] · Video: [VIDEO]
[SCREENSHOT: red Do-NOT box, simulated label visible, no mock banner] [HANDLES/HASHTAGS IF OFFICIAL]

## LinkedIn — builder variant (one per member, personalise the middle)

I'm [NAME], and on PROJECT-K I worked on [ROLE: memory/agent, FastAPI/SQLite backend, UI/demo, evaluation/content].

The part I'm proudest of: [ONE TRUE SPECIFIC THING — e.g. removing our keyword gate so semantic recall could work, the evidence threshold that makes novel incidents honest, the guardrail that moves failed fixes into the red box, the benchmark's novel cases, SQLite restart persistence with tenant isolation and idempotent outcomes]. What I learned: [ONE TRUE SENTENCE].

PROJECT-K remembers which fixes failed, using Hindsight memory. Simulated demo data, labelled. [GITHUB] [VIDEO] [HANDLES/HASHTAGS IF OFFICIAL]

## LinkedIn — honesty/lessons variant

The hardest sentence in our hackathon project was "No relevant history found."

Making an AI sound confident is easy. Making PROJECT-K admit it has no memory of an incident — with an evidence threshold, scores shown, and tests — took real work. In an outage, a confident wrong answer is worse than no answer.

PROJECT-K · HackwithHyderabad 4.0 · [ARTICLE] [HANDLES/HASHTAGS IF OFFICIAL]

## X — short variants (check length before posting)

1. We don't remember incidents. We remember which fixes failed. PROJECT-K, our Hindsight-memory incident agent for HackwithHyderabad 4.0: [VIDEO] (simulated demo data) [HANDLES/HASHTAGS IF OFFICIAL]
2. "Do not restart the database. You tried that in INC-1001. It lasted two hours." Outcome memory > document search. [GITHUB] [HANDLES/HASHTAGS IF OFFICIAL]
3. Hardest feature we built: an agent that says "no relevant history" instead of inventing a root cause. [VIDEO] [HANDLES/HASHTAGS IF OFFICIAL]
4. I built [SPECIFIC PART] on PROJECT-K with PROJECT-K. Learned: [ONE TRUE LINE]. [GITHUB] [HANDLES/HASHTAGS IF OFFICIAL]

## Per-member video script (60–90 seconds)

"I'm [NAME] from PROJECT-K. PROJECT-K is an incident agent that remembers which fixes failed. My part was [ROLE]. [Show it working for 30 seconds; narrate what is on screen — guided symptom intake, evidence, warning, or outcome confirmation.] The tricky bit was [TRUE PROBLEM AND FIX]. Data here is simulated and labelled. Links are in the description."

Phone camera is fine; clear audio matters more. Captions on. The
ready-to-record 50-second team social cut is in `demo-scripts.md`
("RECORD NOW — shorter social video script"); each member can record
that cut plus one sentence about their own part, if the content guide
allows it.

## Do not post

First-place predictions, production-impact claims, market statistics, the pattern-ML 98.19% synthetic held-out figure without its synthetic caveat, a test count other than "226 tests", mock TF-IDF described as Hindsight, a SQLite restart described as Hindsight persistence, a live URL that does not exist yet, a same-model ablation this version does not have, benchmark numbers not in the saved benchmark response (Tools page (deploy risk & benchmark) / GET /api/benchmark JSON), screenshots with keys or private tabs, or official-looking hashtags/handles you have not confirmed.
