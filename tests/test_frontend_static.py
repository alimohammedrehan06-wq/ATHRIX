"""Static frontend checks (Role A): routes, honesty labels, call
discipline and XSS hygiene. These do not replace a browser run."""
import re
import shutil
import subprocess
from pathlib import Path

DIST = Path(__file__).resolve().parent.parent / "dist"
APP = (DIST / "app.js").read_text()
API = (DIST / "api.js").read_text()
HTML = (DIST / "index.html").read_text()
CSS = (DIST / "styles.css").read_text()


def test_shell_loads_central_client_then_app():
    assert HTML.index("/api.js") < HTML.index("/app.js")
    assert "PROJECT-K" in HTML and 'lang="en"' in HTML
    assert APP.count("fetch(") == 0  # one central API client only
    assert API.count("fetch(") == 1


def test_all_pages_and_routes_exist():
    for fn in ("overviewPage", "newIncidentPage", "incidentPage", "memoryPage",
               "memoryItemPage", "historyPage", "analyticsPage", "toolsPage",
               "settingsPage", "helpPage", "authPage", "notFoundPage"):
        assert f"function {fn}" in APP, fn
    for route in ('"incident"', '"memory-item"', "history", "analytics",
                  "tools", "settings", "help", "login", "signup"):
        assert route in APP


def test_call_discipline():
    assert "Promise.all" not in APP + API
    assert "setInterval" not in APP + API  # no polling
    assert "AbortController" in API  # fetch timeout
    assert "routeSeq" in APP  # stale-response guard
    assert "client_request_id" in APP  # duplicate prevention


def test_trust_model_and_honesty_labels():
    for text in ("Verified successful", "Inconclusive", "raw: temporary",
                 "NOT Hindsight", "Local SQLite data", "no LLM", "Simulated",
                 "engineer_confirmed", "human_approved", "configured, NOT verified",
                 "No relevant memory", "generic runbook", "process-local"):
        assert text in APP, text
    # Legacy diagnosis.root_cause must not be rendered as the cause.
    assert "d.root_cause" not in APP and "diagnosis.root_cause" not in APP
    assert "AI-generated summary" not in APP.replace("never “AI-generated”", "")


def test_error_statuses_handled():
    for status in ("400", "401", "403", "404", "409", "422", "429", "502", "503"):
        assert status in API, status
    assert "offline" in API and "malformed" in API and "timeout" in API


def test_no_unescaped_user_data_patterns():
    # Every template interpolation of a record field must go through esc()
    # or a helper that escapes (badges, fmtTime wrapped in esc, links).
    bad = re.findall(r"\$\{(?:i|inc|m|a|n|t|b|r|c)\.[A-Za-z_]+\}", APP)
    # Safe sinks: chart summary is escaped whole before insertion, and
    # toast() assigns via textContent.
    bad = [x for x in bad if x not in ("${r.label}", "${r.value}",
                                       "${r.created}", "${r.skipped}")]
    assert bad == [], bad
    assert "innerHTML =" in APP and "const esc =" in APP
    assert "document.write" not in APP and "eval(" not in APP


def test_accessibility_basics():
    for text in ("aria-current", "aria-sort", "aria-live", "aria-label",
                 'scope="col"', "skip-link", "<dialog", "aria-invalid"):
        assert text in APP + HTML, text
    assert ":focus-visible" in CSS and "prefers-reduced-motion" in CSS
    for state in ("suggested", "attempted", "verified_successful",
                  "failed", "inconclusive"):
        assert f".outcome-{state}" in CSS


def test_javascript_syntax_if_node_available():
    node = shutil.which("node")
    if not node:
        return
    for name in ("app.js", "api.js"):
        subprocess.run([node, "--check", str(DIST / name)], check=True)
