# Suitable open-source repositories — evaluated for PROJECT-K

> PROJECT-K — AI-Powered Self-Learning Incident Intelligence Agent
> (RecallOps). Stack today: FastAPI + local SQLite + static JS, Hindsight
> memory, stdlib Naive Bayes pattern ML, guided symptom intake.
> `requirements.txt` is deliberately tiny (FastAPI/uvicorn/pydantic/
> starlette/python-dotenv/hindsight-client) and `run.bat` must keep
> working on a Windows laptop with no build step.

## How this list was verified

Every repository below was checked read-only on **2026-12-17** through
the GitHub connector (`search_repositories` for existence, exact URL,
stars and last-updated timestamp; `get_file_contents` on the licence
file for the licence wording). Nothing was starred, forked, cloned or
created. Stars are a snapshot on that date, and "updated" is GitHub's
repository `updated_at`, which moves for reasons other than commits —
treat both as a rough maintenance signal, not proof. Licence names are
taken from the licence file actually read, not from memory; where no
licence file exists, that is stated plainly.

**Integration rule applied:** only genuinely suitable,
licence-compatible, low-risk, lightweight additions; prefer stdlib;
nothing heavy or brittle that could break `run.bat` or the demo; no
copied code or text without attribution.

## Integrated now

**No new code dependency was integrated.** Honestly: every code-level
candidate either adds a compiled/native or model-download dependency,
needs an external account/service, duplicates what Hindsight already
does, or needs a design decision first (e.g. which organisation a
webhook belongs to, and how its secret is stored). Adding any of them
the day before demo rehearsal would risk the one-command local run for
no judged requirement. What *is* integrated now is reference-level:

1. **This curated page** — the shortlist, licences and next steps, so
   the team can answer "what would you add next, and why not X?"
2. **PagerDuty incident-response docs as a runbook-structure
   reference** (Apache-2.0, link only below; adapt structure with
   attribution, do not paste text wholesale).
3. **A concrete, stdlib-only webhook design** (see "Monitoring
   webhooks" below) — Grafana/Alertmanager/Sentry all POST JSON, so
   PROJECT-K needs no vendor SDK to receive alerts later; it needs an
   authenticated endpoint design, which is a deliberate next step, not
   a dependency.

Everything else is **defer** (good fit, wrong moment or needs a spike)
or **reject for this build** (licence, weight, or duplication), with
the reason in the table.

## 1. Incident / postmortem datasets and patterns

| Repository | Licence (verified) | Signal 2026-12-17 | What it would add · cost/risk | Verdict |
|---|---|---|---|---|
| [danluu/post-mortems](https://github.com/danluu/post-mortems) | **No licence file** — repo root contains only `README.md`, `.gitignore`, `.github/` | 12,836 stars, updated 2026-12-17 | A large curated collection of real postmortems; excellent reading for realistic incident patterns and seed-story realism. With no licence granted, the text must **not** be copied into seed data, docs or training examples. | **Reference only** — link/read; never copy content |
| [logpai/loghub](https://github.com/logpai/loghub) | Custom dataset licence: "freely available for research or academic work", conditional on referring to the repo URL and citing the papers | 2,945 stars, updated 2026-12-17 | Real system-log datasets (HDFS, Apache, etc.) for offline log-parsing/anomaly evaluation. Not a runtime dependency; redistributing the datasets inside this repo would breach the spirit/conditions — download separately, cite. | **Defer** — offline evaluation only, with citation; do not vendor |
| [PagerDuty/incident-response-docs](https://github.com/PagerDuty/incident-response-docs) | Apache-2.0 (`LICENSE`, © 2016 PagerDuty, Inc.) | 1,054 stars, updated 2026-11-19 | Battle-tested incident-response process/runbook structure to shape guided intake questions and outcome states. Docs, not code — zero runtime risk. | **Integrate now (reference)** — adapt structure with attribution |

## 2. Log parsing and anomaly / error classification

| Repository | Licence (verified) | Signal 2026-12-17 | What it would add · cost/risk | Verdict |
|---|---|---|---|---|
| [logpai/Drain3](https://github.com/logpai/Drain3) | MIT (`LICENSE.txt`, IBM + Drain3 contributors) | 920 stars, updated 2026-12-17 | Streaming log-template mining: turn pasted raw logs into templates ("connection to `<*>` timed out") before pattern ML / recall. Small Python library; verified `pyproject.toml` deps are `jsonpickle` + `cachetools` (redis/kafka optional). Still two new pinned deps + persistence-state design (where templates live per org) to test on Windows. | **Defer — first code candidate after the demo.** Spike: pin, template a pasted log in intake, keep advisory-only |
| [logpai/logparser](https://github.com/logpai/logparser) | Per-parser licences in `LICENSE.md` (e.g. Drain, AEL, IPLoM, LFA, LKE: Apache-2.0) — check each parser before use | 2,002 stars, updated 2026-12-17 | Research toolkit of many log parsers; useful to *compare* Drain against alternatives offline. Heavier and more research-grade than Drain3; mixed per-component licensing needs care. | **Defer** — offline comparison only; Drain3 is the product-shaped option |
| [scikit-learn/scikit-learn](https://github.com/scikit-learn/scikit-learn) | BSD-3-Clause (`COPYING`) | 68,557 stars, updated 2026-12-17 | Proper ML (TF-IDF, calibrated classifiers, metrics) to replace/benchmark the stdlib Naive Bayes. Pulls numpy/scipy compiled wheels — a big jump from the current zero-ML-dependency install, and the parallel pattern-ML work must not be destabilised now. | **Defer** — benchmark offline against the stdlib model first; adopt only if it clearly wins |
| [yzhao062/pyod](https://github.com/yzhao062/pyod) | BSD-2-Clause (`LICENSE`) | 10,129 stars, updated 2026-12-17 | 60+ anomaly detectors for metric/log-volume series. PROJECT-K has no time-series ingestion today, so there is nothing real to detect anomalies *in* yet; also a heavy scientific stack. | **Reject for this build** — revisit only if metric ingestion exists |

## 3. Runbooks, alert management and error tracking (whole platforms)

These are platforms PROJECT-K would integrate *with* or learn from —
not libraries to embed. Running any of them beside the demo adds a
second service, database and login for judges to trip over.

| Repository | Licence (verified) | Signal 2026-12-17 | What it would add · cost/risk | Verdict |
|---|---|---|---|---|
| [keephq/keep](https://github.com/keephq/keep) | MIT outside `ee/`; `ee/` under its own licence (`LICENSE` states both) | 12,633 stars, updated 2026-12-17 | Open-source AIOps/alert-management platform — the closest "competitor/reference" for alert deduplication and workflow ideas. A full platform; embedding it would swallow PROJECT-K. | **Defer** — study alert-dedup/workflow design; do not embed |
| [getsentry/sentry](https://github.com/getsentry/sentry) | **FSL-1.1-Apache-2.0** (Functional Source License, `LICENSE.md`) — source-available, *not* a permissive open-source licence | 46,004 stars, updated 2026-12-17 | The error-tracking platform itself. Self-hosting is heavy, and the licence restricts competing use — do not copy code. PROJECT-K should *receive* Sentry webhooks (below), not become Sentry. | **Reject** as code/platform; integrate via webhook instead |
| [getsentry/sentry-python](https://github.com/getsentry/sentry-python) | MIT (`LICENSE`, Functional Software, Inc. dba Sentry) | 2,226 stars, updated 2026-12-15 | Official SDK to report PROJECT-K's *own* crashes to a Sentry account. Lightweight and licence-clean, but needs an account/DSN, sends error data off-laptop (privacy/redaction review), and adds nothing judges asked for. | **Defer** — optional post-demo ops choice, off by default like Groq |
| [errbit/errbit](https://github.com/errbit/errbit) | MIT-style permission notice (`LICENSE`, © 2010–2026 Errbit Team) | 4,267 stars, updated 2026-12-16 | Self-hosted, Airbrake-compatible error catcher (Ruby). A second stack/service to run; PROJECT-K is an incident-memory agent, not an error catcher. | **Reject for this build** |
| [louislam/uptime-kuma](https://github.com/louislam/uptime-kuma) | MIT (`LICENSE`) | 95,651 stars, updated 2026-12-17 | Self-hosted uptime monitoring; could *generate* demo alerts that PROJECT-K ingests via webhook. Another service to install/demo; synthetic fixture incidents already cover the demo. | **Defer** — possible demo alert source later, never a dependency |

*Checked and excluded:* `GlitchTip/GlitchTip` on GitHub is only a
readme-config repo (3 stars, updated 2026-08-02), not the product
codebase, so no licence/fit claim is made for it here.

## 4. Monitoring webhooks (Sentry / Grafana / Prometheus)

No repository needs to be adopted for this — it is an endpoint
PROJECT-K should build itself with stdlib/FastAPI, because all three
senders POST JSON:

- **Grafana** ([grafana/grafana](https://github.com/grafana/grafana),
  **AGPL-3.0** `LICENSE`, 78,581 stars, updated 2026-12-17): webhook
  contact points POST a JSON body with `status` (`firing`/`resolved`),
  an `alerts` array (labels, annotations, `startsAt`, fingerprint),
  `commonLabels`/`commonAnnotations` and `title`/`message`. Do not
  copy Grafana code (AGPL); receiving its documented JSON is fine.
- **Prometheus Alertmanager**
  ([prometheus/alertmanager](https://github.com/prometheus/alertmanager),
  Apache-2.0 `LICENSE`, 8,750 stars, updated 2026-12-17): a
  `webhook_configs` receiver POSTs a version-4 JSON group payload —
  deliberately similar shape to Grafana's (`status`, `alerts[]` with
  labels/annotations, `groupKey`, `truncatedAlerts`). One normaliser
  can serve both. Alertmanager does not sign payloads; authenticate
  with a bearer/basic credential from its `http_config`.
- **Sentry** (platform licence above): Integration Platform webhooks
  POST JSON with the resource in the `Sentry-Hook-Resource` header
  (`issue`, `event_alert`, `metric_alert`, …), `action` in the body,
  and an HMAC-SHA256 hex signature in `Sentry-Hook-Signature` keyed by
  the integration's client secret — verifiable with stdlib `hmac`.

**Verdict: defer the endpoint, design is ready.** The blocker is not
code weight, it is tenancy and secrets: a webhook has no logged-in
user, so PROJECT-K first needs a per-organisation webhook secret
(hashed at rest like session tokens), an org-mapping rule, replay/
dedupe keys (Grafana/Alertmanager fingerprint + `groupKey`; Sentry
event/issue id), a payload-size cap, and redaction before anything is
retained to Hindsight. Building that unauthenticated or half-mapped
the day before the demo would be a security regression dressed as a
feature. Next step after the demo: `POST /api/webhooks/{source}` →
normalise to a *draft* incident (never auto-execute, consistent with
`auto_execute: false`) → engineer confirms in guided intake.

## 5. OCR / screenshot text

| Repository | Licence (verified) | Signal 2026-12-17 | What it would add · cost/risk | Verdict |
|---|---|---|---|---|
| [naptha/tesseract.js](https://github.com/naptha/tesseract.js) | Apache-2.0 (`LICENSE.md`) | 38,900 stars, updated 2026-12-17 | Browser-side OCR: paste a screenshot of an error into intake, extract text client-side, no server dependency. Risk is delivery: worker + WASM + language data are large assets that must be vendored (no CDN dependence in the demo) and tested in the static `dist/` app — and `dist/` is out of scope for parallel edits right now. | **Defer — best OCR fit.** Spike post-demo with vendored assets and an offline test |
| [tesseract-ocr/tesseract](https://github.com/tesseract-ocr/tesseract) | Apache-2.0 (`LICENSE`) | 77,956 stars, updated 2026-12-17 | The native OCR engine. Requires a system binary install on the Windows laptop — exactly the brittle setup `run.bat` avoids. | **Reject for this build** (native install) |
| [PaddlePaddle/PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) | Apache-2.0 (`LICENSE`) | 94,581 stars, updated 2026-12-17 | Strong document OCR, but a heavy Python/model-download stack; disproportionate for extracting an error message from a screenshot. | **Reject for this build** (weight) |

## 6. Speech-to-text (voice incident intake)

| Repository | Licence (verified) | Signal 2026-12-17 | What it would add · cost/risk | Verdict |
|---|---|---|---|---|
| [ggml-org/whisper.cpp](https://github.com/ggml-org/whisper.cpp) | MIT (`LICENSE`, ggml authors) | 56,193 stars, updated 2026-12-17 | Fast local Whisper in C/C++. Needs a compiled binary + model file shipped per platform — breaks the zero-install demo story. (Note: repo now lives under `ggml-org`, not the old `ggerganov` owner.) | **Defer** — only with a packaged binary + model plan |
| [SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper) | MIT (`LICENSE`) | 27,565 stars, updated 2026-12-17 | CTranslate2 Whisper in Python; still compiled wheels + model download, and CPU latency on a demo laptop is unproven here. | **Defer** — spike latency/accuracy offline first |
| [openai/whisper](https://github.com/openai/whisper) | MIT (`LICENSE`, © 2022 OpenAI) | 114,960 stars, updated 2026-12-17 | Reference implementation; pulls PyTorch — far too heavy for this install. | **Reject for this build** (weight) |
| [alphacep/vosk-api](https://github.com/alphacep/vosk-api) | Apache-2.0 (`COPYING`) | 15,328 stars, updated 2026-12-17 | Offline speech API with small models; still a native library + per-language model files to ship and test on Windows. | **Defer** — compare against faster-whisper in the same spike |

Cheaper first step for voice: the browser's built-in speech
recognition where available, with typed intake always as the fallback
— no dependency, but browser support/privacy vary, so it must be
labelled honestly and never be the only path. Not implemented today.

## 7. Embeddings / search

Hindsight already owns semantic memory for PROJECT-K; a second vector
store would compete with the judged core and invite "which memory is
real?" confusion. These are therefore all defer/reject *for the demo*,
however good they are.

| Repository | Licence (verified) | Signal 2026-12-17 | What it would add · cost/risk | Verdict |
|---|---|---|---|---|
| [asg017/sqlite-vec](https://github.com/asg017/sqlite-vec) | Dual MIT (`LICENSE-MIT`) / Apache-2.0 (`LICENSE-APACHE`) | 8,302 stars, updated 2026-12-17 | Vector search inside the existing SQLite file ("pure C, no dependencies, runs anywhere SQLite runs" per its README). The most stack-aligned option *if* local embeddings are ever needed — but it is a native SQLite extension to load per platform, and it duplicates Hindsight recall. | **Defer — first choice if local vectors are ever justified** |
| [huggingface/sentence-transformers](https://github.com/huggingface/sentence-transformers) | Apache-2.0 (`LICENSE`) | 19,396 stars, updated 2026-12-17 | Local embedding models. Heavy ML stack + model downloads; duplicates Hindsight. (Repo now under `huggingface`, formerly `UKPLab`.) | **Reject for this build** (weight + duplication) |
| [chroma-core/chroma](https://github.com/chroma-core/chroma) | Apache-2.0 (`LICENSE`) | 29,900 stars, updated 2026-12-17 | Vector database/service. A second memory system beside Hindsight and SQLite — architectural confusion for judges and the team. | **Reject for this build** (duplication) |
| [dorianbrown/rank_bm25](https://github.com/dorianbrown/rank_bm25) | Apache-2.0 (`LICENSE`) | 1,435 stars, updated 2026-12-16 | Tiny BM25 ranking to improve mock/local keyword recall. Verified `setup.py`: `install_requires=['numpy']` — so it is *not* dependency-free; numpy alone outweighs the benefit while mock memory is explicitly not the product. A stdlib BM25 is ~50 lines if ever needed. | **Defer** — prefer a small stdlib implementation over adding numpy for this |
| [rapidfuzz/RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) | MIT-style permission notice (`LICENSE`) | 4,249 stars, updated 2026-12-17 | Fast fuzzy string matching (typo-tolerant symptom/service matching in intake). Compiled Cython extension (verified build requirements) — wheel availability per Python/Windows must be pinned and tested; stdlib `difflib` covers the demo need. | **Defer** — adopt only if `difflib` matching is shown to fail real cases |

## Licence notes (the traps)

- **No licence ≠ free to copy:** `danluu/post-mortems` has no licence
  file. Read and link; do not copy postmortem text into seed data,
  fixtures, training data or docs.
- **Source-available ≠ open source:** Sentry's platform is
  FSL-1.1-Apache-2.0. Use its SDK (MIT) or its webhooks; do not copy
  platform code or claim it as an open-source component.
- **Copyleft:** Grafana is AGPL-3.0. Receiving its documented webhook
  JSON is fine; embedding/copying its code would impose AGPL
  obligations on PROJECT-K.
- **Split licensing:** Keep is MIT outside `ee/`; logparser licences
  vary per parser. Check the specific directory/component before any
  reuse, and keep the copyright/licence notice with any adapted code.
- **Dataset conditions:** Loghub requires citation/referral and is
  framed for research/academic use — keep datasets out of this repo,
  download separately for offline evaluation, and cite.
- **Model weights are separate from code licences** (Whisper/Vosk/
  PaddleOCR/sentence-transformers): verify the specific model's
  licence and size before shipping any model file.
- Permissive and clean for future adoption, with attribution:
  Drain3 (MIT), PagerDuty docs (Apache-2.0), Alertmanager
  (Apache-2.0), tesseract.js (Apache-2.0), faster-whisper/whisper.cpp
  (MIT), sqlite-vec (MIT/Apache-2.0), rank_bm25 (Apache-2.0),
  RapidFuzz (MIT-style), scikit-learn (BSD-3), PyOD (BSD-2),
  sentry-python (MIT), Uptime Kuma (MIT), Errbit (MIT-style).

## Recommended order after the demo

1. **Generic webhook receiver** (own stdlib/FastAPI code, design in
   §4) — highest product value, no new dependency.
2. **Drain3** log templating in intake (MIT; pin `jsonpickle` +
   `cachetools`, test on Windows, advisory only).
3. **tesseract.js** screenshot OCR with vendored worker/WASM/language
   assets and an offline demo test.
4. **PagerDuty-structured runbook templates** in guided intake, with
   attribution.
5. Offline-only: Loghub + logparser/scikit-learn benchmarks against
   the stdlib pattern ML; post-mortems as reading for seed realism
   (no copying).
6. Only if a real need is proven: sqlite-vec (local vectors),
   faster-whisper/Vosk (voice), sentry-python (own-error reporting,
   off by default).

Nothing in this page is implemented unless §"Integrated now" says so.
In particular, no webhook endpoint, OCR, speech-to-text, log parsing
or vector search exists in the app today.
