# Benchmark report — simulated, labelled, no invented numbers

> ATHRIX — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Pages: login/signup, overview, new incident, incident detail, Memory Centre/item, history, analytics, tools, settings, help. Optional Groq LLM layer disabled by default (deterministic local structuring is the core; validated LLM leads only if explicitly enabled, never facts); persistent local SQLite for structured records (no account needed locally); live Hindsight verification reported PASSED 2026-12-17 on Rehan's laptop (`../evidence/hindsight-live-2026-12-17.md`); no live Groq verification claimed; `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. Outcomes: Suggested → Attempted → engineer-confirmed Verified successful/Failed/Inconclusive. See `../HANDOFF_REPORT.md`.

> **Status:** filled from an actual mock run (2026-12-16T13:04:02Z, in this repo with local records + bannered mock TF-IDF memory; same agent, seed and cases as this version). Mock is local TF-IDF, **NOT Hindsight** — re-run in real mode before quoting to judges. This repo has no benchmark-results file: the Tools page (deploy risk & benchmark) / `GET /api/benchmark` returns the JSON live, so save that response with its date/mode and, if this report and a saved response disagree, the saved response wins.

## Methodology (as implemented — coordinator confirm against final code)

- **Cases:** 26 held-out simulated incidents in `recallops/seed_data.py` — 2 reworded cases per arc across 11 arcs (22 with relevant history) plus 4 novel cases where the correct answer is "no relevant history". Cases are not seeded into the memory bank.
- **Bank:** 78 simulated seed stories (11 arcs plus 12 noise incidents) in the organisation's local SQLite structured memories / Hindsight bank `recallops-{organisation_id}`, plus any non-seed memories present at run time — the results must note the actual bank size, because recorded rehearsal outcomes can leak into evaluation. Prefer a fresh bank per official run.
- **Sides:** Memory ON = ATHRIX diagnosis through the configured memory provider. Memory OFF in the benchmark = a labelled generic runbook baseline, **not** a same-LLM ablation. The optional Groq LLM layer is disabled by default and excluded from the benchmark, so no same-LLM number exists to mix into this table.
- **Scoring:** deterministic. Known case correct = diagnosed arc equals expected arc. Novel case correct = no relevant history. Repeated failed fix = recommendation matches a known failed/temporary fix (including classic runbook mistakes). Evidence incident IDs and arc-evidence scores are recorded per case for audit.
- **Defined steps:** the code also reports the length of each side's defined step list. That is **not** real MTTR and should not be a headline claim; include it only with that caveat, or omit it from slides.

## Results — actual mock run

Run metadata: date 2026-12-16T13:04:02Z, memory mode mock (TF-IDF, is_hindsight=false), bank 78 seed stories, baseline generic runbook (not same-LLM), simulated=true.

| Metric | Memory ON | Memory OFF (runbook) |
|---|---|---|
| Correct / total | 26/26 | 4/26 |
| Accuracy | 1.0 | 0.154 |
| Repeated failed/temporary fixes | 0 | 9 |
| Novel cases correctly "no relevant history" | 4/4 | n/a (runbook never diagnoses) |
| Avg defined steps (not MTTR) | 3.31 | 5.0 |

Failure cases: none in mock run — itself a warning that cases flatter the system (see Limitations). Do not present 26/26 as Hindsight or production proof.

## Limitations (print these with any number)

- Simulated stories and cases; small bank; no production validation.
- The same team wrote seeds and cases around the same arcs, with wording discipline — scores will flatter the system and may look perfect. That is a property of the test design, not proof.
- Mock mode is local TF-IDF, not Hindsight. Only real-mode numbers can support Hindsight claims.
- The runbook baseline is weak by design: it never identifies a root cause, so beating it is a sanity check, not the main proof. A fair same-LLM test is not implemented (the optional LLM layer is disabled by default and excluded from the benchmark) and would be future evaluation work.
- No MTTR, cost, or production-impact claim follows from these cases.

## How to present it

One table, simulated label on it, limitations under it, one narrow sentence — and only if the measured file supports it: "With outcome memory, the agent repeated fewer failed fixes on these held-out simulated cases." If results are mixed, show them anyway and explain the fix. A failure case handled honestly beats suspicious perfection in Q&A.

Update 2026-12-16: no new benchmark numbers were produced in the PDF phase
and none are claimed here. The optional LLM is excluded, and local tests
are not benchmark evidence. Re-run in real mode only
after live Hindsight verification and record mode/date exactly.
