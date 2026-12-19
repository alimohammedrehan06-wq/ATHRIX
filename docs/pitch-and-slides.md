# Pitch and slides

> ATHRIX — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Pages: login/signup, overview, new incident, incident detail, Memory Centre/item, history, analytics, tools, settings, help. Optional Groq LLM layer disabled by default (deterministic local structuring is the core; validated LLM leads only if explicitly enabled, never facts); persistent local SQLite for structured records (no account needed locally); live Hindsight verification reported PASSED 2026-12-17 on Rehan's laptop (`../evidence/hindsight-live-2026-12-17.md`); no live Groq verification claimed; `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. Outcomes: Suggested → Attempted → engineer-confirmed Verified successful/Failed/Inconclusive. See `../HANDOFF_REPORT.md`.

Demo first; slides only if required. One idea per slide, big type, no invented market numbers, no wall of logos. A Markdown slide deck is below (one `---` per slide, usable in common Markdown slide tools). No .pptx/.pdf was forced: check tooling and export only if it renders cleanly, then proof every slide.

## 30-second pitch

"ATHRIX is an incident-response agent with Hindsight memory. Most tools remember that an outage happened. We remember which fixes were engineer-verified, which failed, and which only hid the problem — so when checkout hangs again, it doesn't just find the old incident, it warns you: do not restart the database, that lasted two hours last time, the real cause was a connection leak in Payments. It cites its evidence, learns from every outcome, warns before risky deploys, and when it has no history, it says so."

## 60-second pitch

"Every engineering team repeats outages, not because people are careless, but because the knowledge leaves with the last person on call. Tickets and postmortems exist, but at 3 a.m. nobody finds the one sentence that matters: we tried that, it failed.

ATHRIX retains the full incident story in Hindsight — symptoms, recent changes, fix attempted, outcome, recurrence, root cause — plus corrections when a belief turns out wrong. On a new incident it recalls incidents and deploys, reflects with citations, and returns a diagnosis with a red do-not-do box. Our guardrail code checks every recommendation against recorded outcomes, and a human approves every action.

We show the difference with memory on and off, both sides labelled, and with held-out simulated cases including novel ones where the correct answer is 'no relevant history.' Postmortem import is future work, not built yet. We don't remember incidents. We remember which fixes failed."

## Slide deck (Markdown)

---

# ATHRIX
### The incident agent that remembers which fixes failed
[Red Do-NOT box screenshot — real mode, simulated-data label visible]
ATHRIX · HackwithHyderabad 4.0

---

# The 3 a.m. problem
- It broke before. Someone fixed it — or thought they did.
- A different person is on call now.
- The knowledge exists. It is not there when the alert fires.

---

# The insight
## Outcomes and corrections, not documents
Suggested · Attempted · Verified successful · Failed · Inconclusive (raw temporary = Failed)
Search finds the old incident. Outcome memory stops the old mistake.

---

# Demo
[Live demo. Backup video local if the network fails — say so honestly.]

---

# How Hindsight is used
- **retain** — full incident stories + corrections, stable IDs, metadata
- **recall** — semantic + keyword + graph + temporal; ranking trusted
- **reflect** — answer with citations, shown in the UI
- One bank per organisation: Payments → Database causality survives

---

# Architecture and guardrails
Local SQLite structured records + auth + tenant isolation · FastAPI + static UI on a laptop · Hindsight memory, server-side only
- Memory Off = labelled generic runbook (optional LLM disabled by default; not this baseline)
- Failed-fix check · destructive-fix block · citation check · redaction
- Evidence threshold: no history means "no relevant history"
- Human approval always. Nothing auto-executes.

---

# Evaluation — simulated, labelled
[Table filled ONLY from the saved benchmark response (Tools page (deploy risk & benchmark) / GET /api/benchmark JSON), with mode + date + bank size]
Limitations on the slide: small bank, simulated stories, no production validation.

---

# Adoption
- Start with postmortems the team already has
- No production access needed
- Value shows on the next repeat incident

---

# Team and next
Dasari Sumith (Team Leader) · Mohammad Rehan Ali · G. Sree Satvik Reddy
Next: live verification → real postmortem import → pilot on repeated incidents
### We don't remember incidents. We remember which fixes failed.

---

## Speaker notes

- Slide 2: tell the night, not statistics. No downtime-cost figures unless verified, linked, and dated — simplest is to omit them.
- Slide 5: name retain/recall/reflect out loud; invisible Hindsight earns no credit.
- Slide 7: if results are mixed, show them and explain the fix. Suspicious perfection loses Q&A.
- Never promise first place, production impact, or a same-model ablation — this version does not have one; Memory Off is a labelled generic runbook.
- If asked about the stack: one SQLite file, one instance, demo-scale concurrency, manual backups (`architecture.md`, `comparison.md`). Say it before they find it; do not claim a live URL unless a persistent-disk deployment actually exists and was re-checked.
