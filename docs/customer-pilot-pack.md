# ATHRIX customer pilot pack

> **Status: NO customer yet.** No pilot has been agreed, signed or run,
> and no customer results, logos, testimonials or metrics exist. This
> pack is the material to *recruit and run* a first pilot honestly.
> Nothing in it may be presented as an existing customer relationship
> or proven outcome. ATHRIX is human-in-the-loop: it recommends and
> warns from memory of which fixes worked, failed or were temporary;
> the customer's engineers decide, apply and verify every fix.

## 1. Pilot offer (what we are actually proposing)

- **Duration:** 4–6 weeks, one team/service area, named sponsor +
  3–8 engineers.
- **Deployment:** single hosted instance per `deployment-pack.md`
  (persistent volume, HTTPS, signup closed after accounts are made)
  or customer-hosted Docker Compose. One instance, demo/pilot-scale
  concurrency — say this plainly.
- **Data:** customer incidents/outcomes entered by their engineers, or
  an agreed historical import. Seeded/simulated demo data is labelled
  simulated and kept out of pilot metrics.
- **Memory mode:** state explicitly whether the pilot runs bannered
  mock TF-IDF (not Hindsight) or live Hindsight, and verify live mode
  before day one (`scripts/verify_hindsight.py`). Optional Groq leads
  only if the customer agrees in writing; off by default.
- **Support:** named team contact, agreed response window, weekly
  30-minute check-in, issue log shared with the sponsor.
- **Cost:** state it upfront (free pilot vs paid) including who pays
  hosting/Hindsight/Groq usage. No surprise billing, no card required
  without explicit agreement.

## 2. Pilot agreement checklist (get in writing before data flows)

This is a checklist for a simple written agreement, **not legal
advice**; have it reviewed before signing anything binding.

- [ ] Parties, sponsor, pilot dates, scope (team/service), success
      criteria (section 3) attached
- [ ] Data: what data is entered, who owns it (customer), where it is
      stored (host/region, SQLite volume, Hindsight bank if live),
      retention, export and deletion at pilot end
- [ ] Confidentiality both ways; no use of customer name/logo/data in
      marketing without separate written permission
- [ ] Security posture stated honestly: controls in `SECURITY.md`,
      external pen test **not yet done** (scope in
      `pentest-scope-rfp.md`), no certification claimed; SSO
      live-tenant status stated accurately
- [ ] Access: named accounts only, signup closed, MFA encouraged,
      who can see audit logs
- [ ] Sub-processors listed (host, Hindsight, Groq if enabled) with
      links to their terms; customer can veto any of them (mock mode /
      LLM off fallbacks)
- [ ] Availability expectations: pilot-grade, single instance, backup
      routine, no SLA unless explicitly agreed
- [ ] Human-in-the-loop acknowledgement: recommendations are advisory;
      customer engineers remain responsible for changes they apply
- [ ] Exit: either side can end the pilot; data export (and deletion
      confirmation) within an agreed number of days
- [ ] Fees (or explicit "no fee"), expenses, and what happens after
      the pilot (no auto-conversion to a paid contract)
- [ ] Feedback rights: team may use anonymised learnings; quotes/
      metrics only with written approval

## 3. Success metrics (agree baselines before starting)

Measure against the team's own recent baseline; report raw counts
with denominators, never percentages alone on tiny samples.

| Metric | How measured | Honest caveat |
|---|---|---|
| Time-to-first-useful-lead per incident | Engineer self-report / timestamps in ATHRIX | Self-reported; small N |
| Repeat-incident recognition | # incidents where recall surfaced a prior fix that was reused | Requires outcome recording discipline |
| Fix outcome quality | worked / failed / temporary ratio on confirmed outcomes | Only as good as verification step |
| Adoption | Weekly active engineers, incidents logged vs total incidents | Logging burden is the main risk |
| Trust calibration | # recommendations accepted / modified / rejected with reason | Rejections are signal, not failure |
| Data completeness | % incidents with confirmed outcome + post-mortem | Drives whether memory improves |

Pre-agree: baseline period, target direction (not invented numeric
promises), minimum incident volume for any conclusion, and a joint
go/no-go review at pilot end. If volume is too low, the honest result
is "inconclusive", and that is what gets reported.

## 4. Pilot runbook (week by week)

- **Week 0:** agreement signed, deployment + backups verified,
  accounts created, signup closed, memory mode verified, baseline
  captured, 45-minute engineer onboarding (log → recall → decide →
  verify → confirm outcome).
- **Weeks 1–4/5:** live use on real incidents; weekly check-in;
  issue log triaged; no silent feature changes mid-pilot (announce
  and version anything deployed).
- **Final week:** metrics compiled with raw counts, engineer
  interviews (5 questions max), joint review, export/deletion per
  agreement, written summary both sides approve before any external
  use.

## 5. Outreach template (adapt; send only to people you may contact)

> Subject: Small pilot offer — incident memory for [team/service]
>
> Hi [name],
>
> We are Team PROJECT-K, students building ATHRIX, a human-in-the-loop
> incident intelligence agent. It remembers which fixes worked, failed
> or were only temporary for past incidents, and warns/recommends when
> a similar incident appears — your engineers still decide, apply and
> verify every fix.
>
> We are looking for one team for a 4–6 week pilot: one service area,
> 3–8 engineers, weekly 30-minute check-in, agreed success metrics
> measured against your own baseline. Honest status: this is an early
> product from a hackathon build; it runs as a single hosted instance,
> an external penetration test is scoped but not yet done, and we will
> put data ownership, export and deletion in writing before anything
> is entered. [State pilot cost plainly.]
>
> If that is interesting, a 20-minute call this week to see whether
> your incident volume and workflow fit? If not, no follow-up spam —
> one reply either way is appreciated.
>
> [Name], Team PROJECT-K — [contact] · [repo/demo link if public]

Rules: personalise the first line, never claim existing customers,
certifications, benchmarks or savings, never attach customer data,
and stop after one polite follow-up.

## 6. Honest feasibility before the hackathon

Recruiting, agreeing and *running* a real pilot before the hackathon
is **not realistic**; even a warm contact needs agreement, deployment
and weeks of incident volume. What is feasible: this pack, a target
list, and (with team approval) initial outreach so conversations
exist by demo day. For judging, say exactly that: "pilot pack ready,
outreach [not started / started], no customer yet." A fabricated
pilot or metric would be a serious integrity failure; an honest
pipeline with a credible plan is a strength.
