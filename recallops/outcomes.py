"""PROJECT-K outcome model (PDF Section 5) — single source of truth.

Five states, exact labels. The raw historical/legacy outcome
(``worked`` / ``failed`` / ``temporary`` / ``inconclusive``) is always
preserved alongside the mapped ``outcome_state``; the mapping never
upgrades anything:

- ``worked``      -> ``verified_successful``  (for the 78 simulated seed
  stories this means "the simulated story records that the fix worked";
  it is NOT a live engineer confirmation — see ``simulated`` and the
  null ``confirmed_by_name``/``confirmed_at`` on seed memories)
- ``failed``      -> ``failed``
- ``temporary``   -> ``failed``  (temporary relief that recurred did not
  resolve the incident, which is the PDF definition of Failed. It is
  never verified successful and it is not Inconclusive, because the
  evidence *does* establish what happened: it came back. The raw value
  ``temporary`` stays visible so the UI can say "Failed (temporary)".)
- ``inconclusive``-> ``inconclusive``

Live records can only reach a confirmed state (verified_successful /
failed / inconclusive) through the engineer-confirmation flow in
``recallops/main.py``. Suggested and attempted are action states, never
memory outcomes, and are never retained.
"""

OUTCOME_STATES = [
    {"id": "suggested", "label": "Suggested",
     "meaning": "A possible action has been proposed but not attempted."},
    {"id": "attempted", "label": "Attempted",
     "meaning": "An engineer tried the action; the outcome is not yet confirmed."},
    {"id": "verified_successful", "label": "Verified successful",
     "meaning": "An engineer confirmed the incident was resolved under the recorded conditions."},
    {"id": "failed", "label": "Failed",
     "meaning": "The attempted action did not resolve the incident or was unsuitable."},
    {"id": "inconclusive", "label": "Inconclusive",
     "meaning": "Available evidence does not establish whether the action worked."},
]
LABELS = {s["id"]: s["label"] for s in OUTCOME_STATES}
CONFIRMED_STATES = ("verified_successful", "failed", "inconclusive")

RAW_TO_STATE = {"worked": "verified_successful", "failed": "failed",
                "temporary": "failed", "inconclusive": "inconclusive"}
# Raw value stored for a live confirmed state (agent evidence logic keys
# off worked/failed/temporary; inconclusive is deliberately neither).
STATE_TO_RAW = {"verified_successful": "worked", "failed": "failed",
                "inconclusive": "inconclusive"}


def state_for_raw(raw):
    return RAW_TO_STATE.get((raw or "").strip().lower())


def label_for(state):
    return LABELS.get(state)
