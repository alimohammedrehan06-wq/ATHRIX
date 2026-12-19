"""Static checks for the ATHRIX Final Trust Upgrade frontend.

Covers the grouped Trust & assurance navigation entries and the
dedicated Orchestrator, Memory Governance, Zero Trust, Uncertainty,
Global Intelligence, Offline Resilience, Customer Trust Report and
Autopilot Demonstration pages, their API wiring in dist/api.js, the
real forms/actions (orchestrator demonstration trace, memory
correction, global import, demo start/pause/resume/reset/replay/
advance controls), prominent simulated / mock / not-shared /
administrator-only labelling, the trust-report PDF link, and the
formal design rules (no inline styles/handlers, no decorative
effects, no unfinished markers). These do not replace a browser run
against the live backend.
"""
import re
import shutil
import subprocess
from pathlib import Path

DIST = Path(__file__).resolve().parent.parent / "dist"
APP = (DIST / "app.js").read_text()
API = (DIST / "api.js").read_text()
CSS = (DIST / "styles.css").read_text()

FINAL_START = APP.index("ATHRIX Final Trust Upgrade modules")
FINAL_END = APP.index("/* ---------- router / boot ---------- */")
FINAL = APP[FINAL_START:FINAL_END]

SECTIONS = [
    ("orchestrator", "Orchestrator"),
    ("memory-governance", "Memory Governance"),
    ("zero-trust", "Zero Trust"),
    ("uncertainty", "Uncertainty"),
    ("global-intelligence", "Global Intelligence"),
    ("offline-resilience", "Offline Resilience"),
    ("customer-trust-report", "Customer Trust Report"),
    ("demo", "Autopilot Demonstration"),
]

PAGES = {
    "orchestrator: orchestratorPage": "orchestratorPage",
    '"memory-governance": memoryGovernancePage':
        "memoryGovernancePage",
    '"zero-trust": zeroTrustPage': "zeroTrustPage",
    "uncertainty: uncertaintyPage": "uncertaintyPage",
    '"global-intelligence": globalIntelligencePage':
        "globalIntelligencePage",
    '"offline-resilience": offlineResiliencePage':
        "offlineResiliencePage",
    '"customer-trust-report": customerTrustReportPage':
        "customerTrustReportPage",
    "demo: demoPage": "demoPage",
}

API_PATHS = [
    'get("/api/orchestrator")',
    'post("/api/orchestrator/demo-run", b)',
    'get("/api/memory-governance")',
    'post("/api/memory-governance/corrections", b)',
    'get("/api/zero-trust")',
    'get("/api/uncertainty")',
    'get("/api/global-intelligence")',
    'post("/api/global-intelligence/imports", b)',
    'get("/api/offline-resilience")',
    'get("/api/customer-trust-report")',
    'post("/api/demo/start")',
    'get("/api/demo/" + enc(id))',
    'post("/api/demo/" + enc(id) + "/control", b)',
]

API_METHODS_USED = [
    "PKApi.orchestrator(", "PKApi.orchestratorDemoRun(",
    "PKApi.memoryGovernance(", "PKApi.memoryGovernanceCorrection(",
    "PKApi.zeroTrust(", "PKApi.uncertainty(",
    "PKApi.globalIntelligence(", "PKApi.globalIntelligenceImport(",
    "PKApi.offlineResilience(", "PKApi.customerTrustReport(",
    "PKApi.demoStart(", "PKApi.demoGet(", "PKApi.demoControl(",
]


def test_grouped_navigation_entries():
    assert '"Trust & assurance"' in APP
    assert len(SECTIONS) == 8
    for route, label in SECTIONS:
        assert f'["{route}", "{label}"' in APP, (route, label)
    # Existing groups and pages are preserved, grouped not cluttered.
    for group in ('"Command"', '"Enterprise"', '"Learn & train"',
                  '"Workspace"'):
        assert group in APP, group


def test_final_trust_pages_and_routes_exist():
    for route, fn in PAGES.items():
        assert route in APP, route
        assert f"function {fn}" in FINAL, fn


def test_api_methods_and_paths():
    for path in API_PATHS:
        assert path in API, path
    for method in API_METHODS_USED:
        assert method in FINAL, method
        name = method[len("PKApi."):-1]
        assert f"{name}:" in API, name
    # The PDF is a plain cookie-session link; no token in a URL.
    assert 'href="/api/customer-trust-report.pdf"' in FINAL
    assert "Download PDF trust report" in FINAL


def test_real_forms_and_actions_wired():
    for form_id in ("orchestratorDemoForm", "memoryCorrectionForm",
                    "globalImportForm"):
        assert f'id="{form_id}"' in FINAL, form_id
    for text in (
        "Run the orchestrator demonstration",
        "Run demonstration trace",
        "Correct a remembered belief",
        "Record correction (original preserved)",
        "Import knowledge into your organisation",
        "Import (kept in your organisation)",
        "Reload Zero Trust posture",
        "Reload uncertainty",
        "Reload offline resilience",
        "Reload report",
        "START ATHRIX AUTOPILOT DEMONSTRATION",
        'id="demoStartBtn"',
        "Advance step", "Pause", "Resume", "Reset", "Replay",
        "Refresh status", "data-demo-control", "data-demo-refresh",
    ):
        assert text in FINAL, text
    # Payload field names match the backend contract.
    for field_name in ("service", "incident_id", "original_belief",
                       "corrected_belief", "reason", "kind", "title",
                       "content", "action"):
        assert field_name in FINAL, field_name
    # Every demo control action the backend accepts is wired.
    for action in ("pause", "resume", "reset", "replay", "advance"):
        assert f'control("{action}"' in FINAL, action
    assert "{ action: btn.dataset.demoControl }" in FINAL


def test_page_content_sections():
    for text in (
        "Workflow", "Shared memory", "Modules", "Safety",
        "Memory categories", "Corrections", "Provenance", "Retention",
        "Deletion", "Cross-organisation retrieval", "History rule",
        "Posture", "Shield alerts",
        "Evidence categories", "Services by evidence",
        "Low-confidence predictions", "What would improve confidence",
        "Cross-company sharing", "Import rule", "Imports",
        "Memory mode", "Is Hindsight", "Outbox pending",
        "Record states", "Local intake", "Queue",
        "Architecture", "Memory", "Security", "Recovery", "Autopilot",
        "Limitations", "Version", "Generated", "Scope",
        "Step timeline", "steps completed",
    ):
        assert text in FINAL, text
    # Response fields from the contract are actually rendered.
    for field_name in ("workflow", "shared_memory", "modules",
                       "safety", "trace", "categories", "corrections",
                       "provenance", "retention", "deletion",
                       "history_rule", "cross_org_retrieval",
                       "original_preserved", "posture", "shield_alerts",
                       "services", "low_confidence_predictions",
                       "would_improve", "imports",
                       "cross_company_sharing", "import_rule", "shared",
                       "memory_mode", "is_hindsight", "outbox_pending",
                       "local_intake", "queue", "states",
                       "generated_at", "scope", "architecture",
                       "limitations", "label", "steps", "step_index",
                       "live_mode", "simulated", "evidence", "module"):
        assert field_name in FINAL, field_name


def test_honest_labels_prominent():
    for text in (
        "Demonstration run — stops at human approval",
        "It does not execute a fix",
        "History is never silently modified",
        "Original preserved",
        "Administrators only",
        "Administrator access required",
        "is shown rather than a guessed one",
        "No arbitrary percentages",
        "Predicted — not confirmed",
        "Cross-company sharing disabled — not shared",
        "Not shared",
        "Mock memory — NOT Hindsight",
        "presented as real Hindsight",
        "remote-confirmed",
        "No certification is claimed",
        "Simulated — not a real incident, nothing is executed",
        "Simulated demonstration — not a real incident",
        "Simulated step",
        "no auto-play, no polling",
        "simulatedBadge", "predictedBadge", "notConnectedBadge",
        "entBanner",
    ):
        assert text in FINAL, text
    for cls in ("assurance-timeline", "assurance-step",
                "assurance-step-current", "assurance-step-done",
                "assurance-chips", "assurance-content",
                "assurance-controls", "demo-start-btn"):
        assert cls in FINAL, cls
        assert f".{cls}" in CSS, cls


def test_zero_trust_error_state_is_graceful():
    page = FINAL[FINAL.index("function zeroTrustPage"):
                 FINAL.index("/* ----- Uncertainty")]
    # A 403 gets a dedicated restricted state plus retry, not a crash
    # or a blank page; other errors reuse the shared error panel.
    assert "err.status === 403" in page
    assert "Administrator access required" in page
    assert "sectionErrorHtml" in page
    assert "wireRetry" in page
    assert "loadingHtml" in page


def test_demo_controls_respect_status():
    # Advance is disabled while paused/completed, resume only from
    # paused, and the paused state is explained on screen.
    for text in ('control("advance", "Advance step", paused || completed',
                 'control("pause", "Pause", paused || completed',
                 'control("resume", "Resume", !paused',
                 "Advancing is disabled while paused",
                 "Demonstration completed",
                 "Current — paused"):
        assert text in FINAL, text


def test_loading_error_empty_and_stale_guards():
    assert FINAL.count("masterLoad(") >= 6
    assert "loadingHtml" in FINAL
    assert "emptyHtml" in FINAL
    assert FINAL.count("seq !== state.routeSeq") >= 5
    assert "masterWireForm" in FINAL
    assert "setBusy" in FINAL
    # Dynamic data is escaped throughout the new pages; generic
    # rendering also drops secret-shaped fields.
    assert FINAL.count("esc(") >= 45
    assert "secret|token|password" in FINAL


def test_no_unfinished_or_decorative_code():
    for banned in ("TODO", "FIXME", "Lorem", "Coming soon",
                   "coming soon", "placeholder text",
                   "under construction"):
        assert banned not in FINAL, banned
    # CSP: no inline styles, inline handlers or inline scripts.
    assert 'style="' not in FINAL
    assert not re.search(r'\son(click|submit|change|input)="', FINAL)
    assert "<script" not in FINAL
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
