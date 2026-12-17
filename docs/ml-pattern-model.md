# Pattern ML model — trained on patterns, not the seed data

## What it is

A lightweight, standard-library-only **multinomial Naive Bayes** classifier
(`recallops/pattern_ml.py`, model `pattern-ml-2.0.0`, log-space, Laplace
smoothing) over token unigrams + bigrams + character trigrams + signal
features (error codes, normalised service words). It predicts a
failure-pattern category for an incident, with a temperature-scaled
confidence, top-3 candidates, supporting signals, a temporary-fix risk
estimate, and an out-of-distribution (OOD) rejection state for text unlike
the training patterns.

It is an **advisory signal only** (`advisory_only: true`,
`auto_execute: false` on every prediction). It does not replace Hindsight
memory (Retain / Recall / Reflect), never auto-executes anything, and the
engineer always decides.

**It cannot resolve ANY problem.** It recognises 32 known failure patterns.
A genuinely novel incident should come back as OOD / no relevant pattern
history, be handled by a human, and then be retained so the memory learns
it. That honest "we have not seen this" is a feature, not a gap to paper
over with a forced guess.

## Taxonomy (Phase 2: 10 → 32 categories)

The original ten slugs are unchanged (stored predictions reference them):
database connection exhaustion, dependency / third-party API outage, bad
deploy or config, cache stampede, queue backlog, auth/session token
failure, disk/storage exhaustion, network/DNS/TLS-certificate, memory
leak/OOM, rate-limit throttling.

Phase 2 added 22: CPU saturation; database locking/deadlock, migration
failure, replication lag, slow query/missing index; feature-flag rollout;
payment processing; email/notification delivery; search index failure;
file upload/object storage; concurrency/race condition; timezone/clock
skew; data corruption/integrity; permission/authorization; scaling/
autoscaling; container/orchestration; CDN/edge; WebSocket/realtime;
background job/scheduler; config/secrets; stale cache/invalidation;
webhook delivery.

Boundaries worth knowing: auth token = identity/token invalid, permission
= authenticated but not allowed, config/secrets = the service's own
credentials/settings wrong. Cache stampede = expiry herd, stale cache =
invalidation did not propagate, CDN = the edge network itself. Queue
backlog = consumers behind, scheduler = scheduled work missed/duplicated.
Network/DNS/TLS stays one category on purpose: those failures present
alike ("cannot reach / cannot trust the peer") and splitting them hurt
more than it helped at this data scale.

## Data separation (the important part)

- **Training:** 6,400 synthetic examples (32 categories × 200) generated
  from pattern templates with varied wording, services and values,
  including plain-language employee reports ("staff cant stay signed in"),
  abbreviations/typos ("db conn pool exausted"), and log-like signals
  (`CrashLoopBackOff`, `SQLSTATE 53300`, `HTTP 429`).
- **Evaluation:** 1,600 held-out synthetic examples (32 × 50) generated
  from **different templates** (different frames, symptom phrasing,
  services, contexts), plus 240 novel/OOD examples (everyday domains,
  near-miss words like a bakery queue, and novel non-taxonomy problems
  like a jammed office printer).
- **Neither set reuses** the 78 seed stories, the 26 benchmark cases, or
  the live scenarios. This is checked, not asserted: normalised-token
  Jaccard leakage is measured exactly (bitset all-pairs, not sampled)
  between train/eval and against seed+benchmark+scenarios, stored in the
  `ml_evaluations` table, and asserted in tests.
- Eval wording was **not** used to tune training templates. Where metrics
  dropped versus the old narrow model, that is reported as-is below.

## Before / after (synthetic held-out sets)

| Measure | Phase 1 (1.1.0) | Phase 2 (2.0.0) |
|---|---|---|
| Categories | 10 | 32 |
| Train / eval / OOD | 1,200 / 400 / 60 | 6,400 / 1,600 / 240 |
| Accuracy | 0.985 (394/400) | 0.9819 (1,571/1,600) |
| Top-3 accuracy | 1.00 | 0.9962 |
| Macro F1 | not reported | 0.9829 |
| OOD rejection | 1.00 (60/60) | 1.00 (240/240) |
| Temporary-fix risk accuracy | 0.8725 | 0.9381 (synthetic labels) |
| Max train/eval similarity | 0.2927 | 0.3429 (threshold 0.5, no exact matches) |
| Max train/(seed+benchmark+scenarios) similarity | ≤ 0.5 asserted | 0.2821 (eval/external 0.2432) |
| Calibration (top-label ECE) | not reported | 0.1444 — under-confident, see caveat |
| Vocabulary | 2,105 features | 9,115 features |

The two accuracy numbers are **not directly comparable**: Phase 2 is a
harder task (3.2× the categories, plainer/messier phrasing, 4× the eval
set). Holding ~98% synthetic accuracy while tripling coverage is the
result; the small drop from 98.5% is the honest cost of breadth.

Weakest Phase-2 categories (recall): email/notification delivery 0.82
(some confused with data corruption — "garbled/blank message" wording
overlaps), queue backlog 0.86, file upload/storage 0.90, auth token 0.96,
CDN/edge 0.96. Per-category precision/recall/F1 for all 32, confusion
pairs, and calibration bins are in the evaluation metrics
(`GET /api/ml/model`, CLI below).

## Model changes in Phase 2 (and why)

- **Character trigrams** (weight 0.10) so misspellings/abbreviations share
  evidence with the correct word; abbreviation folding (`db`→database,
  `k8s`→kubernetes, `msgs`→messages) and a stemming fix
  (queue/queued, cache/cached now align).
- **OOD posterior floor 0.30 → 0.15**: the old floor was set for a 10-way
  taxonomy; with 32 categories the same evidence dilutes across more
  candidates. 0.15 is still ~5× the 1/32 uniform rate, and the OOD set is
  still fully rejected. Vocabulary-novelty gate unchanged.
- **Calibration reporting**: confidence bins + expected calibration error
  are now measured. The model is *under*-confident on this synthetic set
  (e.g. mean confidence 0.51 in the 0.4–0.6 bin where accuracy is 0.95) —
  the safe direction for an advisory signal. Temperature stays fixed at
  6.0, not fitted; treat confidence as a ranking signal, not a probability.
- **Exact leakage check, faster**: bitset parallel-counter all-pairs
  Jaccard (verified against brute force in tests), plus an inverted-index
  NB scorer. Training + evaluation + leakage takes ~5 s in pure Python.

## Honest caveats

These numbers describe a synthetic held-out set from separate templates.
They are **not** a measure of real-world incident accuracy; real incident
text is messier, categories overlap (a payment failure can also be a
dependency outage), and the templates and synonym/signal lexicon were
co-designed in one file, so this is not a blind held-out estimate.
Temporary-fix risk labels are synthetic assumptions in the fix templates,
not observed fix outcomes. The right real-world test is retained incident
history accumulating over time — which is exactly what the Hindsight
memory side is for.

## Seed arcs: deliberately not expanded in Phase 2

The 78 simulated seed stories (11 arcs × 6 + 12 noise) were left as-is.
The count is hard-coded in the frontend, the benchmark is designed as
2 cases per arc + 4 novel, and the novel live scenario (TLS certificate)
must stay genuinely history-free; adding arcs would desync the UI/demo
and risk the benchmark's novel cases matching new arcs. Broader variety
was added where it is safe — the ML taxonomy above — instead. Seed
expansion should be its own change with UI, benchmark, and docs updated
together.

## Persistence and retraining

Model artifact, metadata and evaluation are persisted in SQLite
(`ml_models`, `ml_evaluations`); every incident analysis records its
prediction in `ml_predictions` for audit. A version bump
(`pattern-ml-2.0.0`) makes the app retrain and replace the stored artifact
on next use; old-version artifacts are rejected, not silently loaded.
Retrain deterministically with:

```bash
python scripts/retrain_pattern_model.py
python -m recallops.pattern_ml   # metrics JSON, no DB write
```

API: `GET /api/ml/model` (metadata + metrics), `POST /api/ml/predict`
(advisory prediction). Incident analysis responses include
`analysis.ml_pattern`.
