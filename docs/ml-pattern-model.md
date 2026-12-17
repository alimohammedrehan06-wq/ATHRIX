# Pattern ML model — trained on patterns, not the seed data

## What it is

A lightweight, standard-library-only **multinomial Naive Bayes** classifier
(`recallops/pattern_ml.py`, log-space, Laplace smoothing) over token
unigrams + bigrams + signal features (error codes, normalised service
words). It predicts a failure-pattern category for an incident, with a
temperature-scaled confidence, top-3 candidates, supporting signals, a
temporary-fix risk estimate, and an out-of-distribution (OOD) rejection
state for text unlike the training patterns.

It is an **advisory signal only**. It does not replace Hindsight memory
(Retain / Recall / Reflect), never auto-executes anything, and the
engineer always decides.

## Data separation (the important part)

- **Training:** 1,200 synthetic examples (10 categories × 120) generated
  from pattern templates with varied wording, services and values.
- **Evaluation:** 400 held-out synthetic examples (10 × 40) generated
  from **different templates**, plus 60 novel/OOD examples.
- **Neither set reuses** the 78 seed stories or the 26 benchmark cases.
  This is checked, not asserted: normalised-token Jaccard leakage is
  measured between train/eval and train/(seed+benchmark), stored in the
  `ml_evaluations` table, and asserted in tests.

## Honest metrics (synthetic held-out set)

| Measure | Result |
|---|---|
| Accuracy | 0.95 (380/400) |
| Top-3 accuracy | 1.00 |
| OOD rejection | 1.00 (60/60 novel examples rejected) |
| Max train/eval similarity | 0.2941 (threshold 0.5, no exact matches) |
| Max train/(seed+benchmark) similarity | measured at train time, stored in DB, asserted ≤ 0.5 in tests |

Caveat: these numbers describe a synthetic held-out set from separate
templates. They are **not** a measure of real-world incident accuracy;
real incident text is messier and categories overlap. Main confusion:
dependency outage vs network/DNS/TLS, and some bad-deploy examples
rejected as OOD.

## Persistence and retraining

Model artifact, metadata and evaluation are persisted in SQLite
(`ml_models`, `ml_evaluations`); every incident analysis records its
prediction in `ml_predictions` for audit. Retrain deterministically with:

```bash
python scripts/retrain_pattern_model.py
```

API: `GET /api/ml/model` (metadata + metrics), `POST /api/ml/predict`
(advisory prediction). Incident analysis responses include
`analysis.ml_pattern`.
