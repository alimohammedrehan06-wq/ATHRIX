"""Formal classic design-system, contrast, responsive and chart checks.

No browser is available in this environment, so these are rigorous static
and geometry checks, NOT screenshot verification: WCAG contrast is computed
from the actual --ax-* tokens, tap targets / breakpoints / overflow rules
are asserted in the stylesheet, and the chart builders are executed in
Node against zero, missing, long-label, sparse and dense data.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

DIST = Path(__file__).resolve().parent.parent / "dist"
CSS = (DIST / "styles.css").read_text()
APP = (DIST / "app.js").read_text()
HTML = (DIST / "index.html").read_text()
TOKENS = dict(re.findall(r"(--ax-[a-z0-9-]+)\s*:\s*(#[0-9a-f]{6})", CSS))


def _luminance(hex_colour):
    h = hex_colour.lstrip("#")
    channels = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    channels = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
                for c in channels]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(fg, bg):
    a, b = _luminance(TOKENS[fg]), _luminance(TOKENS[bg])
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


# Every foreground/background pairing the UI actually renders text in.
TEXT_PAIRS = [
    ("--ax-text", "--ax-bg"), ("--ax-text", "--ax-surface"),
    ("--ax-text", "--ax-surface-2"), ("--ax-text", "--ax-elevated"),
    ("--ax-text", "--ax-input"), ("--ax-text", "--ax-code-bg"),
    ("--ax-text-2", "--ax-bg"), ("--ax-text-2", "--ax-surface"),
    ("--ax-text-2", "--ax-surface-2"), ("--ax-text-2", "--ax-elevated"),
    ("--ax-text-3", "--ax-surface"), ("--ax-text-3", "--ax-surface-2"),
    ("--ax-placeholder", "--ax-input"),
    ("--ax-accent", "--ax-bg"), ("--ax-accent", "--ax-surface"),
    ("--ax-accent", "--ax-surface-2"), ("--ax-accent-ink", "--ax-accent"),
    ("--ax-accent-ink", "--ax-accent-hover"), ("--ax-info", "--ax-input"),
    ("--ax-success", "--ax-success-bg"), ("--ax-danger", "--ax-danger-bg"),
    ("--ax-warning", "--ax-warning-bg"), ("--ax-info", "--ax-info-bg"),
    ("--ax-violet", "--ax-violet-bg"), ("--ax-neutral", "--ax-surface-2"),
    ("--ax-unspecified", "--ax-surface-2"),
    ("--ax-success-ink", "--ax-success-bg"),
    ("--ax-danger-ink", "--ax-danger-bg"),
    ("--ax-warning-ink", "--ax-warning-bg"),
    ("--ax-danger", "--ax-code-bg"), ("--ax-warning", "--ax-code-bg"),
    # formal palette: navy primary actions, burgundy accent, ledger rows
    ("--ax-accent-ink", "--ax-accent-2"),
    ("--ax-accent-ink", "--ax-accent-2-hover"),
    ("--ax-accent-2", "--ax-bg"), ("--ax-accent-2", "--ax-surface"),
    ("--ax-accent-2", "--ax-surface-2"), ("--ax-accent", "--ax-accent-bg"),
    ("--ax-text", "--ax-accent-bg"), ("--ax-text", "--ax-info-bg"),
    ("--ax-text-3", "--ax-bg"), ("--ax-danger", "--ax-surface"),
    ("--ax-danger", "--ax-bg"), ("--ax-neutral", "--ax-bg"),
    ("--ax-unspecified", "--ax-bg"),
]


@pytest.mark.parametrize("fg,bg", TEXT_PAIRS)
def test_text_contrast_at_least_aa(fg, bg):
    assert contrast(fg, bg) >= 4.5, f"{fg} on {bg} = {contrast(fg, bg):.2f}"


def test_operable_borders_focus_and_bars_at_least_3_to_1():
    for bg in ("--ax-bg", "--ax-surface", "--ax-surface-2", "--ax-input"):
        assert contrast("--ax-border-strong", bg) >= 3.0, bg
        assert contrast("--ax-focus", bg) >= 3.0, bg
    for bar in ("--ax-accent", "--ax-accent-2", "--ax-info", "--ax-success",
                "--ax-danger", "--ax-warning", "--ax-violet", "--ax-neutral",
                "--ax-unspecified"):
        assert contrast(bar, "--ax-surface") >= 3.0, bar
        assert contrast(bar, "--ax-track") >= 3.0, bar


def test_outcome_states_are_visually_distinct_and_text_labelled():
    hues = set()
    for state in ("suggested", "attempted", "verified_successful",
                  "failed", "inconclusive"):
        rule = re.search(rf"\.outcome-{state}\{{([^}}]+)\}}", CSS).group(1)
        hues.add(re.search(r"color:var\((--ax-[a-z-]+)\)", rule).group(1))
    assert len(hues) == 5  # inconclusive is not a shade of success/failure
    assert "outcome-sym" in APP and "outcomeLabel" in APP  # symbol + text


def test_no_external_fonts_cdn_or_decorative_charts():
    assert "url(" not in CSS and "@import" not in CSS and "@font-face" not in CSS
    assert "http://" not in CSS + APP and "https://" not in CSS + APP
    assert "system-ui" in CSS
    for banned in ("gauge", "perspective", "rotateX", "conic-gradient"):
        assert banned not in CSS + APP


def test_formal_classic_light_palette():
    # Light warm paper, not a dark theme: background luminance is high and
    # the browser chrome colour matches it exactly.
    assert _luminance(TOKENS["--ax-bg"]) > 0.8
    assert _luminance(TOKENS["--ax-surface"]) > 0.85
    assert f'content="{TOKENS["--ax-bg"]}"' in HTML  # theme-color
    # Deep navy carries primary actions/headings; muted burgundy is the
    # sparing accent. Channel order pins the hues, not just the hexes.
    navy = TOKENS["--ax-accent-2"].lstrip("#")
    burgundy = TOKENS["--ax-accent"].lstrip("#")
    assert int(navy[4:6], 16) > int(navy[0:2], 16)       # blue-dominant
    assert int(burgundy[0:2], 16) > int(burgundy[4:6], 16)  # red-dominant
    assert _luminance(TOKENS["--ax-accent"]) < 0.1       # muted, not bright
    # Serif display headings over the system sans body.
    assert 'Georgia,"Times New Roman"' in CSS
    for heading in ("h1", "h2", "h3"):
        rule = re.search(rf"(?m)^{heading}\{{([^}}]+)\}}", CSS).group(1)
        assert "font-family:var(--ax-font-serif)" in rule, heading
    assert "system-ui" in CSS
    # Flat colour only: no gradient fills, glow, neon or blurred panels
    # anywhere in the stylesheet or the chart code.
    for banned in ("gradient", "glow", "neon", "radial", "backdrop-filter",
                   "blur(", "cyan", "electric"):
        assert banned not in (CSS + APP).lower(), banned
    # Small formal radii (2-4px) on every radius token.
    for token in ("--ax-radius", "--ax-radius-sm", "--ax-radius-xs"):
        value = int(re.search(rf"{token}:(\d+)px", CSS).group(1))
        assert 2 <= value <= 4, token
    # The mock/simulated banner stays unmissable but formal: cream ground,
    # dark ochre ink (contrast-checked above), ruled top and bottom.
    banner = re.search(r"\.banner\{([^}]+)\}", CSS).group(1)
    assert "background:var(--ax-warning-bg)" in banner
    assert "color:var(--ax-warning-ink)" in banner
    assert "double" in banner


def test_responsive_tap_targets_and_overflow_rules():
    for bp in ("1180px", "1080px", "860px", "700px", "560px"):
        assert f"max-width:{bp}" in CSS, bp
    assert "--ax-tap:44px" in CSS
    assert CSS.count("min-height:var(--ax-tap)") >= 8
    assert "density-compact" in CSS and "--ax-tap:3" not in CSS  # compact keeps 44px
    assert "overflow-x:auto" in CSS          # tables and time series scroll
    assert "overflow-wrap:anywhere" in CSS   # long titles/logs/IDs wrap
    assert "visibility:hidden" in CSS        # closed mobile nav is unfocusable
    assert "prefers-reduced-motion" in CSS and "body.reduced-motion" in CSS
    assert "color-scheme:light" in CSS and "color-scheme:dark" not in CSS
    assert "max-height:calc(100vh" in CSS    # dialogs never clip off-screen
    assert ":focus-visible{outline:3px" in CSS


def test_every_markup_component_has_styles():
    for cls in ("sidebar", "topbar", "brand-mark", "card", "metric", "btn-primary",
                "btn-ghost", "btn-danger", "badge", "pill", "alert-error",
                "alert-warning", "alert-info", "empty", "loading", "skeleton",
                "toast", "toast-close", "table-wrap", "pagination", "filters",
                "chart-bars", "chart-track", "chart-scroll", "timeline", "logs",
                "facts", "donot", "scenario", "auth-wrap", "nav-scrim",
                "skip-link", "breadcrumb", "field-spacer", "check", "icon"):
        assert f".{cls}" in CSS, cls
    assert "dialog::backdrop" in CSS and "summary{" in CSS.replace(" ", "")


def test_usability_fixes_stay_fixed():
    assert "label>&nbsp;" not in APP            # no empty labels
    assert 'aria-describedby' in APP            # hints tied to inputs
    assert 'e.key === "Escape"' in APP          # mobile nav closes on Escape
    assert "skipLink" in APP                    # #main never hijacks the router
    assert '$("#od-cancel").focus()' in APP     # dialog lands on the safe control
    assert 'class="logs" tabindex="0"' in APP   # logs keyboard-scrollable
    assert "Dismiss notification" in APP
    assert APP.count("<caption") >= 4
    assert 'skeleton' in HTML and 'theme-color' in HTML


HARNESS = r"""
import fs from 'node:fs'; import vm from 'node:vm'; import assert from 'node:assert';
const el = () => ({classList:{toggle(){},contains:()=>false}, addEventListener(){},
  setAttribute(){}, focus(){}, scrollIntoView(){}});
const ctx = {console, setTimeout,
  localStorage:{getItem:()=>null,setItem(){}},
  document:{body:el(), querySelector:()=>el(), querySelectorAll:()=>[], getElementById:()=>null},
  window:{addEventListener(){}},
  PKApi:{setUnauthorizedHandler(){}, hasToken:()=>false,
         config:()=>new Promise(()=>{})}};
vm.createContext(ctx);
let app = fs.readFileSync(process.argv[2], 'utf8');
app += '\n;globalThis.__t={barChart,volumeChart,volumeRows,withOther,outcomeBadge,BAR_COLOURS};';
vm.runInContext(app, ctx);
const {barChart, volumeChart, volumeRows, withOther, outcomeBadge, BAR_COLOURS} = ctx.__t;
let n = 0; const ok = (c, m) => { assert.ok(c, m); n++; };

// category bars: exact, zero-based, untruncated, escaped
let h = barChart('By component', [{key:'a',label:'Payments',value:4},
  {key:'b',label:'Search',value:2},{key:'c',label:'Cache',value:0}], 'incidents', 'note');
ok(h.includes(' w100"') && h.includes(' w50"'), 'linear from zero (CSP-safe width classes)');
ok(h.includes('linear scale from 0 to 4') && h.includes('Payments: 4; Search: 2; Cache: 0'), 'unit/scale/summary');
ok(h.includes('title="Payments: 4 incidents"') && h.includes('Data table'), 'tooltip + table');
ok(!h.includes('<svg'), 'HTML bars cannot shrink labels on a phone');
const long = 'A-very-long-component-name-that-must-never-be-truncated-payments-gateway';
h = barChart('T', [{key:'x',label:long,value:1}], 'incidents');
ok(h.includes(long), 'long label kept whole');
h = barChart('T', [{key:'x',label:'<script>alert(1)</script>',value:1}], 'incidents');
ok(!h.includes('<script>') && h.includes('&lt;script&gt;'), 'chart labels escaped');
// zero and missing are different answers
h = barChart('T', [{key:'failed',label:'Failed',value:0}], 'actions');
ok(h.includes('every value is zero') && h.includes('Failed'), 'all-zero keeps categories');
h = barChart('T', [{key:'x',label:'Unknown',value:null}], 'actions');
ok(h.includes('not recorded') && !h.includes('Unknown: 0'), 'missing is not zero');
ok(barChart('T', [], 'actions').includes('No data to chart'), 'empty state');
ok(withOther([{key:'a',label:'A',value:2}], 5)[1].value === 3, 'unknown records surfaced');
ok(withOther([{key:'a',label:'A',value:5}], 5).length === 1, 'no phantom other row');
ok(new Set(['suggested','attempted','verified_successful','failed','inconclusive']
  .map(k => BAR_COLOURS[k])).size === 5, 'five distinct outcome hues');
ok(Object.values(BAR_COLOURS).every(v => v.startsWith('var(--ax-')), 'chart colours are tokens');
ok(outcomeBadge('failed','temporary').includes('Failed (raw: temporary)'), 'temporary stays failed');

// time series: gaps kept, integer axis, bounded height
const inc = d => ({occurred_at: d + 'T10:00:00Z'});
let vol = volumeRows([inc('2026-12-01'), inc('2026-12-01'), inc('2026-12-05')]);
h = volumeChart('Volume', vol, 'incidents', 'note');
ok(vol.rows.length === 5 && vol.rows[1].value === 0, 'zero days kept');
ok((h.match(/class="col"/g) || []).length === 2, 'no column invented for a zero day');
ok((h.match(/<title>2026-12-/g) || []).length === 5, 'exact tooltip per period');
ok(h.includes('3 period(s) with none') && h.includes('not a trend'), 'honest summary');
ok(h.includes('y-axis from 0 to 2') && h.includes('role="img"'), 'axis + text alternative');
ok(h.includes('1 Dec') && h.includes('Data table'), 'readable date labels');
h = volumeChart('Volume', volumeRows([], '2026-01-01', '2026-03-04'), 'incidents');
ok(h.includes('height="232"'), 'dense series stays one readable chart, not a 2000px list');
ok(h.includes('Every period is zero'), 'all-zero range said plainly');
h = volumeChart('Volume', volumeRows([inc('2026-01-15'), inc('2026-09-15')]), 'incidents');
ok(h.includes('by month') && h.includes('Jan 2026'), 'monthly grouping labelled');
ok(volumeChart('V', {rows:[], rangeText:'no dated incidents'}, 'incidents')
  .includes('No dated'), 'no dates, no chart');
h = volumeChart('V', volumeRows([inc('2026-12-16')]), 'incidents');
ok(h.includes('1 incidents across 1 period'), 'single record, small sample');
console.log('CHART-CHECKS', n);
"""


def test_chart_geometry_and_honesty_in_node(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node unavailable")
    harness = tmp_path / "charts.mjs"
    harness.write_text(HARNESS)
    out = subprocess.run([node, str(harness), str(DIST / "app.js")],
                         capture_output=True, text=True, check=True)
    assert "CHART-CHECKS 25" in out.stdout, out.stdout
