# Evidence checklist — live verification reported 2026-12-17

Recorded: `hindsight-live-2026-12-17.md` — redacted record of the
verification reported PASSED on Rehan's laptop (VS Code Copilot
report, 2026-12-17; not run in this workspace; no keys/secrets).
Throwaway bank `recallops-verify-test-edc006b7`; both synthetic
Retains `is_hindsight=True`; Recall verified rank 1 score 0.85 +
failed rank 3 score 0.5412; Reflect cited records (8.43s);
fresh-process read-only persistence passed; app via `run.bat`, no
mock banner, status "Hindsight (configured)"; fresh-org incident
honestly no relevant history.

## Done (reported, redacted record filed)

- [x] Live verification result recorded with bank id, scores, timing
      and provenance (`hindsight-live-2026-12-17.md`)
- [x] Retain: synthetic verified + failed, both `is_hindsight=True`
- [x] Recall: differently worded query, verified rank 1 (0.85),
      failed rank 3 (0.5412)
- [x] Reflect: cited records, 8.43s
- [x] Fresh-process read-only Hindsight persistence: passed
- [x] App in real mode: `run.bat`, no mock banner,
      "Hindsight (configured)"; fresh org honestly no relevant history
- [x] No keys/secrets in the filed record

## Still to capture before submission (primary artefacts)

- [ ] Original redacted terminal output / screenshots from Rehan's
      laptop run attached, if organisers require primary artefacts
      (check scrollback, tabs and URL query strings; re-open saved
      files to verify redaction)
- [ ] Re-run on the final build + demo bank: Retain screenshot/log
      (reference, retained_at, provider, is_hindsight true,
      document/bank), Recall screenshot (score components, source
      incident, outcome label, "Possible lead, not proof"), failed +
      inconclusive labels, Reflect screenshot (recurring/non-repeated
      + source memory/incident ids)
- [ ] Persistence labelled exactly: fresh-process/session Hindsight
      recall after live Retain; local SQLite restart recorded
      separately as structured-record persistence only
- [ ] Service status truthful; memory_unavailable behaviour if safely
      testable
- [ ] Test results: exact command, final count (267 tests; final
      count pending), warnings, date, environment
- [ ] Guided symptom intake shown as in the final build (screenshot
      or video segment), simulated seed label visible
- [ ] Pattern-ML claim, if shown: 98.19% synthetic held-out accuracy
      with caveat visible, never as real-world accuracy
- [ ] Browser desktop/tablet/mobile + keyboard/screen-reader notes
- [ ] Fallback recording labelled recorded (date/mode), distinct from
      live; mock recording, if any, labelled mock/NOT Hindsight
- [ ] Every artefact checked against redaction rules in README.md
