# Content checklist — per team member

> PROJECT-K — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Pages: login/signup, overview, new incident, incident detail, Memory Centre/item, history, analytics, tools, settings, help. Optional Groq LLM layer disabled by default (deterministic local structuring is the core; validated LLM leads only if explicitly enabled, never facts); persistent local SQLite for structured records (no account needed locally); no live Hindsight/Groq call from the app yet; `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. Outcomes: Suggested → Attempted → engineer-confirmed Verified successful/Failed/Inconclusive. See `../HANDOFF_REPORT.md`.

The official doc requires an article, social post, and video per team member, but the content-guide link was missing from the doc we have. Ask organisers (see `organiser-questions.md`), then adapt this list to the real guide. Do content when the demo works, not in the last hour.

Copy this block once per member.

## [MEMBER NAME] — [ROLE]

- [ ] **Article:** own article or named section/angle, as the official guide requires. Draft from `article-draft.md`; personalise with one true build story. Link: [ ]
- [ ] **Social post:** LinkedIn and/or X per guide, from `social-posts.md`, one specific contribution, real-mode screenshot (real Hindsight on the local app, no mock banner), simulated label visible, stack/live-URL claims true at post time. Link: [ ]
- [ ] **Video (60–90s unless guide says otherwise):** your part, demoed, captions on, clear audio. Link: [ ]
- [ ] Name, role, team, GitHub/video/article links correct; official handles/hashtags only if confirmed
- [ ] No keys, private tabs, invented numbers, mock-as-Hindsight, SQLite-restart-as-Hindsight-persistence, unverified LLM or same-model claims (optional LLM disabled by default, not live-tested, no same-LLM ablation), or first-place/production claims
- [ ] Links checked in a private browser window; posts public if required
- [ ] Can answer without notes: retain/recall/reflect here, guardrail code location, what is simulated/mock, baseline label

## Team-level

- [ ] One strong team article even if members also write their own
- [ ] Demo video (see `demo-video-storyboard.md`) uploaded + local backup
- [ ] README links updated with every member's content
- [ ] Screenshot set: red box, evidence, On vs Off, timeline, deploy risk, novel, benchmark with caveats
- [ ] Content guide received and this checklist updated: [DATE / SOURCE]
- [ ] Submission form fields for content copied exactly; nothing invented
