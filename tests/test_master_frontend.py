"""Static checks for the ATHRIX Master Mission frontend.

Covers the grouped 18-section navigation, the dedicated Sentinel /
Digital Twin / Chaos Predictor / Deployment Guard / Team Brain /
Rootcause DNA / Cost Guard / Commander / Knowledge Graph /
Quality Watch / Autopilot pages (plus dedicated FutureGuard and
Self-Heal pages reusing the existing panels), their API wiring in
dist/api.js, simulated/predicted labelling, and the formal design
rules (no inline styles/handlers, no decorative effects, no
unfinished markers). These do not replace a browser run against the
live backend.
"""
import re
import shutil
import subprocess
from pathlib import Path

DIST = Path(__file__).resolve().parent.parent / "dist"
APP = (DIST / "app.js").read_text()
API = (DIST / "api.js").read_text()
CSS = (DIST / "styles.css").read_text()

MASTER_START = APP.index("ATHRIX Master Mission modules")
MASTER_END = APP.index("/* ---------- router / boot ---------- */")
MASTER = APP[MASTER_START:MASTER_END]

SECTIONS = [
    ("", "Overview"), ("history", "Live Incidents"),
    ("memory", "Hindsight Memory"), ("futureguard", "FutureGuard"),
    ("sentinel", "Sentinel Security"), ("self-heal", "Self-Heal"),
    ("digital-twin", "Digital Twin"), ("chaos", "Chaos Predictor"),
    ("deployment-guard", "Deployment Guard"),
    ("team-brain", "Team Brain"), ("rootcause-dna", "Rootcause DNA"),
    ("cost-guard", "Cost Guard"), ("commander", "Commander"),
    ("knowledge-graph", "Knowledge Graph"),
    ("quality-watch", "Quality Watch"), ("autopilot", "Autopilot"),
    ("analytics", "Analytics"), ("settings", "Settings/Security"),
]

PAGES = {
    "futureguard: futureGuardPage": "futureGuardPage",
    '"self-heal": selfHealPage': "selfHealPage",
    "sentinel: sentinelPage": "sentinelPage",
    '"digital-twin": digitalTwinPage': "digitalTwinPage",
    "chaos: chaosPage": "chaosPage",
    '"deployment-guard": deploymentGuardPage': "deploymentGuardPage",
    '"team-brain": teamBrainPage': "teamBrainPage",
    '"rootcause-dna": rootcauseDnaPage': "rootcauseDnaPage",
    '"cost-guard": costGuardPage': "costGuardPage",
    "commander: commanderPage": "commanderPage",
    '"knowledge-graph": knowledgeGraphPage': "knowledgeGraphPage",
    '"quality-watch": qualityWatchPage': "qualityWatchPage",
    "autopilot: autopilotPage": "autopilotPage",
}

API_PATHS = [
    'get("/api/sentinel")', 'post("/api/sentinel/events", b)',
    '"/api/sentinel/events/" + enc(id) + "/ack"',
    'get("/api/digital-twin")', 'post("/api/digital-twin/simulate", b)',
    'get("/api/chaos-predictor")',
    'get("/api/deployment-guard")',
    'post("/api/deployment-guard/assess", b)',
    'get("/api/team-brain" + qs({ query }))',
    'post("/api/team-brain/notes", b)',
    'get("/api/rootcause-dna")',
    'get("/api/cost-guard")', 'post("/api/cost-guard/observations", b)',
    'get("/api/commander")', 'post("/api/commander/tasks", b)',
    'post("/api/commander/tasks/" + enc(id), b)',
    'get("/api/knowledge-graph" + qs({ query }))',
    'get("/api/quality-watch")', 'post("/api/quality-watch/checks", b)',
    'get("/api/autopilot")', 'post("/api/autopilot/runs", b)',
    '"/api/autopilot/runs/" + enc(id) + "/approve"',
    '"/api/autopilot/runs/" + enc(id) + "/steps/complete"',
    # Dedicated FutureGuard / Self-Heal pages reuse the existing APIs.
    'get("/api/futureguard")', 'get("/api/selfheal/status")',
]

API_METHODS_USED = [
    "PKApi.sentinel(", "PKApi.sentinelCreateEvent(", "PKApi.sentinelAck(",
    "PKApi.digitalTwin(", "PKApi.digitalTwinSimulate(",
    "PKApi.chaosPredictor(", "PKApi.deploymentGuard(",
    "PKApi.deploymentGuardAssess(", "PKApi.teamBrain(",
    "PKApi.teamBrainCreateNote(", "PKApi.rootcauseDna(",
    "PKApi.costGuard(", "PKApi.costGuardCreateObservation(",
    "PKApi.commander(", "PKApi.commanderCreateTask(",
    "PKApi.commanderUpdateTask(", "PKApi.knowledgeGraph(",
    "PKApi.qualityWatch(", "PKApi.qualityWatchCreateCheck(",
    "PKApi.autopilot(", "PKApi.autopilotCreateRun(",
    "PKApi.autopilotApprove(", "PKApi.autopilotCompleteStep(",
]


def test_grouped_navigation_covers_18_sections():
    assert "const NAV_GROUPS" in APP
    assert "function navHtml(active)" in APP
    assert "${navHtml(active)}" in APP
    for group in ("Command", "Predict & protect", "Understand",
                  "Operate", "Workspace"):
        assert f'"{group}"' in APP, group
    assert len(SECTIONS) == 18
    for route, label in SECTIONS:
        assert f'["{route}", "{label}"' in APP, (route, label)
    # Earlier workspace pages stay reachable, grouped not cluttered.
    for label in ("New incident", "Intelligence", "Runbooks",
                  "Integrations", "Deploy risk & benchmark",
                  "Help & about"):
        assert f'"{label}"' in APP, label
    # Grouped, collapsible rail with accessible current-page marking.
    assert 'class="nav-group"' in APP
    assert "aria-current=\"page\"" in APP
    assert ".nav-group" in CSS and ".nav-group-links" in CSS


def test_master_pages_and_routes_exist():
    for route, fn in PAGES.items():
        assert route in APP, route
        assert f"function {fn}" in APP, fn
    # Twin alias route also resolves.
    assert "twin: digitalTwinPage" in APP
    # Dedicated FutureGuard / Self-Heal reuse the existing panels.
    assert 'futureGuardPanelHtml("page")' in MASTER
    assert 'loadFutureGuardPanel(seq, "page")' in MASTER
    assert "selfHealPanelHtml()" in MASTER
    assert "wireSelfHealButtons(seq)" in MASTER
    assert "loadSelfHealPanel(seq)" in MASTER


def test_api_methods_and_paths():
    for path in API_PATHS:
        assert path in API, path
    for method in API_METHODS_USED:
        assert method in MASTER, method
        name = method[len("PKApi."):-1]
        assert f"{name}:" in API, name


def test_real_forms_and_actions_wired():
    for form_id in ("sentinelForm", "twinForm", "deployGuardForm",
                    "teamBrainSearch", "teamBrainNote", "costForm",
                    "commanderForm", "graphSearch", "qualityForm",
                    "autopilotForm", "autopilotStepForm"):
        assert f'id="{form_id}"' in MASTER, form_id
    for text in (
        "Record a security event", "Acknowledge event",
        "data-sentinel-ack", "Simulate a failure", "Run simulation",
        "Assess a change", "Assess deployment risk",
        "Search Team Brain", "Add a note", "Save note",
        "Record a cost observation", "Record observation",
        "Create a task", "Update task", "commander-task-form",
        "Search the graph", "Search Knowledge Graph",
        "Record a quality check", "Record check",
        "Start an Autopilot run", "Approve run (human approval)",
        "Reject run", "Complete a step", "Complete step",
        "data-autopilot-approve",
    ):
        assert text in MASTER, text
    # Payload field names match the backend contract.
    for field_name in ("kind", "severity", "title", "detail",
                       "failure_type", "diff", "query", "body",
                       "service", "amount", "currency", "incident_id",
                       "assignee_email", "status", "name", "level",
                       "module", "evidence", "verification", "approved"):
        assert field_name in MASTER, field_name


def test_page_content_sections():
    for text in (
        "Sentinel summary", "Recorded events",
        "Services in the twin", "Dependency edges", "Isolation",
        "Saved scenarios", "Before — open incidents now (actual)",
        "After — potentially affected (simulated, by depth)",
        "Fixes that worked before",
        "Fixes that failed or were temporary", "Recovery strategies",
        "Predicted chaos scenarios", "Triggering conditions",
        "Preventive measures", "Suggested simulation",
        "Recent assessments", "Rollback recommendation",
        "Pre-deployment checks", "Historical similar changes",
        "Knowledge", "Ownership", "Handover summary",
        "Preparation checklist", "Privacy",
        "Hypothesis clusters", "Supporting evidence",
        "Contradicting evidence", "Investigation steps",
        "Shared-dependency clusters",
        "Cost by service", "Forecast next period (estimate)",
        "Cost alerts", "Open incidents by severity",
        "Management summary",
        "Graph visual", "Nodes (accessible list)",
        "Edges (accessible list)",
        "Quality alerts", "Recurrences",
        "Safety", "Levels", "Current cycle", "Runs",
    ):
        assert text in MASTER, text


def test_simulated_and_predicted_labels_visible():
    for text in (
        "Predicted — not confirmed",
        "Simulated failure — nothing was actually broken",
        "Simulated cost data",
        "Hypothesis — not a confirmed cause",
        "human approval required",
        "estimate, not a bill",
        "predictedBadge", "simulatedBadge",
    ):
        assert text in MASTER, text


def test_knowledge_graph_visual_and_twin_bars():
    # Div/CSS graph visual grouped by kind, no external library.
    for cls in ("kg-columns", "kg-kind", "kg-node", "kg-edges",
                "kg-chip", "kg-relation"):
        assert cls in MASTER, cls
        assert f".{cls}" in CSS, cls
    # Twin before/after bars reuse the formal chart track/fill classes.
    assert "masterBar" in MASTER
    assert "chart-track" in MASTER and "chart-fill" in MASTER
    assert ".code-input" in CSS  # diff paste stays monospace


def test_loading_error_and_stale_guards():
    assert "masterLoad" in MASTER and "loadingHtml" in MASTER
    assert "sectionErrorHtml" in MASTER and "wireRetry" in MASTER
    assert MASTER.count("seq !== state.routeSeq") >= 10
    assert "masterWireForm" in MASTER
    assert "markFieldErrors" in MASTER
    assert "setBusy" in MASTER
    # Dynamic data is escaped; generic rendering drops secret fields.
    assert MASTER.count("esc(") >= 80
    assert "secret|token|password" in MASTER


def test_no_unfinished_or_decorative_code():
    for banned in ("TODO", "FIXME", "Lorem", "Coming soon",
                   "coming soon", "placeholder text", "under construction"):
        assert banned not in MASTER, banned
    # CSP: no inline styles or inline event handlers in the new code.
    assert 'style="' not in MASTER
    assert not re.search(r'\son(click|submit|change|input)="', MASTER)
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
