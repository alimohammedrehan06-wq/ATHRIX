# Judge Q&A prep

> PROJECT-K — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Pages: login/signup, overview, new incident, incident detail, Memory Centre/item, history, analytics, tools, settings, help. Optional Groq LLM layer disabled by default (deterministic local structuring is the core; validated LLM leads only if explicitly enabled, never facts); persistent local SQLite for structured records (no account needed locally); no live Hindsight/Groq call from the app yet; `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. Outcomes: Suggested → Attempted → engineer-confirmed Verified successful/Failed/Inconclusive. See `../HANDOFF_REPORT.md`.

Two or three sentences each. Honest beats clever. Fill bracketed facts from this build only; if you do not know, say so and say how you would find out.

**"Isn't this just RAG over postmortems?"**
RAG retrieves documents. We retain outcomes and corrections, Hindsight can consolidate them, and the recommendation changes because a fix failed before. The On vs Off screen shows the decision difference, and the deploy check is proactive, which document search is not.

**"How do we know the demo isn't hard-coded?"**
Pick a scenario, or type symptoms yourselves. The demo organisation is seeded with 78 simulated stories, live wording differs from seed wording, evidence IDs and scores are shown, and the repo has no demo answers in it — please check.

**"What does Hindsight do that a vector database wouldn't?"**
Per its docs: semantic, keyword, graph, and temporal retrieval together, plus observations, directives, and reflect with citations. Incident work needs all four — reworded symptoms, exact error codes, service causality, recent changes. We would have built that badly in a hackathon.

**"Your data is simulated. Why believe it works?"**
You shouldn't believe it works in production yet. Simulated data gave us ground truth including failed fixes, which public log datasets don't have. Our claims today are only about these measured, labelled cases.

**"Is this live Hindsight or mock?"**
Answer with the truth on screen. Real mode: "Live Hindsight, bank [BANK ID], seeded and verified [WHEN]; mock mode is bannered and development only." If anything is mock or recorded, say so immediately. Never bluff this one.

**"What is the memory-off baseline?"**
A labelled generic runbook — honest, but weak. There is no same-LLM ablation. An optional Groq LLM layer exists in `recallops/llm.py` but is disabled by default (only `LLM_MODE=groq` plus a server-side key enables it), was not live-tested, and is not the Memory Off baseline; the core summary is deterministic local structuring. Never say "same model, only memory differs" for this build.

**"What if memory is wrong or stale?"**
Corrections are first-class memories, newer outcome evidence beats older claims, confidence drops with contradictions, and a human approves every action. INC-1001 to INC-1002 is exactly a stale belief being corrected.

**"What if it recommends something dangerous?"**
Our guardrail code blocks destructive first steps and checks recommendations against failed fixes; secrets are redacted; logs are untrusted input. Nothing auto-executes.

**"Why not auto-fix incidents?"**
Trust comes first: recommend, warn, explain, record the outcome. Auto-remediation without that memory and audit trail is how an outage becomes a bigger outage.

**"How does this scale?"**
The memory layer is Hindsight; structured app data is one local SQLite file. We have tested at 78 seeded stories locally [UPDATE with the real Hindsight numbers once live]; beyond that is engineering we have not done yet. The honest near-term ceiling is one SQLite file / one instance and demo-scale concurrency — a product would move structured records to a managed database (`comparison.md`), which is not implemented today.

**"What was hardest?"**
Pick a true story: the evidence threshold, reflect latency, extraction quality, or making the novel case say no. Specific and true beats grand.

**"What would you build next?"**
Real postmortem/alert import, per-service mental models if verified in the API, and a pilot with one team measuring repeated-incident rate. In that order.

**"Did AI write your code? What about Band AI?"**
Truthfully: coding agents were used, as allowed by the official doc; Band AI desktop use is documented in `band-ai-note.md` [fill in genuine use]. Then explain any file they point at. If you cannot explain it, you do not own it yet — fix that before demo day.

**"Why would a company pay for this?"**
Repeated outages and slow on-call handover cost time and burnout. This starts with postmortems they already have, no production access, and proves value on the next repeat incident. No invented market numbers.

**"What are your benchmark limitations?"**
Simulated stories, small bank, authors wrote seeds and cases with wording discipline, no production validation, baseline as labelled. The claim is narrow: [ONLY THE MEASURED CLAIM FROM the saved benchmark response (Tools page (deploy risk & benchmark) / GET /api/benchmark JSON)].

**"What if Hindsight is down during a real incident?"**
The app errors honestly and shows no fake answer; the team falls back to normal runbooks. An incident tool must degrade loudly, not hallucinate quietly. On demo day the fallbacks are bannered mock-memory mode (labelled NOT Hindsight) and the recorded run — each labelled as what it is.

**"Why SQLite / FastAPI? Why not a hosted database?"**
The hackathon is about Hindsight memory, so we kept everything else boring. Local SQLite holds structured records, auth and tenant isolation — every query is scoped to the signed-in user's organisation, passwords are pbkdf2 hashes, session tokens are stored hashed, and records survive a restart with no account and no dashboard. FastAPI runs the tested Python agent — evidence thresholds, guardrails, redaction, the Hindsight client — plus the static UI, on a laptop. Hindsight is called server-side only, so its key never reaches the browser. The honest catch: one file, one instance, demo-scale concurrency, manual backups, and hosting would need a persistent disk (`deployment.md`); no Postgres support is implemented. For a hackathon demo that trade is worth it; for a product we would move structured records to a managed database (`comparison.md`).

## Practice drill

Every member answers, without notes: what do retain/recall/reflect do here, where is the guardrail code, what is simulated, what is mock, and what is the baseline? Rehearse once with outsiders asking hard questions.

## PDF jury questions (Hindsight-focused plan, Section 6)

**"What makes this an agent that learns?"**
The designed loop is persistent Retain, contextual Recall and cross-incident
Reflect over engineer-confirmed outcomes — not chat history or a
single-session prompt. Be exact about today's proof: the operations are
implemented and fake-client/locally tested; live
Hindsight proof requires the app key and the checks in `../START_HERE.md`.
Do not claim live learning you cannot show.

**"Why Hindsight?"**
A dedicated persistent experience-memory layer, called server-side with a
per-organisation bank, so prior incident experience can be retrieved and
reflected on across sessions. Local SQLite holds structured application
records; that is not semantic experience memory.

**"How do you prevent hallucinations?"**
Evidence labels, source-linked memories, score components, explicit
uncertainty (`why_relevant` / `missing_evidence`), five distinct outcome
states, human confirmation, `auto_execute: false`, and honest
`memory_unavailable` with no fake fallback. The optional LLM, if enabled,
sees only redacted retrieved evidence and its whole output is discarded if
it cites an incident that was not retrieved.

**"How is this different from a vector search or database?"**
Precise, unverified-aware answer: in this implementation we coded
Hindsight Retain/Recall/Reflect via `hindsight-client==1.3.2`, per-org
banks, stable `document_id` upserts, metadata/tags, provider-ranked recall
mapped back to structured records, and reflect with `include_facts`.
Hindsight's own docs describe further retrieval/consolidation capabilities,
but we have not live-tested ranking quality, observation consolidation,
tag filtering, mission/disposition behaviour or thresholds, so we do not
claim those as integrated or measured. A plain database gives us records
and audit; it does not by itself provide the coded experience-memory
operations. Our local mock is TF-IDF and is NOT Hindsight.

**"What if a recalled fix is wrong?"**
It is shown as "Possible lead, not proof", with its outcome label and
missing evidence. The engineer checks current evidence and records the
confirmed outcome, including Failed or Inconclusive.

**"Does it learn from failures?"**
Failed and inconclusive confirmed attempts are retained with their status
(coded; local/fake tested) so they are not treated as successful fixes.
Suggested/Attempted are never retained.

**"What is the limitation?"**
No live Hindsight/Groq verification yet (no app key; no deployment),
simulated small data, retrieval thresholds untuned live, a looser mock
paraphrase stayed below threshold, one SQLite file / one instance with
manual backups, redactor is a starter, no
browser screenshot/keyboard/screen-reader pass yet, and evaluation is a
caveated simulated benchmark — not production impact.
