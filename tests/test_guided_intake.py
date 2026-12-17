"""Guided symptom intake (frontend-only): optional plain-language
questions on the New Incident form, composed into the fields the
incident API already accepts. Static checks in the style of
test_frontend_static.py, plus a Node run of the pure composition
function against a stub form. These do not replace a browser run."""
import re
import shutil
import subprocess
from pathlib import Path

DIST = Path(__file__).resolve().parent.parent / "dist"
APP = (DIST / "app.js").read_text()
API = (DIST / "api.js").read_text()
CSS = (DIST / "styles.css").read_text()

GUIDED = {  # input id -> form field name
    "g-doing": "guided_doing",
    "g-happened": "guided_happened",
    "g-started": "guided_started",
    "g-changed": "guided_changed",
    "g-logs": "guided_logs",
}
QUESTIONS = ("What were you doing?", "What happened?", "When did it start?",
             "Did anything change recently?",
             "Paste any error message or log text")


def compose_fn():
    start = APP.index("function composeGuidedIntake")
    return APP[start:APP.index("\nfunction newIncidentPage", start)]


def test_guided_questions_present_with_labels():
    for question in QUESTIONS:
        assert question in APP, question
    for element_id, name in GUIDED.items():
        # field() emits <label for=id> plus a "<id>-hint" span that
        # wireHints() ties via aria-describedby; g-logs is hand-written.
        assert f'for="{element_id}"' in APP or f'field("{element_id}"' in APP
        assert f'id="{element_id}" name="{name}"' in APP
    assert 'id="${esc(id)}-hint"' in APP and 'id="g-logs-hint"' in APP
    # Collapsible native disclosure, announced as optional.
    assert '<details class="wide guided" id="guidedIntake">' in APP
    assert "(optional)" in APP and "Skipping this section changes nothing" in APP
    # The paste field carries the same secrets warning as the logs field.
    assert APP.count("Do not paste passwords, tokens, private keys") == 2


def test_guided_section_is_optional_and_existing_flow_unchanged():
    # No guided control is required, so the pre-existing flow is intact.
    for name in GUIDED.values():
        tag = re.search(rf'<(?:input|textarea)[^>]*name="{name}"[^>]*>', APP)
        assert tag and "required" not in tag.group(0), name
    for name in ("title", "service", "description", "environment", "severity"):
        tag = re.search(rf'<(?:input|textarea|select)[^>]*name="{name}"[^>]*>', APP)
        assert tag and "required" in tag.group(0), name
    # Same single create call with the same payload keys; guided answers
    # are composed into those fields, never sent as new fields/endpoints.
    payload = APP[APP.index("PKApi.createIncident({"):]
    payload = payload[:payload.index("})")]
    for key in ("title", "service", "description", "environment", "severity",
                "occurred_at", "recent_change", "log_excerpt",
                "client_request_id"):
        assert f"{key}:" in payload, key
    assert "guided" not in payload
    assert "guided" not in API
    assert 'createIncident: (b) => post("/api/incidents", b)' in API


def test_every_guided_control_is_wired():
    assert 'id="guidedFillBtn"' in APP and '$("#guidedFillBtn").onclick' in APP
    assert 'id="guidedClearBtn"' in APP and '$("#guidedClearBtn").onclick' in APP
    # Both are type=button so they never submit the form by accident.
    assert APP.count('type="button" class="btn" id="guided') == 1
    assert APP.count('type="button" class="btn btn-ghost" id="guided') == 1
    # Submitting also composes, before FormData/validation read the form,
    # so employees who never press the fill button are still covered.
    submit = APP[APP.index('$("#incidentForm").onsubmit'):]
    assert submit.index("applyGuided(form)") < submit.index("new FormData(form)")
    assert 'id="guidedStatus" aria-live="polite"' in APP


def test_composition_targets_existing_fields_only():
    fn = compose_fn()
    for label in ("What I was doing: ", "What happened: ",
                  "When it started: ", "Anything changed recently: ",
                  "Guided intake answers:"):
        assert label in fn, label
    for target in ('set("title"', 'set("description"',
                   'set("recent_change"', 'set("log_excerpt"'):
        assert target in fn, target
    # Field limits come from the server-provided field_limits, and a
    # limit breach is reported rather than silently truncating evidence.
    for limit in ("description_or_symptoms", "log_excerpt", "log_lines",
                  "log_line", "limits.title"):
        assert limit in fn, limit
    assert "problems.push" in fn and "if (problems.length) return" in fn


def test_guided_text_never_reaches_innerhtml():
    fn = compose_fn()
    assert "innerHTML" not in fn
    assert ".value = text" in fn  # assigned as a value, never markup
    # Status feedback is textContent; no guided value is interpolated
    # into a template literal anywhere in the app.
    assert "el.textContent = msg" in APP
    assert "${guided" not in APP and "${res." not in APP.replace(
        "${res.filled", "")  # filled holds static labels only, via textContent


def test_guided_styles_are_flat_and_classic():
    block = CSS[CSS.index(".guided{"):CSS.index(".filters{")]
    for banned in ("gradient", "glow", "neon", "box-shadow", "backdrop-filter"):
        assert banned not in block, banned
    assert "var(--ax-border-strong)" in block
    assert ".form,.guided-grid{grid-template-columns:1fr}" in CSS


HARNESS = r"""
const assert = require("assert");
__COMPOSE__
const LIMITS = { title: 200, description_or_symptoms: 5000,
  recent_change: 2000, log_excerpt: 20000, log_lines: 200, log_line: 1000 };
function form(values) {
  const names = ["title", "description", "recent_change", "log_excerpt",
    "guided_doing", "guided_happened", "guided_started", "guided_changed",
    "guided_logs"];
  const elements = {};
  names.forEach((n) => elements[n] = { value: (values || {})[n] || "" });
  return { elements };
}
const v = (f, n) => f.elements[n].value;

// Empty guided section: existing flow untouched.
let f = form({ title: "Typed title", description: "Typed description" });
let r = composeGuidedIntake(f, LIMITS, null);
assert.strictEqual(r.empty, true);
assert.strictEqual(v(f, "description"), "Typed description");

// Full answers on a blank form compose into the existing fields.
f = form({ guided_doing: "Paying for an order",
  guided_happened: "Page went blank <script>alert(1)</script>",
  guided_started: "About 10 minutes ago",
  guided_changed: "New version this morning",
  guided_logs: "ERROR checkout failed" });
r = composeGuidedIntake(f, LIMITS, null);
assert.deepStrictEqual(r.problems, []);
assert.strictEqual(v(f, "title"), "Page went blank <script>alert(1)</script>");
assert.ok(v(f, "description").includes("What I was doing: Paying for an order"));
assert.ok(v(f, "description").includes("When it started: About 10 minutes ago"));
assert.strictEqual(v(f, "recent_change"), "New version this morning");
assert.strictEqual(v(f, "log_excerpt"), "ERROR checkout failed");

// Unchanged answers composed again (button, then submit): no duplicate.
const before = v(f, "description");
r = composeGuidedIntake(f, LIMITS, r.state);
assert.strictEqual(r.unchanged, true);
assert.strictEqual(v(f, "description"), before);

// Edited answer replaces the previously composed block and derived title.
f.elements.guided_happened.value = "Order disappeared completely";
r = composeGuidedIntake(f, LIMITS, r.state);
assert.strictEqual(v(f, "title"), "Order disappeared completely");
assert.ok(!v(f, "description").includes("Page went blank"));
assert.strictEqual(v(f, "description").split("Guided intake answers:").length, 2);

// Engineer-typed title/recent_change are never overwritten; the change
// answer falls back into the description, logs append to existing logs.
f = form({ title: "Checkout 500s", recent_change: "Deploy 25 minutes ago",
  description: "Users see errors.", log_excerpt: "WARN slow",
  guided_happened: "It broke", guided_changed: "Nothing I know of",
  guided_logs: "ERROR boom" });
r = composeGuidedIntake(f, LIMITS, null);
assert.strictEqual(v(f, "title"), "Checkout 500s");
assert.strictEqual(v(f, "recent_change"), "Deploy 25 minutes ago");
assert.ok(v(f, "description").startsWith("Users see errors."));
assert.ok(v(f, "description").includes(
  "Anything changed recently: Nothing I know of"));
assert.strictEqual(v(f, "log_excerpt"), "WARN slow\nERROR boom");

// Over-limit composition reports a problem and mutates nothing.
f = form({ description: "x".repeat(4990), guided_happened: "y".repeat(100) });
r = composeGuidedIntake(f, LIMITS, null);
assert.ok(r.problems.some((p) => p.field === "description"));
assert.strictEqual(v(f, "title"), "");
assert.strictEqual(v(f, "description").length, 4990);

// Too many pasted log lines: problem on the guided field, no mutation.
f = form({ guided_logs: Array(201).fill("line").join("\n") });
r = composeGuidedIntake(f, LIMITS, null);
assert.ok(r.problems.some((p) => p.field === "guided_logs"));
assert.strictEqual(v(f, "log_excerpt"), "");
console.log("guided intake composition OK");
"""


def test_composition_behaviour_if_node_available():
    node = shutil.which("node")
    if not node:
        return
    script = HARNESS.replace("__COMPOSE__", compose_fn())
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "guided intake composition OK" in proc.stdout
