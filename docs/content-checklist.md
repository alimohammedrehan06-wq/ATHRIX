# Content checklist — per team member

> ATHRIX — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Pages: login/signup, overview, new incident, incident detail, Memory Centre/item, history, analytics, tools, settings, help. Optional Groq LLM layer disabled by default (deterministic local structuring is the core; validated LLM leads only if explicitly enabled, never facts); persistent local SQLite for structured records (no account needed locally); live Hindsight verification reported PASSED 2026-12-17 on Rehan's laptop (see `../evidence/hindsight-live-2026-12-17.md`; not run in this workspace; no live Groq verification claimed); `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. Outcomes: Suggested → Attempted → engineer-confirmed Verified successful/Failed/Inconclusive. See `../HANDOFF_REPORT.md`.

The official doc requires an article, social post, and video per team member, but the content-guide link was missing from the doc we have. Ask organisers (see `organiser-questions.md`), then adapt this list to the real guide. Do content when the demo works, not in the last hour.

Status note (2026-12-17): live Hindsight verification was reported
PASSED on Rehan's laptop (synthetic data, throwaway bank
`recallops-verify-test-edc006b7`; `../evidence/hindsight-live-2026-12-17.md`).
Content may say exactly that. Simulated seed stays labelled, mock is
NOT Hindsight, pattern ML is 98.19% synthetic held-out only (caveated),
test count is the final count (see `../IMPLEMENTATION_REPORT.md` for the final count) . Show
guided symptom intake in at least the team video.

Each member completes their own block. Do not copy another member's
angle, screenshot or video and rename it.

## Dasari Sumith — Team Leader

- [ ] **Article:** own article or named section/angle, as the official guide requires. Suggested angle: leading the team, the outcome-memory idea, and what "remember which fixes failed" changed in the design. Draft from `article-draft.md`. Link: [ ]
- [ ] **Social post:** LinkedIn and/or X per guide, from `social-posts.md` (team/lead variant), real-mode screenshot (no mock banner), simulated label visible, claims true at post time. Link: [ ]
- [ ] **Video (60–90s unless guide says otherwise):** introduce the team/problem and the warning moment; captions on, clear audio. Link: [ ]
- [ ] Name/role/team/links correct; official handles/hashtags only if confirmed
- [ ] No keys, private tabs, invented numbers, mock-as-Hindsight, SQLite-restart-as-Hindsight-persistence, unverified LLM/same-model claims, or first-place/production claims
- [ ] Links checked in a private browser window; posts public if required
- [ ] Can answer without notes: retain/recall/reflect here, guardrail location, what is simulated/mock, baseline label, live-verification provenance

## Mohammad Rehan Ali

- [ ] **Article:** own article or named section/angle. Suggested angle: building/verifying the live Hindsight loop — Retain `is_hindsight=True`, Recall rank 1 (0.85) vs failed rank 3 (0.5412), Reflect citations and 8.43s latency, fresh-process persistence — with synthetic/throwaway-bank limits stated. Draft from `article-draft.md`. Link: [ ]
- [ ] **Social post:** LinkedIn and/or X per guide, from `social-posts.md` (builder variant), real-mode screenshot, simulated label visible. Link: [ ]
- [ ] **Video:** record the primary demo from `demo-scripts.md` ("RECORD NOW", about 3:35) and/or the 50-second social cut, plus own 60–90s member video if the guide requires both; captions on. Links: [ ]
- [ ] Name/role/team/links correct; official handles/hashtags only if confirmed
- [ ] No keys (especially in terminal/.env shots), private tabs, invented numbers, mock-as-Hindsight, or production claims; ML figure only with synthetic caveat
- [ ] Links checked in a private browser window; posts public if required; local video backup kept
- [ ] Can answer without notes: guided symptom intake, retain/recall/reflect, what the 2026-12-17 run does/does not prove, what is simulated/mock

## G. Sree Satvik Reddy

- [ ] **Article:** own article or named section/angle. Suggested angle: honesty as a feature — "no relevant history", evidence threshold, guardrails, formal UI / guided intake, or testing (see `../IMPLEMENTATION_REPORT.md` for the final count; 289/387/463 are historical counts). Draft from `article-draft.md`. Link: [ ]
- [ ] **Social post:** LinkedIn and/or X per guide, from `social-posts.md` (honesty/lessons or builder variant), real-mode screenshot, simulated label visible. Link: [ ]
- [ ] **Video (60–90s unless guide says otherwise):** demo the honest no-history case or the guardrail/warning; captions on, clear audio. Link: [ ]
- [ ] Name/role/team/links correct; official handles/hashtags only if confirmed
- [ ] No keys, private tabs, invented numbers, mock-as-Hindsight, SQLite-restart-as-Hindsight-persistence, unverified LLM/same-model claims, or first-place/production claims
- [ ] Links checked in a private browser window; posts public if required
- [ ] Can answer without notes: retain/recall/reflect here, guardrail location, what is simulated/mock, baseline label

## Team-level

- [ ] One strong team article even if members also write their own
- [ ] Demo video recorded from `demo-scripts.md` RECORD NOW script (see `demo-video-storyboard.md`), uploaded, captioned, simulated label visible + local backup; 50-second social cut recorded
- [ ] README links updated with every member's content
- [ ] Screenshot set (real mode, no mock banner, no keys): guided symptom intake, red box, evidence, On vs Off, Memory Centre/Reflect source ids, timeline, deploy risk, novel/no-history, benchmark/ML only with caveats visible
- [ ] Content guide received and this checklist updated: [DATE / SOURCE]
- [ ] Submission form fields for content copied exactly; nothing invented
