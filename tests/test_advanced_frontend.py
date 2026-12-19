"""Static checks for the advanced ATHRIX frontend: Command,
Intelligence, Runbooks, Integrations, incident response controls,
history saved views/export, and settings administration.

These assert the pages, visible labels and API endpoints exist, the
formal design rules hold (no banned decorative effects), the mock
banner/honesty labels remain, and no inline handlers/styles sneak in
(CSP). They do not replace a browser run against the live backend.
"""
import re
import shutil
import subprocess
from pathlib import Path

DIST = Path(__file__).resolve().parent.parent / "dist"
APP = (DIST / "app.js").read_text()
API = (DIST / "api.js").read_text()
HTML = (DIST / "index.html").read_text()
CSS = (DIST / "styles.css").read_text()


def test_new_pages_and_nav_exist():
    for fn in ("intelligencePage", "runbooksPage", "integrationsPage",
               "commandExtrasHtml", "incidentOpsHtml", "wireIncidentOps",
               "wireHistoryExtras", "wireSettingsExtras",
               "wireNotifications", "pdfComplianceHtml"):
        assert f"function {fn}" in APP, fn
    for route in ('intelligence: intelligencePage', 'runbooks: runbooksPage',
                  'integrations: integrationsPage'):
        assert route in APP, route
    for label in ('"Command Centre"', '"Incident Command Centre"',
                  '"Intelligence"', '"Runbooks"',
                  '"Integrations"'):
        assert label in APP, label


def test_pdf_phrases_visibly_labelled():
    for phrase in (
        "Past incidents remembered",
        "Root cause",
        "Resolution steps",
        "Runbooks that worked/failed/were temporary",
        "Learns from post-mortems",
        "Faster fix for similar issue (with est. time)",
        "Production-down speed/SLA",
        "Why ATHRIX / PDF compliance",
    ):
        assert phrase in APP, phrase
    # The compliance panel carries live counts, not static claims.
    assert "live counts" in APP
    assert "pdfComplianceHtml(effectiveness)" in APP
    assert "pdfComplianceHtml(null)" in APP  # Help page panel too


def test_command_dashboard_features():
    for text in ("SLA breached", "SLA at risk", "Workflow counts",
                 "Recurrence risk — top services", "Notifications",
                 "Mark all as read", "notifications_unread",
                 "Unassigned open", "Escalated"):
        assert text in APP, text
    assert "notificationsBell" in APP and "bell-count" in APP
    assert "aria-label=\"Notifications" in APP


def test_incident_detail_advanced_controls():
    for text in ("Response control", "Assign incident", "assignee_email",
                 "Acknowledge", "Start investigating", "Mark mitigated",
                 "Escalate", "data-workflow", "aria-pressed",
                 "Generate / view postmortem", "Save postmortem learning",
                 "what_worked", "what_failed", "action_items",
                 "Runbook recommendation", "Record a runbook run outcome",
                 "engineer_confirmed", "Export incidents CSV",
                 "Export incidents JSON", "workflow_stage",
                 "escalation_level", "assignee_name", "minutes_remaining"):
        assert text in APP, text
    for stage in ("acknowledged", "investigating", "mitigated", "escalated"):
        assert stage in APP, stage


def test_intelligence_page_sections():
    for text in ("Recurrence risk", "Blast radius",
                 "service dependency map", "Similar-incident graph",
                 "What changed", "Runbook recommendations",
                 "map-svg", 'role="img"'):
        assert text in APP, text


def test_runbooks_page_effectiveness():
    for text in ("learns from post-mortems, runbook effectiveness",
                 "Runbook effectiveness leaderboard",
                 "which runbooks worked", "Success rate", "Avg minutes",
                 "Create a runbook", "Guardrails", "Record a runbook outcome"):
        assert text in APP, text
    for verdict in ("proven", "mixed", "risky", "untested"):
        assert verdict in APP and f".badge-verdict-{verdict}" in CSS, verdict


def test_integrations_page_features():
    for text in ("API keys", "Create API key", "shown once",
                 "Copy this API key now", "Rotate", "Revoke",
                 "Webhook ingest example", "YOUR_API_KEY",
                 "Log paste preview", "redacted", "Secrets found",
                 "Service dependencies", "Add dependency", "depends_on"):
        assert text in APP, text
    # The webhook example must never embed a real-looking key.
    assert not re.search(r"Bearer\s+(?!YOUR_API_KEY)[A-Za-z0-9_\-]{12,}", APP)


def test_history_saved_views_and_export():
    for text in ("Search server (paginated)", "Saved views",
                 "Save current filters as view", "data-apply-view",
                 "data-delete-view", "Export incidents CSV",
                 "workflow_stage"):
        assert text in APP, text
    assert "createObjectURL" in APP and "Blob" in APP  # blob download


def test_settings_administration():
    for text in ("Organisation settings", "Require MFA for everyone",
                 "retention_days", "Active sessions", "Revoke session",
                 "Audit log", "Export audit CSV", "Notification outbox",
                 "Retry outbox"):
        assert text in APP, text


def test_api_client_covers_advanced_contract():
    for fragment in (
        '"/api/incidents" + qs(params)',
        '"/assign"', '"/workflow"', '"/postmortem"',
        '"/api/runbooks"', '"/api/runbooks/effectiveness"', '"/runs"',
        '"/api/intelligence/overview"',
        '"/api/dependencies"', '"/api/api-keys"', '"/rotate"',
        '"/api/tools/log-preview"',
        '"/api/notifications"', '"/api/notifications/read"',
        '"/api/saved-views"',
        '"/api/export/incidents"', '"/api/export/audit"',
        '"/api/audit"', '"/api/sessions"', '"/api/org/settings"',
        '"/api/outbox"', '"/api/outbox/retry"',
        '"DELETE"', "X-CSRF-Token",
    ):
        assert fragment in API, fragment
    # One central client: app.js never fetches directly.
    assert APP.count("fetch(") == 0
    assert API.count("fetch(") == 1


def test_error_boundaries_and_states():
    for text in ("Error boundary", "Retry this page", "data-retry",
                 "sectionErrorHtml", "loadingHtml", "emptyHtml",
                 "Something went wrong on this page"):
        assert text in APP, text
    assert "Promise.all" not in APP + API  # sequential calls only
    assert "setInterval" not in APP + API  # no polling


def test_mock_banner_and_honesty_intact():
    for text in ("Mock memory — NOT Hindsight", "NOT Hindsight",
                 "Simulated", "human-in-the-loop",
                 "never presented as Hindsight"):
        assert text in APP, text
    assert "c.banner" in APP  # backend banner still rendered in shell
    assert 'class="banner"' in APP


def test_formal_design_no_banned_effects():
    combined = (CSS + APP).lower()
    for banned in ("gradient", "neon", "glow", "backdrop-filter",
                   "radial"):
        assert banned not in combined, banned
    assert "Georgia" in CSS and "--ax-bg:#f7f4ee" in CSS
    assert "http://" not in CSS + APP and "https://" not in CSS + APP
    assert "url(" not in CSS and "@import" not in CSS


def test_no_inline_handlers_or_styles():
    # CSP: no inline event handlers or style attributes in markup.
    assert not re.search(r'\son(click|error|load|submit|change|input)=',
                         APP + HTML)
    assert 'style="' not in APP + HTML
    assert "<script src=\"/api.js\"></script>" in HTML
    assert "<script src=\"/app.js\"></script>" in HTML
    assert HTML.count("<script") == 2  # external scripts only


def test_xss_escaping_discipline():
    bad = re.findall(r"\$\{(?:i|inc|m|a|n|t|b|r|c)\.[A-Za-z_]+\}", APP)
    bad = [x for x in bad if x not in ("${r.label}", "${r.value}",
                                       "${r.created}", "${r.skipped}")]
    assert bad == [], bad
    assert "const esc =" in APP
    assert "document.write" not in APP and "eval(" not in APP
    # Secret is rendered escaped into a readonly field, never stored.
    assert 'value="${esc(secret)}"' in APP
    assert "localStorage.setItem" in APP  # prefs only (pre-existing)
    assert APP.count("localStorage.setItem") == 1


def test_accessibility_labels():
    for text in ("aria-live", "aria-label", "aria-pressed",
                 'scope="col"', "<caption", "role=\"status\"",
                 "role=\"alert\""):
        assert text in APP, text
    assert ":focus-visible" in CSS


def test_javascript_syntax_if_node_available():
    node = shutil.which("node")
    if not node:
        return
    for name in ("app.js", "api.js"):
        subprocess.run([node, "--check", str(DIST / name)], check=True)


# --- ATHRIX SHIELD / SELF-HEAL / FUTUREGUARD naming layer (2026-12-19) ---

def test_command_centre_naming_and_summary():
    for text in ("Incident Command Centre", "Command Centre",
                 "commandCentrePanelHtml", "loadCommandCentrePanel",
                 "Actual, predicted and simulated are never",
                 "Open incidents (actual)"):
        assert text in APP, text
    assert '"/api/command-centre"' in API
    assert "commandCentre:" in API


def test_shield_panel_labels_and_endpoint():
    for text in ("ATHRIX SHIELD", "security posture", "Security Monitor",
                 "Suspicious alerts (not confirmed)", "Confirmed alerts",
                 "Suspicious — not confirmed", "MFA required for everyone",
                 "MFA coverage", "Active sessions", "API keys (active)",
                 "shieldPanelHtml", "loadShieldPanel", "shieldHtml"):
        assert text in APP, text
    assert '"/api/shield/status"' in API
    assert "shieldStatus:" in API
    # SHIELD lives on Settings, wired into its sequential loader.
    assert "shieldPanelHtml()" in APP
    assert "await loadShieldPanel(seq)" in APP


def test_selfheal_panel_states_buttons_and_endpoints():
    for text in ("ATHRIX SELF-HEAL", "Healthy", "Degraded", "Recovering",
                 "Unavailable", "Health checks", "Recovery log",
                 "Retry outbox (human-approved)", "Recheck health",
                 "Run allowlisted recovery (human-approved)",
                 "does\n    not promise 100% uptime",
                 "selfHealPanelHtml", "loadSelfHealPanel",
                 "wireSelfHealButtons", "human_approved: true"):
        assert text in APP, text
    for fragment in ('"/api/selfheal/status"', '"/api/selfheal/recover"',
                     "selfHealStatus:", "selfHealRecover:"):
        assert fragment in API, fragment
    for cls in (".badge-state-healthy", ".badge-state-degraded",
                ".badge-state-recovering", ".badge-state-unavailable"):
        assert cls in CSS, cls


def test_futureguard_panel_on_command_and_intelligence():
    for text in ("ATHRIX FUTUREGUARD", "WHAT COULD BREAK NEXT?",
                 "Predicted — not confirmed", "Confirmed outcome recorded",
                 "Risk level:", "Signals", "Historical evidence",
                 "Preventive action", "Preparation checklist",
                 "Acknowledge prediction",
                 "Record outcome: it happened (confirmed)",
                 "Record outcome: it did not happen",
                 "no percentage is invented",
                 "futureGuardPanelHtml", "loadFutureGuardPanel",
                 'futureGuardPanelHtml("command")',
                 'futureGuardPanelHtml("intelligence")'):
        assert text in APP, text
    for level in ("Low", "Medium", "High", "Critical"):
        assert level in APP, level
    for fragment in ('"/api/futureguard"', '"/api/futureguard/ack"',
                     '"/api/futureguard/outcome"', "futureGuard:",
                     "futureGuardAck:", "futureGuardOutcome:"):
        assert fragment in API, fragment
    # Risk is a level, never an invented probability percentage.
    assert "not a probability" in APP


def test_dependency_risk_map_heading_and_endpoint():
    for text in ("Dependency Risk Map — blast radius",
                 "Dependency Risk Map", "loadDependencyRiskMap",
                 "dependencyRiskMapHtml", "Risk by service",
                 "Historical incidents", "potential, not guaranteed"):
        assert text in APP, text
    assert '"/api/dependencies/risk-map"' in API
    assert "dependencyRiskMap:" in API
    # Blast-radius fallback stays labelled when the endpoint is empty/down.
    assert "blast-radius data is shown instead" in APP
    assert "blast-radius data instead" in APP


def test_naming_layer_error_empty_and_honesty_states():
    for text in ("Retry Command Centre summary", "Retry ATHRIX SHIELD",
                 "Retry ATHRIX SELF-HEAL", "Retry ATHRIX FUTUREGUARD",
                 "Retry Dependency Risk Map",
                 "No FUTUREGUARD predictions reported yet",
                 "No security alerts reported",
                 "No recovery actions recorded yet",
                 "No SELF-HEAL health checks reported yet",
                 "not a guarantee", "never faked"):
        assert text in APP, text
    # Sequential loading only, still: no parallel fan-out, no polling,
    # no direct fetch outside the central client.
    assert "Promise.all" not in APP + API
    assert "setInterval" not in APP + API
    assert APP.count("fetch(") == 0
    # No unhackable / guaranteed-uptime claim anywhere in the frontend.
    lowered = (APP + API + HTML).lower()
    assert "unhackable" not in lowered
    assert "100% uptime" in APP  # only as an explicit non-promise
    assert "not promise 100% uptime" in APP.replace("\n    ", " ")
