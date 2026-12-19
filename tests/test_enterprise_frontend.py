"""Static checks for the ATHRIX Enterprise Expansion frontend.

Covers the grouped navigation entries and dedicated Trust Centre,
Governance, Shadow Mode, Disaster Shield, Game Day, Business Impact,
Drift Watch, Intelligent Router, Connect, Incident Time Machine and
Learning Score pages, their API wiring in dist/api.js, the real
forms/actions (including the per-decision Trust challenge form and
the seven-checkbox Game Day completion form), prominent simulated /
estimate / not-connected labelling, and the formal design rules (no
inline styles/handlers, no decorative effects, no unfinished
markers). These do not replace a browser run against the live
backend.
"""
import re
import shutil
import subprocess
from pathlib import Path

DIST = Path(__file__).resolve().parent.parent / "dist"
APP = (DIST / "app.js").read_text()
API = (DIST / "api.js").read_text()
CSS = (DIST / "styles.css").read_text()

ENT_START = APP.index("ATHRIX Enterprise Expansion modules")
ENT_END = APP.index("/* ---------- router / boot ---------- */")
ENT = APP[ENT_START:ENT_END]

SECTIONS = [
    ("trust", "Trust Centre"), ("governance", "Governance"),
    ("shadow", "Shadow Mode"), ("disaster-shield", "Disaster Shield"),
    ("router", "Intelligent Router"), ("connect", "Connect"),
    ("game-day", "Game Day"), ("business-impact", "Business Impact"),
    ("drift-watch", "Drift Watch"),
    ("time-machine", "Incident Time Machine"),
    ("learning-score", "Learning Score"),
]

PAGES = {
    "trust: trustPage": "trustPage",
    "governance: governancePage": "governancePage",
    "shadow: shadowPage": "shadowPage",
    '"disaster-shield": disasterShieldPage': "disasterShieldPage",
    '"game-day": gameDayPage': "gameDayPage",
    '"business-impact": businessImpactPage': "businessImpactPage",
    '"drift-watch": driftWatchPage': "driftWatchPage",
    "router: intelligentRouterPage": "intelligentRouterPage",
    "connect: connectPage": "connectPage",
    '"time-machine": timeMachinePage': "timeMachinePage",
    '"learning-score": learningScorePage': "learningScorePage",
}

API_PATHS = [
    'get("/api/trust")', 'post("/api/trust/decisions", b)',
    '"/api/trust/decisions/" + enc(id) + "/challenge"',
    '"/api/trust/decisions/" + enc(id) + "/outcome"',
    'get("/api/governance")', 'post("/api/governance/policies", b)',
    'get("/api/shadow")', 'post("/api/shadow/observations", b)',
    '"/api/shadow/observations/" + enc(id) + "/evaluate"',
    'get("/api/disaster-shield")',
    'post("/api/disaster-shield/backups", b)',
    'post("/api/disaster-shield/restore-tests")',
    'get("/api/game-day")', 'post("/api/game-day/sessions", b)',
    '"/api/game-day/sessions/" + enc(id) + "/complete"',
    'get("/api/business-impact")',
    'post("/api/business-impact/profiles", b)',
    'get("/api/drift-watch")', 'post("/api/drift-watch/observations", b)',
    'get("/api/router")', 'post("/api/router/route", b)',
    'get("/api/connect")', 'post("/api/connect/integrations", b)',
    '"/api/connect/integrations/" + enc(id) + "/disconnect"',
    'get("/api/time-machine/" + enc(id))',
    'get("/api/learning-score")',
]

API_METHODS_USED = [
    "PKApi.trust(", "PKApi.trustCreateDecision(", "PKApi.trustChallenge(",
    "PKApi.trustOutcome(", "PKApi.governance(",
    "PKApi.governanceCreatePolicy(", "PKApi.shadow(",
    "PKApi.shadowCreateObservation(", "PKApi.shadowEvaluate(",
    "PKApi.disasterShield(", "PKApi.disasterShieldCreateBackup(",
    "PKApi.disasterShieldRestoreTest(", "PKApi.gameDay(",
    "PKApi.gameDayCreateSession(", "PKApi.gameDayCompleteSession(",
    "PKApi.businessImpact(", "PKApi.businessImpactCreateProfile(",
    "PKApi.driftWatch(", "PKApi.driftWatchCreateObservation(",
    "PKApi.intelligentRouter(", "PKApi.routerRoute(", "PKApi.connect(",
    "PKApi.connectCreateIntegration(", "PKApi.connectDisconnect(",
    "PKApi.timeMachine(", "PKApi.learningScore(",
]

GAME_DAY_CRITERIA = [
    "identified_quickly", "diagnosis_correct", "evidence_cited",
    "recovery_safe", "avoided_failed_fix", "safety_checks",
    "escalated_appropriately",
]


def test_grouped_navigation_entries():
    for group in ('"Enterprise"', '"Learn & train"'):
        assert group in APP, group
    assert len(SECTIONS) == 11
    for route, label in SECTIONS:
        assert f'["{route}", "{label}"' in APP, (route, label)


def test_enterprise_pages_and_routes_exist():
    for route, fn in PAGES.items():
        assert route in APP, route
        assert f"function {fn}" in ENT, fn


def test_api_methods_and_paths():
    for path in API_PATHS:
        assert path in API, path
    for method in API_METHODS_USED:
        assert method in ENT, method
        name = method[len("PKApi."):-1]
        assert f"{name}:" in API, name


def test_real_forms_and_actions_wired():
    for form_id in ("trustForm", "governanceForm", "shadowForm",
                    "backupForm", "restoreTestForm", "gameDayForm",
                    "businessProfileForm", "driftForm", "routerForm",
                    "connectForm", "timeMachineForm"):
        assert f'id="{form_id}"' in ENT, form_id
    for text in (
        "Ask for an evidence-backed decision",
        "Get evidence-backed decision",
        "Challenge this decision", "Challenge decision",
        "trust-challenge-form", "data-decision-id",
        "Record the verified outcome", "Record verified outcome",
        "trust-outcome-form",
        "Set an approval policy", "Save approval policy",
        "Record a shadow observation", "Evaluate this observation",
        "Record evaluation", "shadow-evaluate-form",
        "data-observation-id",
        "Record a backup", "Run an isolated restore test",
        "Start a Game Day session", "Start simulated session",
        "Complete this Game Day session",
        "Complete session and score it", "game-day-complete-form",
        "data-session-id",
        "Save a business profile", "Record a drift observation",
        "Route a task", "Route this task",
        "Register an integration adapter",
        "Register adapter (not connected)",
        "Disconnect integration", "data-connect-disconnect",
        "Replay an incident", "Reload learning score",
    ):
        assert text in ENT, text
    # Payload field names match the backend contract.
    for field_name in ("recommendation", "service", "note",
                       "revised_recommendation", "outcome", "action",
                       "required_role", "approvals_required",
                       "risk_level", "evaluation", "outcome_note",
                       "location", "size_bytes", "integrity",
                       "encrypted", "kind", "answers",
                       "business_function", "hourly_value_estimate",
                       "currency", "component", "expected", "observed",
                       "task_type", "sensitivity", "provider",
                       "incident_id"):
        assert field_name in ENT, field_name
    # Shadow evaluation values match the backend's accepted set.
    for value in ("correct", "incorrect", "missed", "false_alarm",
                  "unsafe"):
        assert f'"{value}"' in ENT, value


def test_game_day_complete_form_has_seven_checkboxes():
    assert "GAME_DAY_CRITERIA" in ENT
    for name in GAME_DAY_CRITERIA:
        assert f'"{name}"' in ENT, name
    assert len(GAME_DAY_CRITERIA) == 7
    # Checkboxes are rendered per criterion and read back as booleans.
    assert 'type="checkbox"' in ENT
    assert "form.elements[name]" in ENT
    assert ".checked" in ENT
    assert "{ answers }" in ENT


def test_trust_challenge_form_per_decision():
    # The challenge + outcome forms live inside the per-decision card,
    # keyed by that decision's id, not in one global form.
    card = ENT[ENT.index("function trustDecisionHtml"):
               ENT.index("function trustPage")]
    assert "trust-challenge-form" in card
    assert "trust-outcome-form" in card
    assert 'name="note"' in card
    assert 'name="revised_recommendation"' in card
    assert 'name="outcome"' in card
    # Evidence is shown in full, with citation links to incidents.
    for text in ("Supporting incidents", "Contradicting incidents",
                 "Missing information", "Risks", "Verification",
                 "supporting_incident_ids", "contradicting_incident_ids",
                 "missing_information", "evidence.confidence",
                 "not a probability", "entIncidentLinks"):
        assert text in card, text


def test_page_content_sections():
    for text in (
        "Decisions", "Approval policies", "Roles", "Approval levels",
        "Retention", "Recent audit", "Modes", "Observations",
        "Accuracy on evaluated", "Evaluated observations",
        "Recovery objectives", "Backups", "Restore tests",
        "Scenario kinds", "Sessions", "Known failed fixes to avoid",
        "Evaluation criteria", "Open incident impacts",
        "Business profiles", "Drift detected", "No drift",
        "Proposed correction", "Task types", "Routing decisions",
        "Supported kinds", "Integrations", "Known then",
        "Learned later", "Recommendation then vs today", "Timeline",
        "Lessons", "Repeated failed or temporary fixes",
        "Prediction precision (decided)",
        "Shadow accuracy (evaluated)", "Game Day average score",
        "Sample sizes", "Recurring services", "Limitations",
    ):
        assert text in ENT, text


def test_simulated_estimate_not_connected_labels_prominent():
    for text in (
        "Shadow Mode — production execution disabled",
        "Shadow — not executed in production",
        "Simulated training only — never production chaos",
        "Simulated training — no production system is touched",
        "Estimate — not a confirmed loss",
        "never a confirmed loss",
        "Not connected", "Registered is not connected",
        "Status: Not connected", "not_connected",
        "Recoverability not claimed",
        "No compliance certification is claimed",
        "LLM not configured — bounded local fallback",
        "estimateBadge", "notConnectedBadge", "simulatedBadge",
        "predictedBadge",
    ):
        assert text in ENT, text
    for cls in ("badge-estimate", "badge-not-connected", "ent-banner",
                "ent-inline-form", "ent-form-out", "ent-checks"):
        assert cls in ENT, cls
        assert f".{cls}" in CSS, cls


def test_loading_error_empty_and_stale_guards():
    assert ENT.count("masterLoad(") >= 10
    assert "loadingHtml" in ENT
    assert "emptyHtml" in ENT
    assert ENT.count("seq !== state.routeSeq") >= 10
    assert "masterWireForm" in ENT and "entWireForm" in ENT
    assert "markFieldErrors" in ENT
    assert "setBusy" in ENT
    # Dynamic data is escaped throughout the new pages.
    assert ENT.count("esc(") >= 90


def test_no_unfinished_or_decorative_code():
    for banned in ("TODO", "FIXME", "Lorem", "Coming soon",
                   "coming soon", "placeholder text", "under construction"):
        assert banned not in ENT, banned
    # CSP: no inline styles, inline handlers or inline scripts.
    assert 'style="' not in ENT
    assert not re.search(r'\son(click|submit|change|input)="', ENT)
    assert "<script" not in ENT
    for banned in ("gradient", "neon", "glow", "backdrop-filter"):
        assert banned not in CSS.lower(), banned


def test_javascript_syntax():
    node = shutil.which("node")
    if not node:
        return  # syntax is also checked outside the test suite
    for name in ("app.js", "api.js"):
        result = subprocess.run([node, "--check", str(DIST / name)],
                                capture_output=True, text=True)
        assert result.returncode == 0, (name, result.stderr)
