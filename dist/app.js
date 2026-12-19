"use strict";
/* ATHRIX SPA (Role A) — hash routing, so refresh/back work with no
   rewrites. Data discipline (docs/API_CONTRACT.md): /api/config + one
   consolidated /api/bootstrap are loaded once and
   reused for dashboard, history, analytics, Memory Centre lists and
   incident basics. Analysis/recall/reflect/risk/benchmark run only on
   explicit user action. No polling, no parallel data calls. Every
   dynamic value is escaped before it touches innerHTML. */
const esc = (s) => String(s ?? "").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const $ = (s, r) => (r || document).querySelector(s);
const $$ = (s, r) => [...(r || document).querySelectorAll(s)];

const state = {
  config: null, boot: null, routeSeq: 0,
  analysisCache: new Map(), // incident id -> {analysis, diagnosis, compare}
  history: { q: "", status: "", severity: "", service: "", environment: "",
             workflow_stage: "", from: "", to: "", sort: "updated", dir: -1, page: 1 },
  notificationsUnread: null, // null = not loaded yet; bootstrap may seed it
  analytics: { from: "", to: "" },
  newRequestId: null, scenarioRequestIds: {},
  outcomeRequestIds: {}, // incident id -> stable id until that outcome succeeds
  retainEvidence: new Map(), // incident id -> last outcome retain result, shown on screen
  prefs: (() => { try { const p = JSON.parse(localStorage.getItem("projectk_prefs") || "{}");
      return { density: p.density === "compact" ? "compact" : "comfortable",
               reducedMotion: !!p.reducedMotion }; }
                  catch (e) { return {}; } })(),
};
const cfg = () => state.config || {};
const boot = () => state.boot || { incidents: [], memories: [], notes: [], actions: [], timeline: [] };
const sameId = (a, b) => String(a) === String(b);

function applyPrefs() {
  document.body.classList.toggle("density-compact", state.prefs.density === "compact");
  document.body.classList.toggle("reduced-motion", !!state.prefs.reducedMotion);
}
function savePrefs() { localStorage.setItem("projectk_prefs", JSON.stringify(state.prefs)); applyPrefs(); }

function toast(msg, kind) {
  const t = document.createElement("div");
  t.className = "toast" + (kind === "error" ? " toast-error" : "");
  const text = document.createElement("span");
  text.textContent = msg; // never innerHTML: messages can carry record text
  const close = document.createElement("button");
  close.className = "toast-close"; close.textContent = "✕";
  close.setAttribute("aria-label", "Dismiss notification");
  close.onclick = () => t.remove();
  t.appendChild(text); t.appendChild(close);
  $("#toasts").appendChild(t);
  setTimeout(() => {
    const hadFocus = document.activeElement === close;
    t.remove();
    if (hadFocus) { const main = $("#main"); if (main) main.focus({ preventScroll: true }); }
  }, kind === "error" ? 12000 : 6000);
}

/* One inline-SVG icon set (Role B): same 24px grid, stroke and caps for
   every icon, no CDN or icon font. Icons are decorative — every control
   also has a text label, so nothing is icon-only. */
const ICON_PATHS = {
  brand: '<path d="M5 20L12 4l7 16M8.2 14.5h7.6"/>'  /* ATHRIX "A" monogram */,
  overview: '<rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="8" rx="2"/><rect x="3" y="13" width="8" height="8" rx="2"/><rect x="13" y="13" width="8" height="8" rx="2"/>',
  new: '<circle cx="12" cy="12" r="9"/><path d="M12 8v8M8 12h8"/>',
  history: '<path d="M4 6h16M4 12h16M4 18h10"/>',
  memory: '<ellipse cx="12" cy="5.5" rx="8" ry="2.8"/><path d="M4 5.5v13c0 1.5 3.6 2.8 8 2.8s8-1.3 8-2.8v-13"/><path d="M4 12c0 1.5 3.6 2.8 8 2.8s8-1.3 8-2.8"/>',
  analytics: '<path d="M4 20V10M10 20V4M16 20v-8M21 20H3"/>',
  tools: '<path d="M12 3l7 3v5c0 4.6-3 7.6-7 9-4-1.4-7-4.4-7-9V6z"/><path d="M9 12l2 2 4-4"/>',
  settings: '<path d="M4 8h10M18 8h2M4 16h4M12 16h8"/><circle cx="16" cy="8" r="2.2"/><circle cx="10" cy="16" r="2.2"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.2A2.6 2.6 0 1 1 12 12.5v1.5"/><path d="M12 17.2h.01"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  alert: '<path d="M12 4L2.8 20h18.4z"/><path d="M12 10v4.5M12 17.4h.01"/>',
  command: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="3.2"/><path d="M12 3.5v3M12 17.5v3M3.5 12h3M17.5 12h3"/>',
  intelligence: '<circle cx="6" cy="6" r="2.6"/><circle cx="18" cy="8" r="2.6"/><circle cx="10" cy="18" r="2.6"/><path d="M8.3 7.2l7 .5M7.2 8.4l1.8 7M16.4 10.2l-4.2 5.6"/>',
  runbooks: '<path d="M5 4h13a1 1 0 0 1 1 1v15H6a1 1 0 0 1-1-1z"/><path d="M5 16.5A1.5 1.5 0 0 1 6.5 15H19"/><path d="M9 8h6M9 11h4"/>',
  integrations: '<path d="M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0z"/><path d="M12 17v4"/>',
  bell: '<path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 3h-15z"/><path d="M10 21a2.2 2.2 0 0 0 4 0"/>',
};
const icon = (name) => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${ICON_PATHS[name] || ""}</svg>`;
const requestIdOf = (e) => (e && (e.requestId || e.request_id)) || null;
function errorMessage(e) {
  const id = requestIdOf(e);
  return ((e && e.message) || "Unknown error.") + (id ? ` Request ID: ${id}` : "");
}
function errorHtml(e) {
  const fields = (e && e.fieldErrors && e.fieldErrors.length)
    ? `<ul>${e.fieldErrors.map((f) => `<li><b>${esc(f.field)}</b>: ${esc(f.message)}</li>`).join("")}</ul>` : "";
  const id = requestIdOf(e);
  const memoryDown = e && (e.errorType === "memory_unavailable" || e.error_type === "memory_unavailable");
  const heading = memoryDown
    ? (cfg().is_hindsight ? "Hindsight unavailable — memory features did not run."
      : "Memory provider unavailable (mock — NOT Hindsight).")
    : "That did not work — nothing was invented in its place.";
  return `<div class="alert alert-error" role="alert"><b>${esc(heading)}</b>
    <p>${esc((e && e.message) || "Unknown error.")}</p>
    ${memoryDown ? `<p>No fake fallback, recalled memory or success has been substituted.
      Structured incident records already on this page are unaffected.</p>` : ""}
    ${e && e.operation ? `<p>Failed operation: <code>${esc(e.operation)}</code></p>` : ""}
    ${id ? `<p>Request ID (plain text, copyable): <code class="copyable">${esc(id)}</code></p>` : ""}
    ${fields}</div>`;
}
/* A degraded part of an otherwise usable response (reflection, LLM):
   named as partial, with the rest of the evidence kept on screen. */
function partialErrorHtml(label, err) {
  if (!err) return "";
  const detail = typeof err === "string" ? err : (err.detail || err.message || "not reported");
  const id = requestIdOf(err);
  return `<div class="alert alert-warning" role="status"><b>Partial result — ${esc(label)} unavailable:</b>
    ${esc(detail)} The evidence shown elsewhere on this page is still usable.
    ${id ? `<br>Request ID: <code class="copyable">${esc(id)}</code>` : ""}</div>`;
}
function showError(el, e) { if (el) el.innerHTML = errorHtml(e); }

const MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
function fmtTime(iso) {
  if (!iso) return "not recorded";
  const d = new Date(iso);
  if (isNaN(d)) return String(iso);
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}, ${p(d.getUTCHours())}:${p(d.getUTCMinutes())} UTC`;
}
const dayOf = (iso) => (iso && /^\d{4}-\d{2}-\d{2}/.test(iso)) ? iso.slice(0, 10) : null;
const titleCase = (s) => String(s || "unspecified").replaceAll("_", " ")
  .replace(/\b\w/g, (c) => c.toUpperCase());

function outcomeLabel(stateId, raw, label) {
  const known = (cfg().outcome_states || []).find((o) => o.id === stateId);
  const text = label || (known && known.label) || titleCase(stateId || "unknown");
  return raw === "temporary" ? `${text} (raw: temporary)` : text;
}
function outcomeBadge(stateId, raw, label) {
  const ok = ["suggested","attempted","verified_successful","failed","inconclusive"].includes(stateId);
  const sym = { suggested: "◇", attempted: "◐", verified_successful: "✓",
    failed: "✕", inconclusive: "?" }[stateId] || "?";
  return `<span class="outcome outcome-${ok ? esc(stateId) : "inconclusive"}"><span class="outcome-sym" aria-hidden="true">${sym}</span>${esc(outcomeLabel(stateId, raw, label))}</span>`;
}
const sevBadge = (s) => `<span class="badge sev-${esc(["critical","high","medium","low"].includes(s) ? s : "unspecified")}">Severity: ${esc(titleCase(s))}</span>`;
const statusBadge = (s) => `<span class="badge badge-${s === "resolved" ? "resolved" : "open"}">Status: ${esc(titleCase(s))}</span>`;
const simBadge = (sim) => sim ? `<span class="badge badge-sim">Simulated</span>` : "";
const isSeedMemory = (m) => String(m.source || "").startsWith("seed");
const isSimulatedIncident = (i) => i.environment === "simulated" || (i.scenario_id && i.scenario_id !== "custom");
const incidentLink = (i) => `#/incident/${encodeURIComponent(i.id)}`;

/* ---------- on-screen evidence helpers (PDF Sections 5-6) ----------
   Every new backend field is optional here: old or partial payloads render
   an honest "not reported" instead of crashing, and every value is escaped.
   Only whitelisted fields are ever shown, so a key can never reach the page
   even if a payload unexpectedly carried one. */
function textItems(value) {
  if (value == null || value === "") return [];
  if (Array.isArray(value)) return value.flatMap(textItems);
  if (typeof value === "object") {
    const picked = value.text || value.summary || value.lead || value.action_text
      || value.title || value.detail || value.description;
    return picked ? textItems(picked) : [];
  }
  return [String(value)];
}
function textListHtml(label, value) {
  const items = textItems(value);
  if (!items.length) return "";
  return items.length === 1
    ? `<p><b>${esc(label)}:</b> ${esc(items[0])}</p>`
    : `<p><b>${esc(label)}:</b></p><ul>${items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
}
/* Suggestions and hypotheses are investigation leads: why they may be
   relevant, and what evidence is still missing, travel with them. */
function leadDetailsHtml(item) {
  if (!item || typeof item !== "object") return "";
  return textListHtml("Why this may be relevant", item.why_relevant)
    + textListHtml("Missing evidence", item.missing_evidence);
}
/* Traceability: link a source id only when that record is actually loaded,
   otherwise show the plain reference rather than a dead link. */
function sourceRefHtml(x) {
  if (x == null || x === "") return "";
  if (typeof x === "object") {
    const parts = [];
    const mem = x.memory_id || x.memory_key || x.incident
      || (typeof x.id === "string" ? x.id : null);
    const incId = x.source_incident_id ?? x.incident_id
      ?? (typeof x.id === "number" ? x.id : null);
    if (mem) parts.push(sourceRefHtml(String(mem)));
    if (incId != null) parts.push(sourceRefHtml(incId));
    return parts.filter(Boolean).join(" · ")
      || `<code>${esc(x.id ?? "source not reported")}</code>`;
  }
  if (typeof x === "number" || /^\d+$/.test(String(x))) {
    return boot().incidents.some((i) => sameId(i.id, x))
      ? `<a href="#/incident/${encodeURIComponent(x)}">incident #${esc(x)}</a>`
      : `<code>incident #${esc(x)}</code>`;
  }
  return boot().memories.some((m) => sameId(m.id, x))
    ? `<a href="#/memory-item/${encodeURIComponent(x)}"><code>${esc(x)}</code></a>`
    : `<code>${esc(x)}</code>`;
}
function sourceIdsOf(obj) {
  if (!obj || typeof obj !== "object") return [];
  const out = [], seen = new Set();
  ["source_memory_ids", "memory_ids", "memory_keys", "source_incident_ids",
   "incident_ids", "source_ids", "based_on", "sources", "evidence_incidents",
   "supporting_incidents"].forEach((k) => {
    const v = obj[k];
    (Array.isArray(v) ? v : v == null ? [] : [v]).forEach((x) => {
      const key = typeof x === "object" ? JSON.stringify(x) : String(x);
      if (!seen.has(key)) { seen.add(key); out.push(x); }
    });
  });
  if (Array.isArray(obj.memories)) obj.memories.forEach((x) => {
    if (typeof x !== "number" && !seen.has(String(x && x.id ? x.id : x))) out.push(x);
  });
  return out;
}
const sourceListHtml = (label, ids) => (ids && ids.length)
  ? `<p class="mut">${esc(label)}: ${ids.map(sourceRefHtml).filter(Boolean).join(", ")}</p>` : "";
/* Audit history: who, where the payload carries an actor. */
function actorText(x) {
  if (!x) return "";
  const name = x.actor_name || x.created_by_name || x.user_name || x.confirmed_by_name
    || (typeof x.actor === "string" ? x.actor : null);
  if (name) return ` · by ${name}`;
  return x.user_id != null ? ` · by user #${x.user_id}` : "";
}

/* LLM state, honestly degraded. The core evidence workflow never depends
   on it, and an "ok" result is reasoning over evidence, not facts. */
function llmHtml(llm) {
  if (!llm || typeof llm !== "object") {
    return `<section class="card"><h2>LLM reasoning</h2>
      <div class="alert alert-warning" role="status"><b>LLM status not reported</b> by this
      backend response. The structured facts, recalled memories and suggestions on this
      page are the core evidence and remain usable without it.</div></section>`;
  }
  const status = String(llm.status || "unknown").toLowerCase();
  const meta = [llm.provider ? `provider ${llm.provider}` : "",
    llm.model ? `model ${llm.model}` : ""].filter(Boolean).join(" · ");
  if (status !== "ok") {
    const label = { disabled: "LLM disabled", unavailable: "LLM unavailable",
      invalid_output: "LLM output rejected as invalid", invalid: "LLM output rejected as invalid" }[status]
      || `LLM status: ${status}`;
    return `<section class="card"><h2>LLM reasoning</h2>
      <div class="alert alert-warning" role="status"><b>Degraded — ${esc(label)}.</b>
      ${llm.note ? esc(llm.note) : "No LLM reasoning is shown rather than a guessed one."}
      ${meta ? `<br><span class="mut">${esc(meta)}</span>` : ""}
      <br>The core workflow still works: structured facts, recalled memories, suggestions
      and engineer confirmation above and below do not depend on the LLM.</div></section>`;
  }
  const leads = Array.isArray(llm.leads) ? llm.leads : textItems(llm.leads);
  return `<section class="card"><h2>LLM reasoning over the evidence</h2>
    <p class="hint">Generated reasoning, <b>not facts and not a confirmed cause</b> — an engineer
    checks it against the current evidence. No automatic remediation follows from it.
    ${meta ? esc(meta) + "." : ""}</p>
    ${typeof llm.summary === "string" && llm.summary ? `<p>${esc(llm.summary)}</p>` : ""}
    ${leads.length ? `<h3>Investigation leads</h3><ul>${leads.map((lead) =>
      `<li>${esc(textItems(lead)[0] || "Lead text not reported")}${leadDetailsHtml(lead)}</li>`).join("")}</ul>` : ""}
    ${textListHtml("Missing evidence", llm.missing_evidence)}
    ${sourceListHtml("Cited source incidents / memories", llm.cited_incident_ids || [])}
    ${llm.note ? `<p class="hint">${esc(llm.note)}</p>` : ""}</section>`;
}

/* The retain result, on screen (PDF Section 6): reference, timestamp and
   provider, with mock unmistakably NOT Hindsight. A Hindsight document or
   bank reference is shown only for a result the backend marks real. */
function retainEvidenceHtml(retain, memory, duplicate) {
  retain = retain || {}; memory = memory || {};
  const real = retain.is_hindsight === true;
  const ref = retain.reference || retain.memory_id || memory.id || null;
  if (retain.retained === false) {
    return `<div class="alert alert-warning" role="status"><b>Not retained as memory.</b>
      ${esc(retain.note || "The backend did not retain this record, so no memory reference is claimed.")}</div>`;
  }
  return `<div class="alert ${real ? "alert-success" : "alert-warning"}" role="status"
      aria-label="Retain evidence">
    <b>${real ? "Retain evidence — Hindsight" : "Retain evidence — mock, NOT Hindsight"}</b>
    ${duplicate ? `<p><b>Duplicate submission recognised.</b> The backend returned the
      existing record below; no second memory was created.</p>` : ""}
    <dl class="facts">
      <dt>Memory reference</dt><dd>${ref ? `<code class="copyable">${esc(ref)}</code>` : "not reported"}</dd>
      <dt>Retained at</dt><dd>${retain.retained_at ? esc(fmtTime(retain.retained_at)) : "not reported by this response"}</dd>
      <dt>Provider</dt><dd>${esc(retain.provider || "not reported")}${real ? "" : " — NOT Hindsight"}</dd>
      ${memory.outcome_state ? `<dt>Outcome</dt><dd>${outcomeBadge(memory.outcome_state, memory.outcome, memory.outcome_label)}</dd>` : ""}
      ${memory.confirmed_by_name ? `<dt>Confirmed by</dt><dd>${esc(memory.confirmed_by_name)} · ${esc(fmtTime(memory.confirmed_at))}</dd>` : ""}
      ${memory.source_incident_id != null ? `<dt>Source incident</dt><dd>${sourceRefHtml(memory.source_incident_id)}</dd>` : ""}
      ${real && retain.document_id ? `<dt>Hindsight document</dt><dd><code class="copyable">${esc(retain.document_id)}</code></dd>` : ""}
      ${real && retain.bank_id ? `<dt>Hindsight bank</dt><dd><code class="copyable">${esc(retain.bank_id)}</code></dd>` : ""}
    </dl>
    ${real ? (retain.document_id || retain.bank_id ? "" : `<p class="hint">No document/bank reference was returned, so none is invented.</p>`)
      : `<p>No Hindsight call, document or bank exists for this mock result. The structured
         record is real and persists in local SQLite; mock TF-IDF only recomputes from
         stored records and is NOT Hindsight.</p>`}
    ${retain.note ? `<p class="hint">${esc(retain.note)}</p>` : ""}</div>`;
}

/* Persistence, explained without claiming a live check that has not run. */
function persistenceHtml() {
  const c = cfg(), real = !!c.is_hindsight;
  return `<section class="card"><h2>Persistence check — fresh session vs restart</h2>
    <p>Current mode: <b>local SQLite data (real, persistent on this machine)</b>,
    <b>${real ? "Hindsight memory (configured)" : "mock TF-IDF memory — NOT Hindsight"}</b>.
    Configured is not verified, and this panel is an explanation, not live verification.</p>
    <ul>
      <li><b>Fresh session</b> (sign out and back in, same backend): structured records
        are still there, because they live in the local SQLite database, not in this browser.</li>
      <li><b>Backend restart:</b> ${real
        ? "SQLite records survive a restart, and the per-organisation Hindsight bank is designed to survive too; only process-local session activity resets."
        : "SQLite records survive a restart, and mock TF-IDF recomputes from those stored records — but there is no Hindsight bank, so a restart check in mock mode proves nothing about Hindsight. Only process-local session activity resets."}</li>
      <li><b>By design:</b> SQLite holds incidents, actions and audit history; Hindsight,
      when enabled, holds the retained experience. SQLite is not a memory substitute, and
      neither remote claim is verified here.</li>
    </ul>
    <p><b>To check it for real</b> (no automatic calls are made for you):</p>
    <ol><li>Confirm an outcome and note the memory reference and timestamp shown on the incident.</li>
    <li>Restart the backend, then sign back in.</li>
    <li>Open the Memory Centre, find that reference, then run one explicit Recall for a
    differently worded incident and compare the source link and outcome label.</li></ol>
    <p class="hint">Structured SQLite persistence is covered by the local test suite; only
    completing that sequence in Hindsight mode verifies Hindsight persistence.
    It has not been verified live from this UI, and no screenshot or metric here pretends otherwise.</p>
  </section>`;
}

/* Reflect with traceability: counts stay counts, recurring and
   non-repeated are kept apart, and source ids link back where loaded. */
function reflectHtml(r) {
  r = r || {};
  const p = r.observed_patterns || {}, it = r.interpretation || {};
  const list = (obj) => Object.entries(obj || {}).map(([k, v]) => `<li>${esc(k)}: ${esc(v)}</li>`).join("") || "<li>None</li>";
  const arcList = (rows) => (rows || []).map((row) => {
    if (!row || typeof row !== "object") return `<li>${esc(row)}</li>`;
    const count = typeof row.memories === "number" ? row.memories
      : Array.isArray(row.memories) ? row.memories.length : row.count;
    const ids = sourceIdsOf(row);
    return `<li><b>${esc(row.arc || row.pattern || row.name || "pattern")}</b>${count != null ? `: ${esc(count)} memories` : ""}
      ${ids.length ? `<br><span class="mut">Source memories / incidents: ${ids.map(sourceRefHtml).filter(Boolean).join(", ")}</span>`
        : `<br><span class="mut">Source ids not returned for this pattern.</span>`}</li>`;
  }).join("");
  const nonRepeated = p.non_repeated_arcs || p.non_repeated || p.singleton_arcs || p.singletons;
  const basedOn = sourceIdsOf(it);
  return `
    <p class="mut">Provider ${esc(r.provider || "not reported")}${r.is_hindsight ? "" : " — NOT Hindsight"} ·
      ${esc(r.memories_in_bank ?? "—")} memories (${esc(r.simulated_memories ?? "—")} simulated).</p>
    ${partialErrorHtml("reflection", r.reflect_error || r.error)}
    <div class="grid">
      <div class="memory-card"><h3>Observed patterns (counts)</h3>
        <p class="hint">${esc(p.source || "")}</p>
        <b>Recurring patterns (repeated)</b>
        <ul>${arcList(p.recurring_arcs) || "<li>None recurring yet — nothing has repeated enough to call a pattern.</li>"}</ul>
        <b>Non-repeated</b>
        ${Array.isArray(nonRepeated)
          ? `<ul>${arcList(nonRepeated) || "<li>None reported.</li>"}</ul>`
          : `<p class="mut">The backend did not return a separate non-repeated list, so
             single occurrences are not dressed up as patterns here.</p>`}
        <b>By component</b><ul>${list(p.by_service)}</ul>
        <b>By outcome state</b><ul>${list(p.by_outcome_state)}</ul>
        <b>By raw outcome</b><ul>${list(p.by_raw_outcome)}</ul></div>
      <div class="memory-card"><h3>Interpretation</h3>
        <p class="hint">${esc(it.label || "")} · ${esc(it.note || "")}</p>
        <p>${esc(it.text || "No interpretation text returned.")}</p>
        ${basedOn.length ? sourceListHtml("Based on (traceable sources)", basedOn)
          : `<p class="mut">No source ids were returned for this interpretation, so it cannot be traced further here.</p>`}
        <p class="hint">An interpretation is not verified fact, and counts are not causation.</p></div>
    </div>`;
}

function counts(rows, keyFn) {
  const m = new Map();
  rows.forEach((r) => { const k = keyFn(r); if (k != null && k !== "") m.set(k, (m.get(k) || 0) + 1); });
  return m;
}
/* Chart colours ARE the design tokens (dist/styles.css), so a bar, a badge
   and an alert can never drift apart. One hue = one meaning, app-wide, in
   the formal muted palette: navy suggested/medium, ochre attempted/high,
   forest verified, brick red failed/critical, muted plum inconclusive,
   slate low/unspecified. Uncategorised bars default to navy. */
const BAR_COLOURS = { critical: "var(--ax-danger)", high: "var(--ax-warning)",
  medium: "var(--ax-info)", low: "var(--ax-neutral)", unspecified: "var(--ax-unspecified)",
  verified_successful: "var(--ax-success)", failed: "var(--ax-danger)",
  inconclusive: "var(--ax-violet)", suggested: "var(--ax-info)",
  attempted: "var(--ax-warning)", open: "var(--ax-warning)", resolved: "var(--ax-success)" };
const chartValue = (row) => (typeof row.value === "number" && isFinite(row.value)) ? row.value : null;
/* Records whose state is outside the known list stay visible instead of
   being silently dropped from a chart total. */
function withOther(rows, total) {
  const shown = rows.reduce((n, row) => n + (chartValue(row) || 0), 0);
  return total > shown
    ? [...rows, { key: "unspecified", label: "Other / not recorded", value: total - shown }]
    : rows;
}
function chartDataTable(rows, unit, caption) {
  return `<details><summary>Data table</summary><div class="table-wrap"><table>
    <caption class="sr-only">${esc(caption)}</caption>
    <thead><tr><th scope="col">Category</th><th scope="col">${esc(unit)}</th></tr></thead>
    <tbody>${rows.map((row) => `<tr><td>${esc(row.label)}</td>
      <td>${chartValue(row) === null ? "not recorded" : esc(row.value)}</td></tr>`).join("")}</tbody>
  </table></div></details>`;
}

/* Accessible category bars (PDF 6). HTML, not a scaled SVG, on purpose:
   a 640-unit viewBox squeezed into a phone renders 6px labels, whereas
   these labels stay full-size, wrap, and are never truncated. Direct
   labelling (name + exact value on every row) replaces a legend, the
   native tooltip repeats the exact value, and nothing is hover-only.
   Linear scale, always from zero; missing is "not recorded", never 0. */
function barChart(title, rows, unit, note) {
  if (!rows.length) {
    return `<section class="card chart"><h3>${esc(title)}</h3>
      <p class="empty">No data to chart yet (${esc(unit)}). Nothing is estimated.</p>
      ${note ? `<p class="hint">${esc(note)}</p>` : ""}</section>`;
  }
  const values = rows.map(chartValue).filter((v) => v !== null);
  const max = values.length ? Math.max(...values) : 0;
  const scaleMax = max || 1;
  const summary = rows.map((row) =>
    `${row.label}: ${chartValue(row) === null ? "not recorded" : row.value}`).join("; ");
  const bars = rows.map((row) => {
    const v = chartValue(row);
    const pct = v === null ? 0 : (v / scaleMax) * 100;
    const tip = v === null ? `${row.label}: not recorded` : `${row.label}: ${v} ${unit}`;
    return `<div class="chart-row" title="${esc(tip)}">
      <span class="chart-label">${esc(row.label)}</span>
      <span class="chart-track" aria-hidden="true"><span class="chart-fill${v ? "" : " is-zero"} bar-${["critical","high","medium","low","unspecified","verified_successful","failed","inconclusive","suggested","attempted","open","resolved"].includes(row.key) ? row.key : "default"} w${Math.round(pct)}"></span></span>
      <span class="chart-num">${v === null ? "—" : esc(v)}</span></div>`;
  }).join("");
  return `<section class="card chart"><h3>${esc(title)}</h3>
    <p class="chart-meta">Measure: ${esc(unit)} · linear scale from 0 to ${esc(max)}
      (gridlines at quarters) · exact values printed${max ? "" : " · every value is zero"}.</p>
    <div class="chart-bars">${bars}
      <div class="chart-scale" aria-hidden="true"><span class="scale-pad"></span>
        <span class="scale-ends"><span>0</span><span>${esc(max)} ${esc(unit)}</span></span><span></span></div>
    </div>
    <p class="chart-summary">${esc(summary)}.</p>
    ${note ? `<p class="hint">${esc(note)}</p>` : ""}
    ${chartDataTable(rows, unit, title)}</section>`;
}

/* Time series as a real column chart (PDF 6): integer y ticks from zero,
   zero periods kept as gaps (not smoothed away, no line implying a trend
   or prediction), a tooltip with the exact count on every column, and a
   data table. It scrolls sideways at a fixed readable scale instead of
   shrinking its labels on a phone. */
function volumeChart(title, vol, unit, note) {
  const rows = vol.rows || [];
  if (!rows.length) {
    return `<section class="card chart"><h3>${esc(title)}</h3>
      <p class="empty">No dated ${esc(unit)} to chart (${esc(vol.rangeText)}). Nothing is estimated.</p>
      ${note ? `<p class="hint">${esc(note)}</p>` : ""}</section>`;
  }
  const max = Math.max(...rows.map((row) => row.value), 0);
  const step = Math.max(1, Math.ceil(max / 4));
  const top = max ? Math.ceil(max / step) * step : 1;
  const colW = rows.length > 40 ? 16 : rows.length > 20 ? 24 : rows.length > 10 ? 40 : 64;
  const left = 44, plotH = 168, base = 196, h = 232;
  const w = left + rows.length * colW + 20;
  const y = (v) => base - (v / top) * plotH;
  const short = (k) => k.length === 7
    ? `${MONTHS[Number(k.slice(5, 7)) - 1]} ${k.slice(0, 4)}`
    : `${Number(k.slice(8, 10))} ${MONTHS[Number(k.slice(5, 7)) - 1]}`;
  const every = Math.max(1, Math.ceil(76 / colW));
  const labelled = new Set(rows.map((_, i) => i).filter((i) =>
    i % every === 0 || (i === rows.length - 1 && rows.length - 1 - Math.floor((rows.length - 1) / every) * every >= every / 2)));
  const ticks = [];
  for (let v = 0; v <= top; v += step) ticks.push(v);
  const total = rows.reduce((n, row) => n + row.value, 0);
  const zeros = rows.filter((row) => !row.value).length;
  const peak = rows.find((row) => row.value === max);
  const summary = `${total} ${unit} across ${rows.length} period(s), ${vol.rangeText}. `
    + (max ? `Highest period ${peak.label} with ${max}; ` : "Every period is zero; ")
    + `${zeros} period(s) with none. Counts of records, not a trend or prediction.`;
  const cols = rows.map((row, i) => {
    const x = left + i * colW, bw = Math.max(6, colW - 6);
    return `<g><title>${esc(row.label)}: ${esc(row.value)} ${esc(unit)}</title>
      <rect x="${x}" y="${base - plotH}" width="${colW}" height="${plotH}" fill="transparent"></rect>
      ${row.value ? `<rect class="col" x="${x + 3}" y="${y(row.value).toFixed(1)}" width="${bw}"
        height="${(base - y(row.value)).toFixed(1)}" rx="3"></rect>
      <text class="chart-value" x="${x + colW / 2}" y="${(y(row.value) - 6).toFixed(1)}" text-anchor="middle">${esc(row.value)}</text>` : ""}
      ${labelled.has(i) ? `<text x="${x + colW / 2}" y="${base + 20}" text-anchor="middle">${esc(short(row.label))}</text>` : ""}
    </g>`;
  }).join("");
  return `<section class="card chart"><h3>${esc(title)}</h3>
    <p class="chart-meta">Measure: ${esc(unit)} per period · range ${esc(vol.rangeText)} ·
      y-axis from 0 to ${esc(top)} in steps of ${esc(step)} · exact count on every
      non-zero column and in the data table.</p>
    <div class="chart-scroll" tabindex="0" aria-label="${esc(title)} (scrollable; data table below)">
    <svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img"
      aria-label="${esc(title)}. ${esc(summary)}">
      <title>${esc(title)}</title><desc>${esc(summary)}</desc>
      <text x="0" y="14">${esc(unit)}</text>
      ${ticks.map((v) => `<line class="${v ? "gridline" : "axis"}" x1="${left}" y1="${y(v).toFixed(1)}"
        x2="${w - 8}" y2="${y(v).toFixed(1)}"></line>
        <text x="${left - 8}" y="${(y(v) + 4).toFixed(1)}" text-anchor="end">${esc(v)}</text>`).join("")}
      ${cols}</svg></div>
    <p class="chart-summary">${esc(summary)}</p>
    ${note ? `<p class="hint">${esc(note)}</p>` : ""}
    ${chartDataTable(rows, unit, title)}</section>`;
}

/* Incidents per day (per month beyond ~2 months), zero periods included
   inside the range so gaps stay visible. Returns {rows, rangeText}. */
function volumeRows(incidents, from, to) {
  const days = incidents.map((i) => dayOf(i.occurred_at || i.created_at_text)).filter(Boolean).sort();
  if (!days.length && !(from && to)) return { rows: [], rangeText: "no dated incidents" };
  const start = from || days[0], end = to || days[days.length - 1];
  if (!start || !end || start > end) return { rows: [], rangeText: `${start || "?"} to ${end || "?"}` };
  const span = (Date.parse(end) - Date.parse(start)) / 86400000;
  const monthly = span > 62;
  const c = counts(incidents, (i) => { const d = dayOf(i.occurred_at || i.created_at_text);
    return d && d >= start && d <= end ? (monthly ? d.slice(0, 7) : d) : null; });
  const rows = [];
  if (monthly) {
    let [y, m] = start.slice(0, 7).split("-").map(Number);
    while (`${y}-${String(m).padStart(2, "0")}` <= end.slice(0, 7)) {
      const k = `${y}-${String(m).padStart(2, "0")}`;
      rows.push({ key: k, label: k, value: c.get(k) || 0 });
      if (++m > 12) { m = 1; y++; }
    }
  } else {
    for (let t = Date.parse(start); t <= Date.parse(end) && rows.length < 63; t += 86400000) {
      const k = new Date(t).toISOString().slice(0, 10);
      rows.push({ key: k, label: k, value: c.get(k) || 0 });
    }
  }
  return { rows, rangeText: `${start} to ${end} (${monthly ? "by month" : "by day"}, occurrence date, else creation date)` };
}

function memoryCard(m, opts) {
  opts = opts || {};
  const key = m.incident || m.id;
  const comps = m.score_components || (m.relevance && m.relevance.score_components);
  const compText = comps && typeof comps === "object"
    ? Object.entries(comps).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · ") : "";
  const inBank = boot().memories.some((x) => sameId(x.id, key));
  const score = m.score ?? (m.relevance && m.relevance.score);
  const rank = m.rank ?? (m.relevance && m.relevance.rank);
  const real = m.is_hindsight === true;
  return `<article class="memory-card">
    <p><code>${esc(key)}</code> <b>${esc(m.title || "Untitled memory")}</b>
      ${outcomeBadge(m.outcome_state, m.outcome, m.outcome_label)} ${simBadge(m.simulated)}</p>
    <p class="mut">${esc(m.service || "component not recorded")}${m.environment ? ` · ${esc(m.environment)}` : ""}
      · ${esc(fmtTime(m.occurred_at))}${m.severity ? ` · severity ${esc(m.severity)}` : ""}</p>
    ${m.symptoms ? `<p>${esc(m.symptoms)}</p>` : ""}
    ${m.fix_attempted ? `<p><b>Fix attempted:</b> ${esc(m.fix_attempted)}</p>` : ""}
    ${m.recurrence ? `<p class="mut">Recurrence: ${esc(m.recurrence)}</p>` : ""}
    ${m.root_cause ? `<p><b>Recorded cause in that incident:</b> ${esc(m.root_cause)}</p>` : ""}
    ${(m.evidence_note || m.evidence) ? `<p><b>Evidence:</b> ${esc(m.evidence_note || m.evidence)}</p>` : ""}
    <p class="mut">Provenance: ${esc(titleCase(m.source || (m.simulated ? "seed" : "live outcome")))}
      ${m.source_incident_id != null ? ` · source ${sourceRefHtml(m.source_incident_id)}` : " · no live source incident"}
      ${m.reference && m.reference !== key ? ` · reference <code class="copyable">${esc(m.reference)}</code>` : ""}
      ${m.retained_at ? ` · retained ${esc(fmtTime(m.retained_at))}` : ""}
      ${m.provider ? ` · provider ${esc(m.provider)}${real ? "" : " — NOT Hindsight"}` : ""}
      ${real && m.document_id ? ` · Hindsight document <code class="copyable">${esc(m.document_id)}</code>` : ""}
      ${real && m.bank_id ? ` · bank <code class="copyable">${esc(m.bank_id)}</code>` : ""}</p>
    ${m.confirmed_by_name
      ? `<p class="mut">Verification: confirmed by ${esc(m.confirmed_by_name)} · ${esc(fmtTime(m.confirmed_at))}</p>`
      : m.simulated ? `<p class="mut">Verification: simulated story — no live engineer confirmation is claimed.</p>`
      : `<p class="mut">Verification: confirmer not recorded in this payload.</p>`}
    ${score !== undefined && score !== null ? `<p class="mut">Relevance score ${esc(score)}${rank ? ` · rank ${esc(rank)}` : ""}
      ${compText ? `<br>Score components (the actual matching evidence): ${esc(compText)}` : ""}
      <br><b>Possible lead, not proof</b> of the same cause — check the current evidence.
      ${esc((m.relevance && m.relevance.note) || "")}</p>` : ""}
    <p class="btn-row">
      ${inBank ? `<a class="btn btn-small" href="#/memory-item/${encodeURIComponent(key)}">Inspect original memory</a>` : ""}
      ${m.source_incident_id != null ? `<a class="btn btn-small" href="#/incident/${encodeURIComponent(m.source_incident_id)}">Open source incident #${esc(m.source_incident_id)}</a>` : ""}
    </p></article>`;
}

function updateIncident(inc) {
  if (!inc || !state.boot) return;
  const i = state.boot.incidents.findIndex((x) => sameId(x.id, inc.id));
  if (i >= 0) state.boot.incidents[i] = inc; else state.boot.incidents.push(inc);
}
function pushTimeline(ev) { if (ev && state.boot) state.boot.timeline.unshift(ev); }
function upsert(list, row) {
  if (!row || !state.boot) return;
  const i = state.boot[list].findIndex((x) => sameId(x.id, row.id));
  if (i >= 0) state.boot[list][i] = row; else state.boot[list].push(row);
}
async function refreshBoot() {
  state.boot = await PKApi.bootstrap();
  const seeded = state.boot && state.boot.notifications_unread;
  if (typeof seeded === "number") state.notificationsUnread = seeded;
}

function setBusy(btn, busy, busyText) {
  if (!btn) return;
  if (busy) { btn.dataset.label = btn.textContent; btn.textContent = busyText || "Working…"; btn.disabled = true; }
  else { btn.disabled = false; if (btn.dataset.label) btn.textContent = btn.dataset.label; }
}
function markFieldErrors(form, errors) {
  $$("[aria-invalid]", form).forEach((el) => el.removeAttribute("aria-invalid"));
  (errors || []).forEach((f) => {
    const el = form.elements[String(f.field).split(".").pop()];
    if (el && el.setAttribute) el.setAttribute("aria-invalid", "true");
  });
}
const newRequestId = () => (crypto.randomUUID ? crypto.randomUUID()
  : "req-" + Date.now() + "-" + Math.random().toString(16).slice(2));

/* ---------- shell & routing ---------- */
const NAV = [
  ["", "Command Centre", "command"], ["new", "New incident", "new"],
  ["history", "Investigation history", "history"],
  ["intelligence", "Intelligence", "intelligence"],
  ["runbooks", "Runbooks", "runbooks"], ["memory", "Memory Centre", "memory"],
  ["analytics", "Analytics", "analytics"],
  ["integrations", "Integrations", "integrations"],
  ["tools", "Deploy risk & benchmark", "tools"],
  ["settings", "Settings & status", "settings"], ["help", "Help & about", "help"],
];
/* Hint text is programmatically tied to its input, not just next to it. */
function wireHints() {
  $$('[id$="-hint"]').forEach((hint) => {
    const el = document.getElementById(hint.id.slice(0, -5));
    if (el) el.setAttribute("aria-describedby", hint.id);
  });
}
function modePills() {
  const c = cfg();
  return `<span class="pill">Local SQLite data</span>
    <span class="pill ${c.is_hindsight ? "" : "pill-sim"}">${esc(c.is_hindsight ? "Hindsight (configured)" : "Mock memory — NOT Hindsight")}</span>`;
}
function shell(active, title, bodyHtml) {
  const b = boot(), c = cfg();
  $("#app").innerHTML = `<div class="layout">
    <aside class="sidebar" id="sidebar">
      <a class="brand" href="#/"><span class="brand-mark" aria-hidden="true">${icon("brand")}</span>
        <span><span class="brand-name">ATHRIX</span>
        <span class="brand-sub">${esc(c.title || "AI-Powered Self-Learning Incident Intelligence Agent")}</span></span></a>
      <nav class="side-nav" aria-label="Primary">
        ${NAV.map(([r, label, ic]) => `<a href="#/${esc(r)}" ${active === r ? 'aria-current="page"' : ""}>${icon(ic)}<span>${esc(label)}</span></a>`).join("")}
      </nav>
      <div class="sidebar-foot">
        <span>${esc((b.organisation && b.organisation.name) || "")}</span>
        <span>${esc((b.user && b.user.name) || "")}${b.user && b.user.email ? `<br>${esc(b.user.email)}` : ""}</span>
        <span>Decision support only — no auto-remediation. A human approves and verifies every action.</span>
      </div>
    </aside>
    <button class="nav-scrim" id="navScrim" aria-label="Close navigation" hidden></button>
    <div class="main-col">
      <header class="topbar">
        <button class="btn btn-small nav-toggle" id="navToggle" aria-expanded="false" aria-controls="sidebar">${icon("menu")}<span>Menu</span></button>
        <span class="topbar-context">${esc(title)}</span>${modePills()}
        <span class="spacer"></span>
        ${notificationsBellHtml()}
        <button class="btn btn-small" id="refreshBtn" title="One consolidated bootstrap call">Refresh data</button>
        <button class="btn btn-small btn-ghost" id="logoutBtn">Sign out</button>
      </header>
      ${c.banner ? `<div class="banner" role="note">${icon("alert")}<span>${esc(c.banner)}</span></div>` : ""}
      <main id="main" tabindex="-1">${bodyHtml}</main>
      <footer class="app-foot">ATHRIX · ${(c.team || []).map((t) => esc(t.name)).join(" · ")}
        · Simulated data is labelled; mock memory is never presented as Hindsight.</footer>
    </div></div>`;
  const setNav = (open, refocus) => {
    $("#sidebar").classList.toggle("open", open);
    $("#navToggle").setAttribute("aria-expanded", String(open));
    const scrim = $("#navScrim");
    if (open) scrim.removeAttribute("hidden"); else scrim.setAttribute("hidden", "");
    /* The rail sits before the top bar in the DOM, so opening it must move
       focus in — otherwise Tab walks away from the nav just opened. */
    if (open) { const first = $('.side-nav a[aria-current="page"]') || $(".side-nav a"); if (first) first.focus(); }
    else if (refocus) $("#navToggle").focus();
  };
  $("#navToggle").onclick = () => setNav(!$("#sidebar").classList.contains("open"), true);
  $("#navScrim").onclick = () => setNav(false, true);
  document.onkeydown = (e) => {
    if (e.key === "Escape" && $("#sidebar") && $("#sidebar").classList.contains("open")) setNav(false, true);
  };
  $$(".side-nav a").forEach((a) => a.addEventListener("click", () => setNav(false)));
  wireHints();
  const bell = $("#notificationsBell");
  if (bell) bell.onclick = (ev) => {
    const section = $("#notificationsSection");
    if (section) { ev.preventDefault(); section.scrollIntoView();
      section.setAttribute("tabindex", "-1"); section.focus(); }
  };
  $("#logoutBtn").onclick = async () => {
    try { await PKApi.logout(); } catch (e) { /* local sign-out regardless */ }
    PKApi.clearToken(); state.boot = null; state.analysisCache.clear();
    state.retainEvidence.clear(); state.outcomeRequestIds = {};
    state.notificationsUnread = null;
    toast("Signed out."); location.hash = "#/login";
  };
  $("#refreshBtn").onclick = async (e) => {
    setBusy(e.currentTarget, true, "Refreshing…");
    try { await refreshBoot(); toast("Refreshed in one consolidated call."); render(true); }
    catch (err) { toast(errorMessage(err), "error"); setBusy(e.currentTarget, false); }
  };
}
function pageHead(title, sub, crumb) {
  return `<div class="page-head">${crumb || ""}<h1>${esc(title)}</h1>${sub ? `<p>${esc(sub)}</p>` : ""}</div>`;
}

function mfaChallengeToken() {
  if (state.mfaChallenge) return state.mfaChallenge;
  // SSO flow: challenge is in an HttpOnly cookie JS cannot read; the
  // server picks it up when the code is submitted with an empty token.
  return (state.authQuery && state.authQuery.get("mfa")) ? "cookie" : "";
}
function authPage(mode) {
  const c = cfg(), signup = mode === "signup";
  const challenge = !signup ? mfaChallengeToken() : "";
  if (challenge) {
    $("#app").innerHTML = `<main id="main" class="auth-wrap" tabindex="-1">
      <p class="kicker">ATHRIX</p><h1>Two-factor verification</h1>
      <section class="card"><h2>Enter your code</h2>
        <p class="hint">Enter the 6-digit code from your authenticator app,
        or one of your recovery codes. This attempt expires in 5 minutes.</p>
        <form id="mfaForm" class="form" novalidate>
          <div class="field wide"><label for="m-code">Code <span class="req" aria-hidden="true">*</span></label>
            <input id="m-code" name="code" required maxlength="64"
              autocomplete="one-time-code" inputmode="text"></div>
          <div class="wide btn-row"><button class="btn btn-primary" type="submit">Verify and sign in</button>
            <a class="btn btn-ghost" href="#/login" id="mfaCancel">Start again</a></div>
        </form><div id="mfaOut"></div></section></main>`;
    $("#mfaCancel").onclick = () => {
      state.mfaChallenge = "";
      document.cookie = "projectk_mfa_challenge=; Max-Age=0; Path=/; SameSite=Strict";
    };
    $("#mfaForm").onsubmit = async (ev) => {
      ev.preventDefault();
      const form = ev.target, btn = $("button[type=submit]", form);
      const code = new FormData(form).get("code");
      setBusy(btn, true, "Verifying…");
      try {
        await PKApi.mfaVerify({
          challenge_token: challenge === "cookie" ? "" : challenge, code });
        state.mfaChallenge = "";
        document.cookie = "projectk_mfa_challenge=; Max-Age=0; Path=/; SameSite=Strict";
        PKApi.setToken(); await refreshBoot();
        toast("Signed in."); location.hash = "#/";
      } catch (e) { showError($("#mfaOut"), e); setBusy(btn, false); }
    };
    return;
  }
  $("#app").innerHTML = `<main id="main" class="auth-wrap" tabindex="-1">
    <span class="brand-mark" aria-hidden="true">${icon("brand")}</span>
    <p class="kicker">ATHRIX</p>
    <h1>${esc(c.title || "AI-Powered Self-Learning Incident Intelligence Agent")}</h1>
    <p class="mut">What the agent knows, suspects, recalled, and what a human verified — kept visibly separate.</p>
    <p class="btn-row">${modePills()}</p>
    ${c.banner ? `<div class="alert alert-warning">${icon("alert")} ${esc(c.banner)}</div>` : ""}
    <section class="card"><h2>${signup ? "Create your organisation" : "Sign in"}</h2>
      <p class="hint">Accounts and data live in a real, persistent local SQLite database on this machine — records survive a backend restart.
      Each organisation only ever sees its own incidents.
      There is no shared demo login — sign up fresh with your own account.</p>
      <form id="authForm" class="form" novalidate>
        ${signup ? `<div class="field"><label for="a-name">Your name <span class="req" aria-hidden="true">*</span></label>
          <input id="a-name" name="name" required maxlength="120" autocomplete="name"></div>
        <div class="field"><label for="a-org">Organisation <span class="req" aria-hidden="true">*</span></label>
          <input id="a-org" name="org_name" required maxlength="160" autocomplete="organization"></div>` : ""}
        <div class="field wide"><label for="a-email">Email <span class="req" aria-hidden="true">*</span></label>
          <input id="a-email" name="email" type="email" required maxlength="254" autocomplete="email"></div>
        <div class="field wide"><label for="a-pw">Password <span class="req" aria-hidden="true">*</span></label>
          <input id="a-pw" name="password" type="password" required ${signup ? 'minlength="12"' : ""}
            maxlength="200" autocomplete="${signup ? "new-password" : "current-password"}">
          ${signup ? `<span class="hint">At least 12 characters — a passphrase is best.</span>` : ""}</div>
        ${signup ? `<div class="field wide"><label class="check"><input type="checkbox" name="seed_demo" checked>
          <span>Seed 78 clearly-labelled <b>simulated</b> incident stories as starting memory (they are memories, not your incidents)</span></label></div>` : ""}
        <div class="wide btn-row"><button class="btn btn-primary" type="submit">${signup ? "Create organisation" : "Sign in"}</button>
          <a class="btn btn-ghost" href="#/${signup ? "login" : "signup"}">${signup ? "Already have an account? Sign in" : "New here? Create an organisation"}</a></div>
      </form><div id="authOut"></div>
      ${!signup && c.sso && c.sso.enabled ? `<p class="btn-row">
        <a class="btn" href="/api/auth/sso/login">Sign in with ${esc(c.sso.provider_name || "SSO")}</a></p>` : ""}
      ${state.authQuery && state.authQuery.get("sso_error") ? `<div class="alert alert-warning">SSO sign-in did not complete. Try again, or sign in with your password.</div>` : ""}
      </section></main>`;
  $("#authForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const form = ev.target, btn = $("button[type=submit]", form), out = $("#authOut");
    if (!form.reportValidity()) return;
    const f = new FormData(form), body = Object.fromEntries(f);
    if (signup) body.seed_demo = f.has("seed_demo");
    setBusy(btn, true, signup ? "Creating…" : "Signing in…"); out.innerHTML = "";
    try {
      const r = signup ? await PKApi.signup(body) : await PKApi.login(body);
      if (r.mfa_required) {
        state.mfaChallenge = r.challenge_token;
        toast("Password accepted. Enter your two-factor code.");
        authPage("login"); return;
      }
      PKApi.setToken(); // session is in the HttpOnly cookie now
      await refreshBoot();
      toast("Signed in to " + ((r.organisation && r.organisation.name) || "your organisation") +
        (r.seed_note ? ". " + r.seed_note : ""));
      location.hash = "#/";
    } catch (e) { markFieldErrors(form, e.fieldErrors); showError(out, e); setBusy(btn, false); }
  };
}

/* ---------- overview ---------- */
function overviewPage() {
  const b = boot(), inc = b.incidents, mem = b.memories, seq = state.routeSeq;
  const open = inc.filter((i) => i.status === "open");
  const attention = open.filter((i) => ["critical", "high"].includes(i.severity));
  const seed = mem.filter(isSeedMemory), live = mem.filter((m) => !isSeedMemory(m));
  const recent = [...inc].sort((a, z) => String(z.updated_at_text || "").localeCompare(String(a.updated_at_text || ""))).slice(0, 6);
  const act = b.memory_activity || { persistent_retains: [], session: [], note: "" };
  const sev = counts(inc, (i) =>
    (cfg().severities || []).includes(i.severity) ? i.severity : "unspecified");
  const vol = volumeRows(inc);
  const metric = (v, l, n) => `<div class="metric"><div class="metric-label">${esc(l)}</div>
    <div class="metric-value">${esc(v)}</div><div class="metric-note">${esc(n)}</div></div>`;
  shell("", "Incident Command Centre", `
    ${pageHead("Incident Command Centre", "What needs a human now: actual incidents, SLA risk, ATHRIX SELF-HEAL health, security alerts and ATHRIX FUTUREGUARD predictions — actual, predicted and simulated kept visibly separate. Incidents and retained memories are different populations and are never blended. ATHRIX recommends and warns; the engineer decides, applies and verifies every fix.")}
    <div class="metrics">
      ${metric(inc.length, "Total incidents", "Incidents submitted in this organisation")}
      ${metric(open.length, "Currently open", "Status: open")}
      ${metric(inc.filter((i) => i.status === "resolved").length, "Resolved", "Only a verified successful outcome resolves an incident")}
      ${metric(attention.length, "Requiring attention", "Defined here as: open AND severity critical or high")}
      ${metric(mem.length, "Retained memories", `${seed.length} simulated seed stories · ${live.length} live confirmed outcomes`)}
    </div>
    <p class="btn-row" aria-label="Quick actions"><a class="btn ${inc.length ? "btn-primary" : ""}" href="#/new">Submit new incident</a>
      <a class="btn" href="#/history">View investigation history</a>
      <a class="btn" href="#/intelligence">Intelligence</a>
      <a class="btn" href="#/runbooks">Runbooks that worked</a>
      <a class="btn" href="#/integrations">Integrations</a>
      <a class="btn" href="#/memory">Open Memory Centre</a></p>
    ${commandCentrePanelHtml()}
    ${commandExtrasHtml(inc)}
    ${futureGuardPanelHtml("command")}
    ${selfHealPanelHtml()}
    ${!inc.length ? `<section class="card"><h2>No incidents yet</h2>
      <p>This is a genuine first-use state — no KPI has been invented to fill it.
      ${mem.length ? `Your memory bank holds ${esc(mem.length)} labelled simulated stories to recall from, but they are not your incidents.` : "Your memory bank is empty too."}</p>
      <p>Submit your first incident, review what memory recalls (or honestly does not),
      record what you actually attempted, and confirm the outcome so the next incident can learn from it.</p>
      <p class="btn-row"><a class="btn btn-primary" href="#/new">Submit the first incident</a></p></section>` : `
    <section class="card"><h2>Recent incidents</h2><div class="table-wrap"><table>
      <caption class="sr-only">Six most recently updated incidents</caption>
      <thead><tr><th scope="col">Incident</th><th scope="col">Severity</th><th scope="col">Component</th>
      <th scope="col">Status</th><th scope="col">Workflow</th><th scope="col">SLA</th><th scope="col">Last updated</th></tr></thead><tbody>
      ${recent.map((i) => `<tr><td><a href="${incidentLink(i)}">#${esc(i.id)} ${esc(i.title)}</a> ${simBadge(isSimulatedIncident(i))}</td>
        <td>${sevBadge(i.severity)}</td><td>${esc(i.service)}</td><td>${statusBadge(i.status)}</td>
        <td>${workflowBadge(i.workflow_stage)}</td><td>${slaBadge(i)}</td>
        <td>${esc(fmtTime(i.updated_at_text))}</td></tr>`).join("")}
      </tbody></table></div></section>
    <div class="grid">
      ${barChart("Incident severity distribution",
        (cfg().severities || []).map((s) => ({ key: s, label: titleCase(s), value: sev.get(s) || 0 })),
        "incidents", `Time range: all loaded incidents, no date filter (${vol.rangeText}). Unspecified severity is kept visible. Simulated scenario incidents are included and labelled in history.`)}
      ${volumeChart("Incident volume over time", vol, "incidents",
        "Seed memories are excluded — they are not incidents, so a fresh organisation is honestly sparse.")}
    </div>`}
    <section class="card"><h2>Recent memory activity</h2>
      <p class="hint">${esc(act.note || "Only genuinely tracked activity is shown.")}</p>
      ${(act.persistent_retains || []).length ? `<h3>Persistent retains (confirmed outcomes)</h3>
        <div class="timeline">${act.persistent_retains.slice(0, 5).map((t) => `<div class="kind-${["incident","note","action","memory_retained","belief_corrected","outcome"].includes(t.kind) ? t.kind : "other"}">
          <b>${esc(t.title)}</b><div class="mut">${esc(titleCase(t.kind))} · ${esc(fmtTime(t.event_at))}${esc(actorText(t))}</div>
          <div>${esc(t.detail)}</div>${t.incident_id != null ? `<a href="#/incident/${encodeURIComponent(t.incident_id)}">Open incident</a>` : ""}</div>`).join("")}</div>`
        : `<p class="mut">No live outcome has been retained yet. Bulk-seeded simulated stories are not counted as activity.</p>`}
      ${(act.session || []).length ? `<h3>This server process (recall / reflect / retain)</h3>
        <ul>${act.session.slice(0, 6).map((s) => `<li><b>${esc(titleCase(s.kind))}</b> · ${esc(fmtTime(s.at))}
          · provider ${esc(s.provider || "unknown")}${s.is_hindsight ? "" : " (not Hindsight)"}
          ${s.result_count != null ? `· ${esc(s.result_count)} result(s)` : ""}
          ${s.query_summary ? `<br><span class="mut">${esc(s.query_summary)}</span>` : ""}</li>`).join("")}</ul>`
        : `<p class="mut">No recall, reflect or retain has run in this server process yet.</p>`}
    </section>`);
  wireSelfHealButtons(seq);
  (async () => {
    await loadCommandCentrePanel(seq);
    await loadFutureGuardPanel(seq, "command");
    await loadSelfHealPanel(seq);
    await wireNotifications(seq);
  })();
}

/* ---------- new incident ---------- */
function field(id, label, inner, hint, wide) {
  return `<div class="field ${wide ? "wide" : ""}"><label for="${esc(id)}">${label}</label>${inner}
    ${hint ? `<span class="hint" id="${esc(id)}-hint">${esc(hint)}</span>` : ""}</div>`;
}
const req = ` <span class="req" aria-hidden="true">*</span><span class="hint"> (required)</span>`;

async function submitIncident(call, out, seq) {
  const r = await call();
  // Always apply the authoritative write to state, even if the user
  // navigated away; only navigation/toast are skipped when stale.
  updateIncident(r.incident); pushTimeline(r.timeline_event);
  if (r.analysis) state.analysisCache.set(String(r.incident.id),
    { analysis: r.analysis, diagnosis: r.diagnosis, compare: r.compare });
  if (seq !== state.routeSeq) return r;
  if (r.diagnosis_error) toast(
    "Incident #" + r.incident.id + " saved, but memory diagnosis failed — " +
    "open it and retry analysis.", "error");
  toast((r.duplicate ? "That submission already existed — opening incident #" : "Incident #") +
    r.incident.id + (r.duplicate ? "." : " created and analysed."));
  location.hash = "#/incident/" + encodeURIComponent(r.incident.id);
  return r;
}

/* Guided symptom intake for employees who cannot explain a problem in
   technical terms. Entirely optional and frontend-only: answers are
   composed into the fields the incident API already accepts (title,
   description, recent_change, log_excerpt) and shown in those fields
   for review/editing before anything is sent. User text is only ever
   assigned through .value / textContent here — never innerHTML — so
   pasted markup cannot execute. `prev` is the state returned by the
   last composition; it lets an edited answer replace the previously
   composed text instead of appending a duplicate, and makes pressing
   the button (or submitting) twice with unchanged answers a no-op.
   Nothing is mutated when a limit would be exceeded: the caller gets
   field problems to show instead of silently truncated evidence. */
function composeGuidedIntake(form, limits, prev) {
  const val = (name) => String((form.elements[name] || {}).value || "").trim();
  const guided = {
    doing: val("guided_doing"), happened: val("guided_happened"),
    started: val("guided_started"), changed: val("guided_changed"),
    logs: val("guided_logs"),
  };
  if (!Object.values(guided).some(Boolean)) return { empty: true, problems: [] };
  const snapshot = JSON.stringify(guided);
  if (prev && prev.snapshot === snapshot)
    return { unchanged: true, problems: [], state: prev, filled: [] };
  const problems = [], filled = [];
  const without = (text, chunk) => chunk && text.includes(chunk)
    ? text.replace(chunk, "").replace(/\n{3,}/g, "\n\n").trim() : text;

  // Recent change: fill the dedicated field when it is free (or still
  // holds what we put there); otherwise keep the answer in the
  // description so the engineer's own text is never overwritten.
  const currentChange = val("recent_change");
  const changeIsOurs = !!prev && currentChange !== "" && currentChange === prev.setRecentChange;
  const changedToField = !!guided.changed && (!currentChange || changeIsOurs);
  const nextChange = changedToField ? guided.changed
    : (changeIsOurs ? "" : currentChange);

  const lines = [];
  if (guided.doing) lines.push("What I was doing: " + guided.doing);
  if (guided.happened) lines.push("What happened: " + guided.happened);
  if (guided.started) lines.push("When it started: " + guided.started);
  if (guided.changed && !changedToField)
    lines.push("Anything changed recently: " + guided.changed);
  const block = lines.length ? "Guided intake answers:\n" + lines.join("\n") : "";
  const baseDesc = without(val("description"), prev && prev.block);
  const nextDesc = block ? (baseDesc ? baseDesc + "\n\n" + block : block) : baseDesc;
  const descLimit = limits.description_or_symptoms || 5000;
  if (nextDesc.length > descLimit) problems.push({ field: "description",
    message: `Guided answers plus the description exceed ${descLimit} characters — shorten one of them.` });
  if (block) filled.push("the detailed description");

  // Title: only derived when blank (or still the one we derived), from
  // what happened, falling back to what they were doing.
  const currentTitle = val("title");
  const titleIsOurs = !!prev && currentTitle !== "" && currentTitle === prev.setTitle;
  let nextTitle = currentTitle, setTitle = titleIsOurs ? prev.setTitle : "";
  if (!currentTitle || titleIsOurs) {
    const source = (guided.happened || guided.doing).split("\n")[0]
      .replace(/\s+/g, " ").trim();
    const titleLimit = limits.title || 200;
    nextTitle = source.length > titleLimit
      ? source.slice(0, titleLimit - 1).trimEnd() + "…" : source;
    setTitle = nextTitle;
    if (nextTitle) filled.push("the title");
  }

  const baseLogs = without(val("log_excerpt"), prev && prev.logsChunk);
  const nextLogs = guided.logs
    ? (baseLogs ? baseLogs + "\n" + guided.logs : guided.logs) : baseLogs;
  if (guided.logs) {
    const logLines = nextLogs.split("\n").filter((x) => x.trim());
    if (nextLogs.length > (limits.log_excerpt || 20000)) problems.push({
      field: "guided_logs",
      message: `Pasted text plus the logs field exceed ${limits.log_excerpt || 20000} characters — paste a shorter excerpt.` });
    if (logLines.length > (limits.log_lines || 200)) problems.push({
      field: "guided_logs",
      message: `At most ${limits.log_lines || 200} log lines in total — paste a shorter excerpt.` });
    if (logLines.some((x) => x.length > (limits.log_line || 1000))) problems.push({
      field: "guided_logs",
      message: `Each log line must be at most ${limits.log_line || 1000} characters.` });
    filled.push("the logs field");
  }
  if (changedToField) filled.push("recent change");
  if (problems.length) return { problems, filled: [] };

  const set = (name, text) => { if (form.elements[name]) form.elements[name].value = text; };
  set("title", nextTitle); set("description", nextDesc);
  set("recent_change", nextChange); set("log_excerpt", nextLogs);
  return { problems: [], filled,
    state: { snapshot, block, logsChunk: guided.logs, setTitle,
             setRecentChange: changedToField ? guided.changed : "" } };
}

function newIncidentPage() {
  const c = cfg(), L = c.field_limits || {};
  if (!state.newRequestId) state.newRequestId = newRequestId();
  const seq = state.routeSeq;
  shell("new", "New incident", `
    ${pageHead("New incident", "Describe what is actually happening. One consolidated call creates the incident, recalls prior memory and returns the analysis — suggestions stay suggestions until an engineer verifies an outcome.")}
    <section class="card"><h2>Incident details</h2>
    <form id="incidentForm" class="form" novalidate>
      <details class="wide guided" id="guidedIntake">
        <summary>Not sure how to describe the problem? Answer a few simple questions <span class="hint">(optional)</span></summary>
        <p class="hint">Plain words are fine — you do not need technical terms. Answer any
        of these you can, then put your answers into the form below to check them, or simply
        create the incident and they will be included. Skipping this section changes nothing.</p>
        <div class="guided-grid">
          ${field("g-doing", "What were you doing?",
            `<textarea id="g-doing" name="guided_doing" rows="2" maxlength="1000"
              placeholder="e.g. I was trying to pay for an order"></textarea>`,
            "The task or screen you were on when it went wrong.")}
          ${field("g-happened", "What happened?",
            `<textarea id="g-happened" name="guided_happened" rows="2" maxlength="1000"
              placeholder="e.g. The page went blank and my order disappeared"></textarea>`,
            "What you saw instead of what you expected.")}
          ${field("g-started", "When did it start?",
            `<input id="g-started" name="guided_started" maxlength="200"
              placeholder="e.g. About 10 minutes ago, or just after lunch">`,
            "Approximate is fine. If you know the exact time, also fill in Occurrence time below.")}
          ${field("g-changed", "Did anything change recently?",
            `<textarea id="g-changed" name="guided_changed" rows="2" maxlength="1000"
              placeholder="e.g. A new version this morning — or nothing I know of"></textarea>`,
            "Updates, new equipment, a different network — or “nothing”.")}
          <div class="field wide"><label for="g-logs">Paste any error message or log text</label>
            <div class="alert alert-warning">Do not paste passwords, tokens, private keys, credentials or personal data.</div>
            <textarea id="g-logs" name="guided_logs" rows="4" maxlength="${esc(L.log_excerpt || 20000)}"
              placeholder="Copy the exact error wording if you can see it — one log line per line"></textarea>
            <span class="hint" id="g-logs-hint">Optional. This goes into the sanitised logs field below; the backend redacts known secret patterns before storage, but that is a safety net, not permission.</span></div>
        </div>
        <div class="btn-row">
          <button type="button" class="btn" id="guidedFillBtn">Put my answers into the form below</button>
          <button type="button" class="btn btn-ghost" id="guidedClearBtn">Clear these answers</button>
        </div>
        <p class="hint" id="guidedStatus" aria-live="polite"></p>
      </details>
      ${field("f-title", "Incident title" + req,
        `<input id="f-title" name="title" required maxlength="${esc(L.title || 200)}" placeholder="What is broken?">`,
        `Up to ${L.title || 200} characters.`, true)}
      ${field("f-service", "Affected component / service" + req,
        `<input id="f-service" name="service" required maxlength="${esc(L.service || 100)}" list="services" placeholder="e.g. Payments">
         <datalist id="services">${(c.services || []).map((s) => `<option value="${esc(s.name)}">${esc(s.description)}</option>`).join("")}</datalist>`,
        "Pick a known service or type your own component.")}
      ${field("f-env", "Environment" + req,
        `<select id="f-env" name="environment" required><option value="">Choose…</option>
         ${(c.environments || []).map((e) => `<option value="${esc(e)}">${esc(titleCase(e))}</option>`).join("")}</select>`)}
      ${field("f-sev", "Severity" + req,
        `<select id="f-sev" name="severity" required><option value="">Choose…</option>
         ${(c.severities || []).map((s) => `<option value="${esc(s)}">${esc(titleCase(s))}</option>`).join("")}</select>`,
        "Your assessment — ATHRIX does not invent one.")}
      ${field("f-when", "Occurrence time",
        `<input id="f-when" name="occurred_at" type="datetime-local">`,
        "Optional. Entered in your local time, stored and shown in UTC.")}
      ${field("f-desc", "Detailed description" + req,
        `<textarea id="f-desc" name="description" required rows="5" maxlength="${esc(L.description_or_symptoms || 5000)}"
          placeholder="What are users seeing? What changed, what still works, what have you already checked?"></textarea>`,
        `Up to ${L.description_or_symptoms || 5000} characters.`, true)}
      ${field("f-change", "Recent change",
        `<input id="f-change" name="recent_change" maxlength="${esc(L.recent_change || 2000)}" placeholder="Deploy, flag, migration, traffic… or 'no deploy today'">`,
        "", true)}
      <div class="field wide"><label for="f-logs">Sanitised logs / error excerpt</label>
        <div class="alert alert-warning">Do not paste passwords, tokens, private keys, credentials or personal data.
        The backend redacts known secret patterns before storage, but that is a safety net, not permission.</div>
        <textarea id="f-logs" name="log_excerpt" rows="5" maxlength="${esc(L.log_excerpt || 20000)}"
          placeholder="One log line per line"></textarea>
        <span class="hint">At most ${esc(L.log_lines || 200)} lines of ${esc(L.log_line || 1000)} characters each.</span></div>
      <div class="wide btn-row">
        <button class="btn btn-primary" type="submit" id="createBtn">Create incident &amp; recall memory</button>
        <a class="btn btn-ghost" href="#/">Cancel</a>
        <span class="hint">Repeated clicks and retries reuse one request ID, so they cannot create duplicates.</span>
      </div>
    </form><div id="incidentOut" aria-live="polite"></div></section>
    <section class="card"><h2>Or inject a simulated scenario</h2>
      <p class="hint">Clearly simulated demo failures (environment: simulated, severity unspecified by the backend).
      Useful for a demo; never presented as real production incidents.</p>
      <div class="scenario-grid">${(c.scenarios || []).map((s) => `
        <button type="button" class="scenario" data-scenario="${esc(s.id)}">
          <b>${esc(s.name)}</b><span>${esc(s.service)} — ${esc(s.title)}</span>
          <span class="badge badge-sim">Simulated</span></button>`).join("")}</div>
      <div id="scenarioOut" aria-live="polite"></div></section>`);

  let guidedState = null; // last guided composition, for de-duplication
  const guidedStatus = (msg) => { const el = $("#guidedStatus"); if (el) el.textContent = msg; };
  const applyGuided = (form) => {
    const res = composeGuidedIntake(form, L, guidedState);
    if (res.problems.length) {
      markFieldErrors(form, res.problems);
      guidedStatus(res.problems.map((p) => p.message).join(" "));
    } else if (!res.empty) {
      guidedState = res.state;
      guidedStatus(res.unchanged
        ? "Your answers are already in the form below — nothing was added twice."
        : "Done — your answers were put into " + res.filled.join(", ") +
          " below. Check and edit them, add the affected component, environment " +
          "and severity, then create the incident.");
    }
    return res;
  };
  $("#guidedFillBtn").onclick = () => {
    const res = applyGuided($("#incidentForm"));
    if (res.empty) guidedStatus(
      "Answer at least one question first — or skip this section and fill in the form below directly.");
  };
  $("#guidedClearBtn").onclick = () => {
    const form = $("#incidentForm");
    ["guided_doing", "guided_happened", "guided_started", "guided_changed",
     "guided_logs"].forEach((name) => { if (form.elements[name]) form.elements[name].value = ""; });
    guidedStatus("Guided answers cleared. Anything already put into the form below " +
      "stays there — edit or delete it in those fields if you no longer want it.");
  };

  $("#incidentForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const form = ev.target, out = $("#incidentOut"), btn = $("#createBtn");
    // Guided answers count even if the fill button was never pressed;
    // composing first means the required-field checks below see them.
    const guidedRes = applyGuided(form);
    if (guidedRes.problems.length) {
      out.innerHTML = errorHtml({ message: "Check the highlighted fields. Your entered data is preserved.", fieldErrors: guidedRes.problems });
      return;
    }
    const f = new FormData(form), v = (k) => String(f.get(k) || "").trim();
    const problems = [];
    const need = (k, label) => { if (!v(k)) problems.push({ field: k, message: label + " is required." }); };
    need("title", "Title"); need("service", "Affected component"); need("description", "Description");
    need("environment", "Environment"); need("severity", "Severity");
    const lines = v("log_excerpt") ? v("log_excerpt").split("\n").filter((x) => x.trim()) : [];
    if (lines.length > (L.log_lines || 200)) problems.push({ field: "log_excerpt", message: `At most ${L.log_lines || 200} log lines.` });
    if (lines.some((x) => x.length > (L.log_line || 1000))) problems.push({ field: "log_excerpt", message: `Each log line must be at most ${L.log_line || 1000} characters.` });
    let occurred = null;
    if (v("occurred_at")) {
      const d = new Date(v("occurred_at"));
      if (isNaN(d)) problems.push({ field: "occurred_at", message: "Occurrence time is not a valid date/time." });
      else occurred = d.toISOString().replace(/\.\d{3}Z$/, "Z");
    }
    if (problems.length) {
      markFieldErrors(form, problems);
      out.innerHTML = errorHtml({ message: "Check the highlighted fields. Your entered data is preserved.", fieldErrors: problems });
      return;
    }
    setBusy(btn, true, "Creating, recalling, analysing…");
    $$("[data-scenario]").forEach((b) => b.disabled = true);
    out.innerHTML = `<p class="loading" role="status">One consolidated call: creating the incident, recalling memory, structuring the analysis…</p>`;
    try {
      await submitIncident(() => PKApi.createIncident({
        title: v("title"), service: v("service"), description: v("description"),
        environment: v("environment"), severity: v("severity"), occurred_at: occurred,
        recent_change: v("recent_change"), log_excerpt: v("log_excerpt"),
        client_request_id: state.newRequestId,
      }), out, seq);
      state.newRequestId = null; // next form gets a fresh id; retries above reused it
    } catch (e) { // form values stay exactly as typed
      markFieldErrors(form, e.fieldErrors); showError(out, e); setBusy(btn, false);
      $$("[data-scenario]").forEach((b) => b.disabled = false);
      // Editing after a failed submit is a new incident, not a retry:
      form.addEventListener("input", () => { state.newRequestId = null; },
        { once: true });
    }
  };

  $$("[data-scenario]").forEach((btn) => btn.onclick = async () => {
    const id = btn.dataset.scenario, out = $("#scenarioOut");
    if (!state.scenarioRequestIds[id]) state.scenarioRequestIds[id] = newRequestId();
    $$("[data-scenario]").forEach((b) => b.disabled = true);
    const createBtn = $("#createBtn"); if (createBtn) createBtn.disabled = true;
    out.innerHTML = `<p class="loading" role="status">Injecting simulated scenario and recalling memory…</p>`;
    try {
      await submitIncident(() => PKApi.inject(
        { scenario_id: id, client_request_id: state.scenarioRequestIds[id] }), out, seq);
      delete state.scenarioRequestIds[id];
    } catch (e) { showError(out, e); $$("[data-scenario]").forEach((b) => b.disabled = false);
      if (createBtn) createBtn.disabled = false; }
  });
}

/* ---------- incident detail & intelligence ---------- */
function logsHtml(logs) {
  if (!(logs || []).length) return `<p class="mut">No logs supplied.</p>`;
  return `<div class="logs" tabindex="0" aria-label="Submitted log excerpt">${logs.map((l) =>
    `<div class="${/ERROR/i.test(l) ? "log-error" : /\bWARN/i.test(l) ? "log-warn" : ""}">${esc(l)}</div>`).join("")}</div>`;
}
function doNotDoHtml(list) {
  if (!(list || []).length) return "";
  return `<div class="donot"><h3>Do not do this — it failed before</h3>
    ${list.map((d) => `<p><b>${esc(d.fix)}</b> ${outcomeBadge(d.outcome_state, d.outcome)}
      <br><span class="mut">${sourceRefHtml(d.incident)}${d.why ? ` — ${esc(d.why)}` : ""}</span></p>`).join("")}</div>`;
}

function mlPatternHtml(ml) {
  if (!ml) return "";
  if (ml.available === false) return `<section class="card"><h2>Pattern model (advisory)</h2>
    <div class="alert alert-warning">${esc(ml.error || "Pattern model unavailable.")}</div></section>`;
  const pct = (x) => x == null ? "—" : Math.round(x * 100) + "%";
  const risk = ml.temporary_fix_risk || {};
  return `<section class="card"><h2>Pattern model — advisory signal</h2>
    <p class="hint">A Naive Bayes model trained on synthetic incident <b>patterns</b> (separate templates,
    not the seed stories or benchmark cases). It does not replace Hindsight memory and never acts on its own;
    the engineer decides.</p>
    ${ml.ood ? `<div class="alert alert-info"><b>No confident pattern match.</b>
      This incident looks unlike the training patterns, so the model declines to label it rather than guess.</div>`
    : `<dl class="facts">
        <dt>Predicted pattern</dt><dd><b>${esc(ml.label)}</b> <code>${esc(ml.pattern)}</code></dd>
        <dt>Confidence</dt><dd>${esc(pct(ml.confidence))} (temperature-scaled model posterior on synthetic training — a ranking signal, not a calibrated probability)</dd>
        <dt>Temporary-fix risk</dt><dd>${esc(titleCase(risk.level || "unknown"))}${risk.probability != null ? ` · ${esc(pct(risk.probability))}` : ""}${risk.uncertain ? " (tied — uncertain)" : ""} <span class="hint">(${esc(risk.basis_label || risk.basis || "")})</span></dd>
        <dt>Supporting signals</dt><dd>${esc((ml.supporting_signals || []).join(", ") || "none reported")}</dd>
      </dl>
      <div class="table-wrap"><table>
        <caption class="sr-only">Top three predicted failure patterns</caption>
        <thead><tr><th scope="col">Pattern</th><th scope="col">Confidence</th></tr></thead>
        <tbody>${(ml.top3 || []).map((t) => `<tr><td>${esc(t.label)}</td><td>${esc(pct(t.confidence))}</td></tr>`).join("")}</tbody>
      </table></div>`}
    <p class="hint">${esc(ml.advisory || "")} ${esc(ml.note || "")} Model ${esc(ml.model_version || "")}.</p>
  </section>`;
}

function analysisHtml(cached) {
  const a = cached.analysis || {}, d = cached.diagnosis || {}, cmp = cached.compare || {};
  const r = a.retrieval || {}, sig = a.extracted_signals || {};
  const off = cmp.memory_off || {};
  return `
  <section class="card"><h2>Structured summary</h2>
    <p>${esc(a.summary)}</p><p class="hint">Source: ${esc(a.summary_source)}.</p>
    <h3>Observed facts (engineer-submitted)</h3>
    <dl class="facts">${(a.observed_facts || []).map((f) =>
      `<dt>${esc(titleCase(f.label))}</dt><dd>${esc(f.value)} <span class="hint">(${esc(titleCase(f.source))})</span></dd>`).join("")}</dl>
    <h3>Extracted signals</h3>
    <p>${esc(sig.log_lines ?? 0)} log line(s) · ${esc(sig.error_lines ?? 0)} containing ERROR ·
      ${esc(sig.warning_lines ?? 0)} containing WARN · recent change ${sig.recent_change_reported ? "reported" : "not reported"}.</p>
    <p class="hint">${esc(sig.source || "")}</p></section>

  <section class="card"><h2>Hypotheses — needs verification</h2>
    ${a.has_relevant_history ? `
      <p><b>Confidence: ${esc(a.confidence)}</b> (a label with auditable reasons, not a percentage)</p>
      <ul>${(a.confidence_reasons || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
      ${(a.hypotheses || []).map((h) => `<article class="memory-card">
        <p><b>Possible cause:</b> ${esc(h.possible_cause)}</p>
        <p class="mut">${esc(h.status)} · pattern ${esc(h.arc)} · evidence score ${esc(h.evidence_score)}
        · top score ${esc(h.top_score)} · ${h.meets_evidence_threshold ? "meets the evidence threshold" : "below the evidence threshold — weaker lead"}
        · ${h.has_worked_fix ? "a fix that worked is on record" : "no worked fix on record"}</p>
        ${leadDetailsHtml(h)}
        ${sourceListHtml("Supporting memories", sourceIdsOf(h)) || `<p class="mut">Supporting memories: not returned.</p>`}
      </article>`).join("")}`
    : `<div class="alert alert-info"><b>No relevant memory found.</b>
        <p>That is a valid result, not a failure: retrieved evidence stayed below the transparent threshold,
        so ATHRIX will not guess a cause or dress weak neighbours up as leads. Investigate as a new
        incident, then confirm the outcome so the next one can learn from it.</p></div>`}
    <details><summary>How retrieval decided (actual scores and thresholds)</summary>
      <dl class="facts">
        <dt>Provider</dt><dd>${esc(r.provider || d.memory_mode || "unknown")}${r.is_hindsight ? "" : " — NOT Hindsight"}</dd>
        <dt>Decision</dt><dd>${esc(r.decision || "")}</dd>
        <dt>Rule</dt><dd>${esc(r.rule || "")}</dd>
        <dt>Candidates</dt><dd>${esc(r.candidates_considered ?? "—")}</dd>
        <dt>Best evidence / top</dt><dd>${esc(r.best_arc_evidence ?? "—")} / ${esc(r.best_top_score ?? "—")}
          (thresholds ${esc(r.evidence_threshold ?? "—")} / ${esc(r.min_top_score ?? "—")})</dd>
        ${d.latency_ms != null ? `<dt>Diagnosis time</dt><dd>${esc(d.latency_ms)} ms</dd>` : ""}
      </dl>
      ${a.reflect ? `<p><b>${esc(a.reflect.label || "Reflection")}:</b> ${esc(a.reflect.text || "No reflection text returned.")}</p>
        ${sourceListHtml("Based on (traceable sources)", sourceIdsOf(a.reflect))}` : ""}
      ${partialErrorHtml("reflection", a.reflect_error)}
    </details>
    ${doNotDoHtml(a.do_not_do)}
    <h3>Suggested next step — investigation leads</h3>
    <p class="hint">Leads for an engineer to check, not instructions. ATHRIX performs
    no automatic remediation, restart, deployment or database change.</p>
    ${(a.suggestions || []).map((s, i) => `<article class="action-card">
      <p>${outcomeBadge("suggested", null, s.state_label)} <b>${esc(s.action_text)}</b></p>
      ${s.first_check ? `<p><b>Suggested check first:</b> ${esc(s.first_check)}</p>` : ""}
      ${leadDetailsHtml(s)}
      ${sourceListHtml("Supporting memories", sourceIdsOf(s))}
      <p class="hint">${esc(s.note)}${s.guardrail && s.guardrail.note ? ` ${esc(s.guardrail.note)}` : ""}</p>
      ${((s.guardrail && s.guardrail.warnings) || []).map((w) => `<div class="alert alert-warning">${esc(w)}</div>`).join("")}
      <button class="btn btn-small" data-record-suggestion="${esc(i)}">Record as a Suggested action</button>
    </article>`).join("")}
  </section>

  <section class="card"><h2>Recalled memories</h2>
    <p class="hint">Potentially relevant context from earlier incidents — not proof of the same cause.
    Relevance is shown as the actual score components; no narrative reason is invented.</p>
    ${(a.recalled_memories || []).length ? a.recalled_memories.map((m) => memoryCard(m)).join("")
      : `<p class="empty">No memory met the evidence threshold for this incident.</p>`}
  </section>

  ${mlPatternHtml(a.ml_pattern)}

  ${llmHtml(a.llm)}

  <section class="card"><h2>Memory on vs off</h2>
    <p class="hint">${esc(cmp.baseline_label || cfg().baseline_label || "")} Zero extra calls — this came back with the analysis.</p>
    <div class="grid">
      <div class="memory-card"><p class="kicker">Without memory · generic runbook</p>
        <p><b>Cause:</b> ${esc(off.root_cause || "Unknown")}</p>
        <p><b>Would do:</b> ${esc(off.recommended_fix || "")}</p>
        <p class="mut">No evidence, and no warning about fixes that failed before.</p></div>
      <div class="memory-card"><p class="kicker">With memory · ${esc(r.provider || "")}${r.is_hindsight ? "" : " (mock, NOT Hindsight)"}</p>
        <p>${a.has_relevant_history
          ? `<b>Top hypothesis (unverified):</b> ${esc(((a.hypotheses || [])[0] || {}).possible_cause || "not reported")}`
          : "<b>No relevant history</b> — honestly says so instead of guessing."}</p>
        <p class="mut">${esc((a.recalled_memories || []).length)} recalled memor${(a.recalled_memories || []).length === 1 ? "y" : "ies"} ·
          ${esc((a.do_not_do || []).length)} do-not-do warning(s) from failed fixes.</p></div>
    </div></section>`;
}

function actionCard(a) {
  return `<article class="action-card">
    <p>${outcomeBadge(a.state, null, a.state_label)} <b>${esc(a.action_text)}</b>
      ${a.dangerous ? `<span class="badge sev-critical">Dangerous — human approval required</span>` : ""}</p>
    <p class="mut">Source: ${esc(a.source === "ai_suggestion" ? "ATHRIX suggestion" : "engineer")}
      · recorded by ${esc(a.created_by_name || "unknown")} · ${esc(fmtTime(a.created_at_text))}
      ${a.attempted_by_name ? `<br>Attempted by ${esc(a.attempted_by_name)} · ${esc(fmtTime(a.attempted_at))}` : ""}
      ${a.confirmed_by_name ? `<br>Confirmed by ${esc(a.confirmed_by_name)} · ${esc(fmtTime(a.confirmed_at))}` : ""}
      ${a.memory_key ? `<br>Retained memory <code>${esc(a.memory_key)}</code>` : ""}</p>
    ${a.evidence ? `<p><b>Evidence:</b> ${esc(a.evidence)}</p>` : ""}
    ${a.state === "suggested" ? `
      ${a.dangerous ? `<label class="check"><input type="checkbox" id="approve-${esc(a.id)}">
        <span>A human explicitly approved this dangerous action</span></label>` : ""}
      <p class="btn-row"><button class="btn btn-small" data-attempt="${esc(a.id)}">Mark Attempted</button>
      <span class="hint">Attempted is not success — the outcome still needs engineer confirmation.</span></p>` : ""}
    ${a.state === "attempted" ? `<p class="btn-row"><button class="btn btn-small" data-confirm-action="${esc(a.id)}">
      Confirm outcome for this action</button></p>` : ""}
  </article>`;
}

function incidentPage(id) {
  const b = boot(), inc = b.incidents.find((i) => sameId(i.id, id));
  const seq = state.routeSeq, L = cfg().field_limits || {};
  if (!inc) {
    shell("history", "Incident not found", `${pageHead("Incident not found",
      "This incident is not in your organisation's loaded data. It may not exist, may belong to another organisation, or the data may be stale.")}
      <p class="btn-row"><button class="btn btn-primary" id="retryBoot">Refresh data and retry</button>
      <a class="btn" href="#/history">Back to history</a></p><div id="out"></div>`);
    $("#retryBoot").onclick = async (e) => {
      setBusy(e.currentTarget, true, "Refreshing…");
      try { await refreshBoot(); render(); } catch (err) { showError($("#out"), err); setBusy(e.currentTarget, false); }
    };
    return;
  }
  const notes = b.notes.filter((n) => sameId(n.incident_id, id));
  const actions = b.actions.filter((a) => sameId(a.incident_id, id));
  const timeline = b.timeline.filter((t) => sameId(t.incident_id, id));
  const retained = b.memories.filter((m) => sameId(m.source_incident_id, id));
  const cached = state.analysisCache.get(String(id));
  const attempted = actions.filter((a) => a.state === "attempted");
  shell("history", "Incident #" + inc.id, `
    <div class="page-head"><p class="breadcrumb"><a href="#/history">Investigation history</a> › Incident #${esc(inc.id)}</p>
      <h1>#${esc(inc.id)} ${esc(inc.title)}</h1>
      <p class="btn-row">${statusBadge(inc.status)} ${sevBadge(inc.severity)}
        <span class="badge">${esc(inc.service)}</span> <span class="badge">${esc(titleCase(inc.environment))}</span>
        ${priorityBadge(inc.priority)} ${workflowBadge(inc.workflow_stage)} ${slaBadge(inc)}
        ${inc.escalation_level ? `<span class="badge badge-escalated">Escalation level ${esc(inc.escalation_level)}</span>` : ""}
        ${simBadge(isSimulatedIncident(inc))}
        <button class="btn btn-small btn-ghost" id="copyId">Copy incident ID</button></p></div>
    <section class="card"><h2>Incident record</h2>
      <dl class="facts">
        <dt>Affected component</dt><dd>${esc(inc.service)}</dd>
        <dt>Environment</dt><dd>${esc(titleCase(inc.environment))}</dd>
        <dt>Occurred</dt><dd>${esc(fmtTime(inc.occurred_at))}</dd>
        <dt>Created</dt><dd>${esc(fmtTime(inc.created_at_text))}</dd>
        <dt>Last updated</dt><dd>${esc(fmtTime(inc.updated_at_text))}</dd>
        <dt>Reporter</dt><dd>${esc(inc.created_by_name || "not recorded")}</dd>
        <dt>Priority</dt><dd>${esc(inc.priority ? titleCase(inc.priority) : "not recorded")}</dd>
        <dt>Assignee</dt><dd>${esc(inc.assignee_name || inc.assignee_email || "Unassigned")}${inc.assignee_name && inc.assignee_email ? ` · ${esc(inc.assignee_email)}` : ""}</dd>
        <dt>Workflow stage</dt><dd>${esc(inc.workflow_stage ? titleCase(inc.workflow_stage) : "not recorded")}</dd>
        <dt>Escalation level</dt><dd>${esc(inc.escalation_level ?? "0")}</dd>
        <dt>SLA due</dt><dd>${esc(inc.sla && inc.sla.due_at ? fmtTime(inc.sla.due_at) : "not recorded")} ${slaBadge(inc)}</dd>
        <dt>Recent change</dt><dd>${esc(inc.recent_change || "none recorded")}</dd>
      </dl>
      <h3>Description / symptoms</h3><p>${esc(inc.description || inc.symptoms)}</p>
      <h3>Submitted logs (redacted before storage)</h3>${logsHtml(inc.logs)}
    </section>
    ${incidentOpsHtml(inc)}
    <div id="analysisArea">${cached ? analysisHtml(cached) : `
      <section class="card"><h2>Intelligence</h2>
        <p>Analysis is not loaded for this incident in this session. Running it makes one consolidated
        call (recall + reflect through the backend); nothing is polled or prefetched.</p>
        <button class="btn btn-primary" id="runAnalysis">Run analysis &amp; recall memory</button>
        <div id="analysisOut" aria-live="polite"></div></section>`}</div>

    <section class="card"><h2>Actions and outcomes</h2>
      <p class="hint">Suggested → Attempted → engineer-confirmed. Nothing is auto-converted,
      and Suggested/Attempted records are never retained as memory.</p>
      <div id="actionList">${actions.length ? actions.map(actionCard).join("")
        : `<p class="empty">No actions recorded yet.</p>`}</div>
      <h3>Record an action</h3>
      <form id="actionForm" class="form" novalidate>
        ${field("act-text", "Action" + req,
          `<textarea id="act-text" name="action_text" required rows="2" maxlength="${esc(L.action_text || 2000)}"></textarea>`, "", true)}
        ${field("act-state", "State" + req, `<select id="act-state" name="state">
          <option value="suggested">Suggested — proposed, not attempted</option>
          <option value="attempted">Attempted — I tried it, outcome unconfirmed</option></select>`)}
        <div class="field"><label class="check"><input type="checkbox" name="human_approved">
          <span>Human approval for a dangerous action (separate from outcome confirmation)</span></label></div>
        <div class="wide"><button class="btn" type="submit">Record action (not retained)</button></div>
      </form><div id="actionOut" aria-live="polite"></div>
    </section>

    <section class="card" id="outcomeSection"><h2>Confirm an outcome — this is how it learns</h2>
      <p class="hint">Only an engineer-confirmed outcome is retained. Verified successful, Failed and
      Inconclusive are all kept, correctly labelled; only Verified successful means success and resolves the incident.</p>
      <form id="outcomeForm" class="form" novalidate>
        ${field("o-action", "Attempted action", `<select id="o-action" name="action_id">
            <option value="">Direct confirmed record (I attempted it; no action record yet)</option>
            ${attempted.map((a) => `<option value="${esc(a.id)}">Attempted: ${esc(String(a.action_text).slice(0, 90))}</option>`).join("")}
          </select>`, attempted.length ? "" : "No Attempted action exists, so only the direct engineer-attested form is available. Suggested actions must be marked Attempted first.", true)}
        ${field("o-fix", "Fix actually attempted" + req,
          `<textarea id="o-fix" name="fix_attempted" required rows="2" maxlength="${esc(L.action_text || 2000)}"></textarea>`, "", true)}
        ${field("o-state", "Confirmed outcome" + req, `<select id="o-state" name="outcome_state" required>
            <option value="">Choose…</option>
            ${(cfg().outcome_states || []).filter((o) => ["verified_successful","failed","inconclusive"].includes(o.id))
              .map((o) => `<option value="${esc(o.id)}">${esc(o.label)} — ${esc(o.meaning)}</option>`).join("")}
          </select>`, "", true)}
        ${field("o-cause", "Engineer-confirmed cause",
          `<textarea id="o-cause" name="root_cause" rows="2" maxlength="5000"></textarea>`,
          "Optional — an inconclusive outcome may not have one. Do not copy an unverified hypothesis as fact.", true)}
        ${field("o-evidence", "Evidence / verification note",
          `<textarea id="o-evidence" name="evidence" rows="3" maxlength="${esc(L.evidence || 5000)}"></textarea>`,
          "Required for Verified successful: what you checked, and the result.", true)}
        ${field("o-recurrence", "Recurrence / context", `<input id="o-recurrence" name="recurrence" maxlength="2000">`, "", true)}
        <div class="field wide"><label class="check"><input type="checkbox" name="engineer_confirmed">
          <span><b>I am the engineer confirming this outcome.</b> Who and when are recorded server-side from my signed-in account.</span></label></div>
        <div class="field wide"><label class="check"><input type="checkbox" name="human_approved">
          <span>Separate dangerous-fix approval: a human explicitly approved this fix if it involves a destructive action.</span></label></div>
        ${inc.status === "resolved" ? `<div class="field wide"><label class="check"><input type="checkbox" name="reopen">
          <span><b>This incident is resolved.</b> Recording another outcome reopens it — tick to confirm that is intended.</span></label></div>` : ""}
        <div class="wide"><button class="btn btn-primary" type="submit">Review &amp; confirm outcome</button></div>
      </form><div id="outcomeOut" aria-live="polite"></div>
      ${state.retainEvidence.get(String(id))
        ? `<h3>Last retain result</h3>${retainEvidenceHtml(state.retainEvidence.get(String(id)).retain,
            state.retainEvidence.get(String(id)).memory, state.retainEvidence.get(String(id)).duplicate)}` : ""}
      ${retained.length ? `<h3>Memories retained from this incident</h3>${retained.map((m) => memoryCard(m)).join("")}` : ""}
    </section>
    <dialog id="outcomeDialog" aria-labelledby="od-title">
      <h2 id="od-title">Confirm this outcome?</h2>
      <p id="od-summary"></p>
      <p class="hint">This writes the confirmed outcome and retains it as memory. It cannot turn a
      suggestion into success, and a failed or inconclusive result stays labelled that way.</p>
      <p class="btn-row"><button class="btn btn-primary" id="od-confirm">Yes, record confirmed outcome</button>
      <button class="btn btn-ghost" id="od-cancel">Go back</button></p>
    </dialog>

    <div class="grid">
      <section class="card"><h2>Investigation notes</h2>
        ${notes.length ? notes.map((n) => `<article class="memory-card"><p>${esc(n.note)}</p>
          <p class="mut">${esc(n.created_by_name || "unknown")} · ${esc(fmtTime(n.created_at_text))}</p></article>`).join("")
          : `<p class="mut">No notes yet.</p>`}
        <form id="noteForm" class="form" novalidate>
          ${field("n-text", "Add a note" + req,
            `<textarea id="n-text" name="note" required rows="3" maxlength="${esc(L.note || 5000)}"
              placeholder="What did you check? No secrets or personal data."></textarea>`, "", true)}
          <div class="wide"><button class="btn" type="submit">Add note</button></div>
        </form><div id="noteOut" aria-live="polite"></div></section>
      <section class="card"><h2>Timeline — audit history</h2>
        <p class="hint">Who changed what and when, where the backend recorded an actor.</p>
        ${timeline.length ? `<div class="timeline">${timeline.map((t) => `<div class="kind-${["incident","note","action","memory_retained","belief_corrected","outcome"].includes(t.kind) ? t.kind : "other"}">
          <b>${esc(t.title)}</b><div class="mut">${esc(titleCase(t.kind))} · ${esc(fmtTime(t.event_at))}${esc(actorText(t))}</div>
          <div>${esc(t.detail)}</div></div>`).join("")}</div>`
          : `<p class="mut">No timeline events recorded for this incident.</p>`}
      </section>
    </div>`);

  $("#copyId").onclick = async () => {
    try { await navigator.clipboard.writeText(String(inc.id)); toast("Incident ID " + inc.id + " copied."); }
    catch (e) { toast("Copy unavailable in this browser — the ID is " + inc.id + ".", "error"); }
  };
  const runBtn = $("#runAnalysis");
  if (runBtn) runBtn.onclick = async () => {
    setBusy(runBtn, true, "Recalling and analysing…");
    $("#analysisOut").innerHTML = `<p class="loading" role="status">One consolidated call…</p>`;
    try {
      const r = await PKApi.analysis(id);
      if (seq !== state.routeSeq) return;
      updateIncident(r.incident);
      (r.notes || []).forEach((n) => upsert("notes", n));
      (r.actions || []).forEach((a) => upsert("actions", a));
      state.analysisCache.set(String(id), { analysis: r.analysis, diagnosis: r.diagnosis, compare: r.compare });
      render(true);
    } catch (e) { showError($("#analysisOut"), e); setBusy(runBtn, false); }
  };
  $$("[data-record-suggestion]").forEach((btn) => btn.onclick = async () => {
    const s = cached.analysis.suggestions[Number(btn.dataset.recordSuggestion)];
    setBusy(btn, true, "Recording…");
    try {
      const r = await PKApi.addAction(id, { action_text: s.action_text, state: "suggested", source: "ai_suggestion" });
      if (seq !== state.routeSeq) return;
      upsert("actions", r.action); updateIncident(r.incident); pushTimeline(r.timeline_event);
      toast("Recorded as Suggested. Not attempted, not retained."); render(true);
    } catch (e) { toast(errorMessage(e), "error"); setBusy(btn, false); }
  });
  $$("[data-attempt]").forEach((btn) => btn.onclick = async () => {
    const aid = btn.dataset.attempt, box = document.getElementById("approve-" + aid);
    setBusy(btn, true, "Recording…");
    try {
      const r = await PKApi.attemptAction(id, aid, { human_approved: !!(box && box.checked) });
      if (seq !== state.routeSeq) return;
      upsert("actions", r.action); updateIncident(r.incident); pushTimeline(r.timeline_event);
      toast("Marked Attempted — outcome still unconfirmed."); render(true);
    } catch (e) { showError($("#actionOut"), e); setBusy(btn, false); }
  });
  $$("[data-confirm-action]").forEach((btn) => btn.onclick = () => {
    const a = actions.find((x) => sameId(x.id, btn.dataset.confirmAction));
    $("#o-action").value = String(a.id); $("#o-fix").value = a.action_text;
    $("#outcomeSection").scrollIntoView(); $("#o-state").focus();
  });
  $("#actionForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target), btn = $("button[type=submit]", ev.target);
    if (!String(f.get("action_text") || "").trim()) return showError($("#actionOut"), new Error("Action text is required."));
    setBusy(btn, true, "Recording…");
    try {
      const r = await PKApi.addAction(id, { action_text: String(f.get("action_text")).trim(),
        state: f.get("state"), source: "engineer", human_approved: f.has("human_approved") });
      if (seq !== state.routeSeq) return;
      upsert("actions", r.action); updateIncident(r.incident); pushTimeline(r.timeline_event);
      toast("Action recorded as " + r.action.state_label + ". Not retained as memory."); render(true);
    } catch (e) { markFieldErrors(ev.target, e.fieldErrors); showError($("#actionOut"), e); setBusy(btn, false); }
  };
  $("#noteForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target), btn = $("button[type=submit]", ev.target);
    if (!String(f.get("note") || "").trim()) return showError($("#noteOut"), new Error("Note text is required."));
    setBusy(btn, true, "Saving…");
    try {
      const r = await PKApi.addNote(id, { note: String(f.get("note")).trim() });
      if (seq !== state.routeSeq) return;
      upsert("notes", r.note); updateIncident(r.incident); pushTimeline(r.timeline_event);
      toast("Note added."); render(true);
    } catch (e) { showError($("#noteOut"), e); setBusy(btn, false); }
  };

  let pending = null;
  const dialog = $("#outcomeDialog");
  $("#outcomeForm").onsubmit = (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target), v = (k) => String(f.get(k) || "").trim();
    const problems = [];
    if (!v("fix_attempted")) problems.push({ field: "fix_attempted", message: "Fix actually attempted is required." });
    if (!v("outcome_state")) problems.push({ field: "outcome_state", message: "Choose a confirmed outcome." });
    if (v("outcome_state") === "verified_successful" && !v("evidence"))
      problems.push({ field: "evidence", message: "Verified successful requires evidence." });
    if (!f.has("engineer_confirmed"))
      problems.push({ field: "engineer_confirmed", message: "Only an engineer can confirm an outcome — tick the confirmation." });
    if (problems.length) {
      markFieldErrors(ev.target, problems);
      $("#outcomeOut").innerHTML = errorHtml({ message: "Check the confirmation flow. Your entries are preserved.", fieldErrors: problems });
      return;
    }
    /* Stable per form attempt: a retry after a timeout reuses this id, so
       the backend can recognise a duplicate instead of retaining twice. */
    if (!state.outcomeRequestIds[id]) state.outcomeRequestIds[id] = newRequestId();
    pending = { client_request_id: state.outcomeRequestIds[id],
      fix_attempted: v("fix_attempted"), outcome_state: v("outcome_state"),
      root_cause: v("root_cause"), evidence: v("evidence"), recurrence: v("recurrence"),
      engineer_confirmed: true, human_approved: f.has("human_approved"),
      reopen: f.has("reopen"),
      action_id: v("action_id") ? (isNaN(Number(v("action_id"))) ? v("action_id") : Number(v("action_id"))) : null };
    $("#od-summary").textContent =
      `${outcomeLabel(pending.outcome_state)} — “${pending.fix_attempted}”` +
      (pending.evidence ? ` Evidence: ${pending.evidence}` : " No evidence note.") +
      (pending.action_id != null ? " Linked to the selected Attempted action." : " Direct engineer-attested record.");
    if (dialog.showModal) dialog.showModal(); else dialog.setAttribute("open", "");
    $("#od-cancel").focus(); // never land a keyboard user on "confirm"

  };
  $("#od-cancel").onclick = () => dialog.close();
  $("#od-confirm").onclick = async (e) => {
    if (!pending) return;
    setBusy(e.currentTarget, true, "Recording and retaining…");
    try {
      const r = await PKApi.outcome(id, pending);
      dialog.close(); pending = null;
      delete state.outcomeRequestIds[id]; // succeeded (or duplicate recognised): next form is fresh
      upsert("memories", r.memory); upsert("actions", r.action);
      updateIncident(r.incident); pushTimeline(r.timeline_event);
      if (seq !== state.routeSeq) return; // state applied; skip render
      state.retainEvidence.set(String(id),
        { retain: r.retain || {}, memory: r.memory || {}, duplicate: !!r.duplicate });
      toast(r.duplicate
        ? "Duplicate submission recognised — showing the existing retained record, not a new one."
        : `Confirmed outcome retained as ${(r.retain && r.retain.reference) || (r.memory && r.memory.id) || "memory"} via ${(r.retain && r.retain.provider) || "backend"}${r.retain && r.retain.is_hindsight ? "" : " (NOT Hindsight)"}.`);
      render(true);
    } catch (err) { // includes 400 dangerous / 409 transition / 502 saved-but-retain-failed
      dialog.close(); setBusy(e.currentTarget, false); showError($("#outcomeOut"), err);
    }
  };
  wireIncidentOps(inc, seq);
}

/* ---------- Memory Centre ---------- */
function serviceStatusHtml(s) {
  if (!s) return `<p class="mut">Status unavailable.</p>`;
  const row = (name, x) => `<dt>${esc(name)}</dt><dd><b>${esc(x.mode || x.status || "")}</b>
    · ${x.verified === true ? "verified by this check" : x.verified === null
      ? "configured, NOT verified by this request" : "not verified"}
    <br><span class="mut">${esc(x.note || "")}</span></dd>`;
  const llm = s.llm || cfg().llm;
  const llmRow = llm && typeof llm === "object"
    ? `<dt>LLM</dt><dd><b>${esc(llm.mode || "mode not reported")}</b>
      · ${llm.configured === true ? "configured" : llm.configured === false ? "not configured" : "configuration not reported"}
      · ${llm.verified === true ? "verified" : llm.verified === null
        ? "NOT verified by this request" : "not verified"}
      ${llm.provider ? ` · provider ${esc(llm.provider)}` : ""}
      ${llm.model ? ` · model <code>${esc(llm.model)}</code>` : " · model not reported"}
      <br><span class="mut">${esc(llm.note || "The core evidence workflow works without the LLM.")}</span></dd>`
    : `<dt>LLM</dt><dd>status not reported by this backend — the core evidence workflow does not depend on it.</dd>`;
  return `<dl class="facts">${row("Backend", s.backend || {})}${row("Data", s.data || {})}
    ${row("Memory", s.memory || {})}${llmRow}
    <dt>Version</dt><dd>${esc(s.version)} · ${esc(s.product)} (${esc(s.codename)})</dd></dl>
    <p class="hint">Non-secret status only — no keys, tokens or server configuration. Configured is never shown as connected.</p>`;
}

function memoryPage() {
  const b = boot(), seq = state.routeSeq, L = cfg().field_limits || {};
  const live = b.memories.filter((m) => m.source === "live-outcome" || !m.simulated);
  const seed = b.memories.filter((m) => !(m.source === "live-outcome" || !m.simulated));
  const act = b.memory_activity || {}, obs = b.observations || { observations: [] };
  shell("memory", "Memory Centre", `
    ${pageHead("Hindsight Memory Centre", "Persistent memory is the centre of ATHRIX: Retain engineer-confirmed experiences, Recall potentially relevant ones, Reflect over what has accumulated. In mock mode every area says so — mock is never presented as Hindsight.")}
    <section class="card"><h2>Connection state</h2><div id="statusArea">${serviceStatusHtml(cfg().service_status)}</div></section>

    <section class="card"><h2>Retain — experiences actually stored</h2>
      <p>${esc(b.memories.length)} memories: ${esc(live.length)} live engineer-confirmed outcome(s),
      ${esc(seed.length)} simulated bulk-seeded stories. Suggested and Attempted actions are never retained.</p>
      <p class="hint">${esc(act.note || "")}</p>
      <h3>Live confirmed outcomes</h3>
      ${live.length ? live.map((m) => memoryCard(m)).join("")
        : `<p class="empty">No live outcome retained yet. Confirm an outcome on an incident and it will appear here.</p>`}
      <details><summary>Simulated seed stories (${esc(seed.length)})</summary>
        <p class="hint">Bulk-seeded demonstration memory, labelled simulated. A seed “worked” story means the story records that the fix worked — no live verifier is claimed.</p>
        <div id="seedList"></div>
        <p class="btn-row"><button class="btn" type="button" id="seedMore"></button></p></details>
      <details><summary>Locally derived beliefs</summary>
        <p class="hint">${esc(obs.label || "")}</p>
        ${(obs.observations || []).map((o) => `<article class="memory-card"><b>${esc(o.arc)}</b> ${simBadge(o.simulated)}
          <p>${esc(o.belief)}</p>${sourceListHtml("Evidence", o.evidence_incidents || [])}
          ${(o.failed_or_temporary || []).map((f) => `<p>${outcomeBadge(f.outcome_state, f.outcome)} ${esc(f.fix)} <code>${esc(f.incident)}</code></p>`).join("")}
        </article>`).join("") || `<p class="mut">No recurring local beliefs yet.</p>`}</details>
      <h3>Tracked activity</h3>
      ${(act.persistent_retains || []).length ? `<div class="timeline">${act.persistent_retains.map((t) =>
        `<div class="kind-${["incident","note","action","memory_retained","belief_corrected","outcome"].includes(t.kind) ? t.kind : "other"}"><b>${esc(t.title)}</b><div class="mut">${esc(fmtTime(t.event_at))}${esc(actorText(t))}</div><div>${esc(t.detail)}</div>${t.incident_id != null ? `<a href="#/incident/${encodeURIComponent(t.incident_id)}">Open source incident</a>` : ""}</div>`).join("")}</div>`
        : `<p class="mut">No persistent retain events yet.</p>`}
      ${(act.session || []).length ? `<p class="mut">This server process: ${Object.entries(act.session_counts || {})
          .map(([k, v]) => `${esc(k)} × ${esc(v)}`).join(" · ")} (process-local; resets on restart).</p>` : ""}
    </section>

    ${persistenceHtml()}

    <section class="card"><h2>Recall — ask memory directly</h2>
      <form id="recallForm" class="form" novalidate>
        ${field("r-q", "Recall query" + req,
          `<textarea id="r-q" name="query" required rows="3" maxlength="${esc(L.query || 2000)}"
            placeholder="Symptoms, component, change — no secrets"></textarea>`, "", true)}
        ${field("r-service", "Component (optional)", `<input id="r-service" name="service" maxlength="100" list="services">
          <datalist id="services">${(cfg().services || []).map((s) => `<option value="${esc(s.name)}"></option>`).join("")}</datalist>`)}
        ${field("r-limit", "Maximum candidates", `<select id="r-limit" name="limit">
          <option>4</option><option selected>8</option><option>12</option></select>`)}
        <div class="wide"><button class="btn btn-primary" type="submit">Recall</button></div>
      </form><div id="recallOut" aria-live="polite"><p class="mut">No recall run from this page yet.</p></div></section>

    <section class="card"><h2>Reflect — patterns over accumulated memory</h2>
      <form id="reflectForm" class="form" novalidate>
        ${field("rf-q", "Reflection question",
          `<textarea id="rf-q" name="query" rows="2" maxlength="${esc(L.query || 2000)}">What recurring incident patterns should an on-call engineer know?</textarea>`, "", true)}
        <div class="wide"><button class="btn btn-primary" type="submit">Request reflection</button></div>
      </form><div id="reflectOut" aria-live="polite"><p class="mut">No reflection requested yet. None is fabricated to fill this space.</p></div></section>`);

  // Cap the simulated seed list (78 cards is a large DOM): 12 at a time,
  // client-side only, no extra call. Button says exactly what remains.
  let seedShown = 12;
  const drawSeed = () => {
    const list = $("#seedList"), more = $("#seedMore");
    if (!list || !more) return;
    list.innerHTML = seed.slice(0, seedShown).map((m) => memoryCard(m)).join("")
      || `<p class="mut">None.</p>`;
    const left = seed.length - Math.min(seedShown, seed.length);
    more.hidden = left <= 0;
    more.textContent = left > 0
      ? `Show more simulated stories (${left} of ${seed.length} not shown)` : "";
  };
  drawSeed();
  const seedMore = $("#seedMore");
  if (seedMore) seedMore.onclick = () => {
    seedShown += 12; drawSeed();
    const more = $("#seedMore");
    if (more && !more.hidden) more.focus({ preventScroll: true });
  };
  $("#recallForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target), out = $("#recallOut"), btn = $("button[type=submit]", ev.target);
    if (!String(f.get("query") || "").trim()) return showError(out, new Error("A recall query is required."));
    setBusy(btn, true, "Recalling…"); out.innerHTML = `<p class="loading" role="status">Recalling…</p>`;
    try {
      const r = await PKApi.recall({ query: String(f.get("query")).trim(),
        service: String(f.get("service") || "").trim() || null, limit: Number(f.get("limit")) });
      if (seq !== state.routeSeq) return;
      out.innerHTML = `<div class="alert alert-info"><b>${esc(r.label)}</b> · provider ${esc(r.provider)}
        · ${esc(r.memories_in_bank)} memories in bank.<br>
        <span class="mut">This is the provider's raw ranking: candidates, not all relevant. ${esc((r.thresholds || {}).note || "")}
        Thresholds: evidence ${esc((r.thresholds || {}).evidence_threshold)}, minimum top score ${esc((r.thresholds || {}).min_top_score)}.</span></div>
        ${(r.results || []).length ? r.results.map((m) =>
          memoryCard(m) + `<p class="hint">${m.meets_min_top_score ? "Meets" : "Below"} the minimum top-score threshold.</p>`).join("")
          : `<p class="empty">No memories returned. An empty result is a valid answer.</p>`}`;
    } catch (e) { showError(out, e); } finally { setBusy(btn, false); }
  };
  $("#reflectForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target), out = $("#reflectOut"), btn = $("button[type=submit]", ev.target);
    setBusy(btn, true, "Reflecting…"); out.innerHTML = `<p class="loading" role="status">Reflecting over stored memory…</p>`;
    try {
      const r = await PKApi.reflect({ query: String(f.get("query") || "").trim() ||
        "What recurring incident patterns should an on-call engineer know?" });
      if (seq !== state.routeSeq) return;
      out.innerHTML = reflectHtml(r);
    } catch (e) { showError(out, e); } finally { setBusy(btn, false); }
  };
}

function memoryItemPage(key) {
  const m = boot().memories.find((x) => sameId(x.id, key));
  if (!m) return notFoundPage("That memory is not in your organisation's loaded data.");
  shell("memory", "Memory " + m.id, `
    <div class="page-head"><p class="breadcrumb"><a href="#/memory">Memory Centre</a> › <code>${esc(m.id)}</code></p>
    <h1>${esc(m.title || m.id)}</h1>
    <p class="btn-row">${outcomeBadge(m.outcome_state, m.outcome, m.outcome_label)} ${simBadge(m.simulated)}
      <span class="badge">${esc(m.service || "")}</span></p></div>
    <section class="card"><h2>Original retained experience</h2>
      <dl class="facts">
        <dt>Memory ID</dt><dd><code>${esc(m.id)}</code></dd>
        <dt>Source</dt><dd>${esc(titleCase(m.source || (m.simulated ? "seed" : "live outcome")))}</dd>
        <dt>Occurred</dt><dd>${esc(fmtTime(m.occurred_at))}</dd>
        <dt>Environment</dt><dd>${esc(m.environment ? titleCase(m.environment) : "not recorded (seed story)")}</dd>
        <dt>Severity</dt><dd>${esc(m.severity ? titleCase(m.severity) : "not recorded")}</dd>
        <dt>Raw outcome</dt><dd>${esc(m.outcome || "not recorded")}</dd>
        <dt>Confirmed by</dt><dd>${esc(m.confirmed_by_name || (m.simulated ? "nobody live — simulated story" : "not recorded"))}</dd>
        <dt>Confirmed at</dt><dd>${esc(fmtTime(m.confirmed_at))}</dd>
        <dt>Recent change</dt><dd>${esc(m.recent_change || "none recorded")}</dd>
        <dt>Provenance</dt><dd>${esc(titleCase(m.source || (m.simulated ? "seed" : "live outcome")))}
          ${m.source_incident_id != null ? ` · source ${sourceRefHtml(m.source_incident_id)}` : " · no live source incident"}</dd>
        ${m.reference ? `<dt>Retain reference</dt><dd><code class="copyable">${esc(m.reference)}</code></dd>` : ""}
        ${m.retained_at ? `<dt>Retained at</dt><dd>${esc(fmtTime(m.retained_at))}</dd>` : ""}
        ${m.provider ? `<dt>Provider</dt><dd>${esc(m.provider)}${m.is_hindsight === true ? "" : " — NOT Hindsight"}</dd>` : ""}
        ${m.is_hindsight === true && m.document_id ? `<dt>Hindsight document</dt><dd><code class="copyable">${esc(m.document_id)}</code></dd>` : ""}
        ${m.is_hindsight === true && m.bank_id ? `<dt>Hindsight bank</dt><dd><code class="copyable">${esc(m.bank_id)}</code></dd>` : ""}
      </dl>
      <h3>Symptoms</h3><p>${esc(m.symptoms || "")}</p>
      <h3>Fix attempted</h3><p>${esc(m.fix_attempted || "")}</p>
      ${m.recurrence ? `<h3>Recurrence</h3><p>${esc(m.recurrence)}</p>` : ""}
      ${m.root_cause ? `<h3>Recorded cause</h3><p>${esc(m.root_cause)}</p>` : ""}
      ${m.recommended_fix ? `<h3>Recorded recommended fix</h3><p>${esc(m.recommended_fix)}</p>` : ""}
      ${m.first_check ? `<h3>First check</h3><p>${esc(m.first_check)}</p>` : ""}
      ${m.evidence ? `<h3>Evidence</h3><p>${esc(m.evidence)}</p>` : ""}
      ${m.source_incident_id != null
        ? `<p class="btn-row"><a class="btn" href="#/incident/${encodeURIComponent(m.source_incident_id)}">Open source incident #${esc(m.source_incident_id)}</a></p>`
        : `<p class="hint">Seed memory: <code>${esc(m.id)}</code> is itself the original simulated reference; there is no live incident behind it.</p>`}
    </section>`);
}

/* ---------- history ---------- */
function historyPage() {
  const b = boot(), h = state.history, seq = state.routeSeq;
  const services = [...new Set(b.incidents.map((i) => i.service).filter(Boolean))].sort();
  const opt = (v, cur, label) => `<option value="${esc(v)}" ${v === cur ? "selected" : ""}>${esc(label || titleCase(v))}</option>`;
  shell("history", "Investigation history", `
    ${pageHead("Investigation history", "Your organisation's incidents only. The filter bar works instantly on loaded records; Search server runs the same filters through the paginated backend search. Saved views keep a filter set for your team, and exports download exactly what the backend returns. Retained seed memories are a separate population, never mixed into the table.")}
    <section class="card">
      <form id="filterForm" class="filters">
        ${field("h-q", "Search", `<input id="h-q" name="q" type="search" value="${esc(h.q)}" placeholder="Title, component, description, ID">`)}
        ${field("h-status", "Status", `<select id="h-status" name="status"><option value="">All</option>
          ${opt("open", h.status)}${opt("resolved", h.status)}</select>`)}
        ${field("h-sev", "Severity", `<select id="h-sev" name="severity"><option value="">All</option>
          ${(cfg().severities || []).map((s) => opt(s, h.severity)).join("")}</select>`)}
        ${field("h-service", "Component", `<select id="h-service" name="service"><option value="">All</option>
          ${services.map((s) => opt(s, h.service, s)).join("")}</select>`)}
        ${field("h-env", "Environment", `<select id="h-env" name="environment"><option value="">All</option>
          ${(cfg().environments || []).map((e) => opt(e, h.environment)).join("")}</select>`)}
        ${field("h-workflow", "Workflow stage", `<select id="h-workflow" name="workflow_stage"><option value="">All</option>
          ${WORKFLOW_STAGES.map((stage) => opt(stage, h.workflow_stage)).join("")}</select>`)}
        ${field("h-from", "Occurred/created from", `<input id="h-from" name="from" type="date" value="${esc(h.from)}">`)}
        ${field("h-to", "To", `<input id="h-to" name="to" type="date" value="${esc(h.to)}">`)}
        <div class="field"><span class="field-spacer" aria-hidden="true"></span><button class="btn" type="button" id="resetFilters">Reset filters</button></div>
      </form>
      <p class="btn-row" aria-label="History actions">
        <button class="btn" type="button" id="serverSearchBtn">Search server (paginated)</button>
        <button class="btn" type="button" id="exportIncidentsCsv">Export incidents CSV</button>
        <button class="btn" type="button" id="exportIncidentsJson">Export incidents JSON</button></p>
      <div id="historyActionOut" aria-live="polite"></div>
      <div id="serverResults"></div>
      <div id="historyResults"></div>
    </section>
    <section class="card"><h2>Saved views</h2>
      <p class="hint">Save the current search, component, severity, status and workflow filters as a named view, then apply it in one click.</p>
      <form id="savedViewForm" class="form" novalidate>
        ${field("sv-name", "View name" + req, `<input id="sv-name" name="name" required maxlength="120" placeholder="e.g. Open critical, payments">`)}
        <div class="field"><span class="field-spacer" aria-hidden="true"></span>
          <button class="btn btn-primary" type="submit">Save current filters as view</button></div>
      </form>
      <div id="savedViewsArea" aria-live="polite"><p class="loading" role="status">Loading saved views…</p></div>
    </section>
    <section class="card"><h2>Retained memories (separate population)</h2>
      <p class="hint">${esc(b.memories.length)} memories — ${esc(b.memories.filter(isSeedMemory).length)} simulated seed stories,
      ${esc(b.memories.filter((m) => !isSeedMemory(m)).length)} live confirmed outcomes. They are not incidents and are not counted above.</p>
      <p class="btn-row"><a class="btn" href="#/memory">Inspect them in the Memory Centre</a></p></section>`);

  const draw = () => {
    const q = h.q.toLowerCase();
    let rows = b.incidents.filter((i) => {
      const d = dayOf(i.occurred_at || i.created_at_text);
      return (!q || [i.id, i.title, i.service, i.description, i.symptoms].join(" ").toLowerCase().includes(q))
        && (!h.status || i.status === h.status) && (!h.severity || i.severity === h.severity)
        && (!h.service || i.service === h.service) && (!h.environment || i.environment === h.environment)
        && (!h.workflow_stage || i.workflow_stage === h.workflow_stage)
        && (!h.from || (d && d >= h.from)) && (!h.to || (d && d <= h.to));
    });
    const key = { id: (i) => Number(i.id) || 0, title: (i) => i.title || "", service: (i) => i.service || "",
      severity: (i) => ["critical","high","medium","low","unspecified"].indexOf(i.severity),
      status: (i) => i.status || "", updated: (i) => i.updated_at_text || "" }[h.sort] || ((i) => i.updated_at_text || "");
    rows.sort((a, z) => (key(a) < key(z) ? -1 : key(a) > key(z) ? 1 : 0) * h.dir);
    const per = 10, pages = Math.max(1, Math.ceil(rows.length / per));
    h.page = Math.min(Math.max(1, h.page), pages);
    const page = rows.slice((h.page - 1) * per, h.page * per);
    const th = (k, label) => `<th scope="col" ${h.sort === k ? `aria-sort="${h.dir === 1 ? "ascending" : "descending"}"` : ""}>
      <button type="button" data-sort="${esc(k)}">${esc(label)}${h.sort === k ? (h.dir === 1 ? " ▲" : " ▼") : ""}</button></th>`;
    $("#historyResults").innerHTML = !rows.length
      ? `<p class="empty">${b.incidents.length ? "No incidents match these filters." : "No incidents yet — submit the first one."}</p>
         <p class="btn-row">${b.incidents.length ? "" : `<a class="btn btn-primary" href="#/new">Submit new incident</a>`}</p>`
      : `<p class="hint" role="status">${esc(rows.length)} incident(s) · page ${esc(h.page)} of ${esc(pages)}</p>
        <div class="table-wrap"><table><caption class="sr-only">Incidents matching the current filters, sortable columns</caption><thead><tr>${th("id", "ID")}${th("title", "Title")}${th("service", "Component")}
        ${th("severity", "Severity")}<th scope="col">Environment</th>${th("status", "Status")}<th scope="col">Workflow</th><th scope="col">SLA</th>${th("updated", "Last updated")}</tr></thead>
        <tbody>${page.map((i) => `<tr><td>#${esc(i.id)}</td>
          <td><a href="${incidentLink(i)}">${esc(i.title)}</a> ${simBadge(isSimulatedIncident(i))}</td>
          <td>${esc(i.service)}</td><td>${sevBadge(i.severity)}</td><td>${esc(titleCase(i.environment))}</td>
          <td>${statusBadge(i.status)}</td><td>${workflowBadge(i.workflow_stage)}</td><td>${slaBadge(i)}</td>
          <td>${esc(fmtTime(i.updated_at_text))}</td></tr>`).join("")}</tbody></table></div>
        <nav class="pagination" aria-label="History pages">
          <button class="btn btn-small" id="prevPage" ${h.page <= 1 ? "disabled" : ""}>Previous</button>
          <span>Page ${esc(h.page)} of ${esc(pages)}</span>
          <button class="btn btn-small" id="nextPage" ${h.page >= pages ? "disabled" : ""}>Next</button></nav>`;
    /* Redrawing replaces these nodes, so focus is put back where the
       keyboard user left it instead of dropping to the top of the page. */
    $$("[data-sort]").forEach((btn) => btn.onclick = () => {
      if (h.sort === btn.dataset.sort) h.dir *= -1; else { h.sort = btn.dataset.sort; h.dir = 1; }
      draw();
      const again = $(`[data-sort="${btn.dataset.sort}"]`); if (again) again.focus();
    });
    const prev = $("#prevPage"), next = $("#nextPage");
    if (prev) prev.onclick = () => { h.page--; draw(); const el = $("#prevPage"); if (el && !el.disabled) el.focus(); };
    if (next) next.onclick = () => { h.page++; draw(); const el = $("#nextPage"); if (el && !el.disabled) el.focus(); };
  };
  $("#filterForm").addEventListener("input", (ev) => {
    h[ev.target.name] = ev.target.value; h.page = 1; draw();
  });
  $("#filterForm").onsubmit = (ev) => ev.preventDefault();
  $("#resetFilters").onclick = () => {
    Object.assign(h, { q: "", status: "", severity: "", service: "", environment: "", workflow_stage: "", from: "", to: "", page: 1 });
    render(true);
  };
  draw();
  wireHistoryExtras(seq);
}

/* ---------- analytics ---------- */
function analyticsPage() {
  const b = boot(), an = state.analytics;
  const inc = b.incidents.filter((i) => {
    const d = dayOf(i.occurred_at || i.created_at_text);
    return (!an.from || (d && d >= an.from)) && (!an.to || (d && d <= an.to));
  });
  const vol = volumeRows(inc, an.from, an.to);
  /* Stable order: count, then name — ties never reshuffle between loads.
     A missing component is its own row, not silently dropped. */
  const byService = [...counts(inc, (i) => i.service || "(not recorded)")]
    .sort((a, z) => z[1] - a[1] || a[0].localeCompare(z[0]));
  const sev = counts(inc, (i) =>
    (cfg().severities || []).includes(i.severity) ? i.severity : "unspecified");
  const actionStates = counts(b.actions, (a) => a.state);
  const memoryStates = counts(b.memories, (m) => m.outcome_state);
  const states = cfg().outcome_states || [];
  const small = inc.length > 0 && inc.length < 10;
  shell("analytics", "Analytics", `
    ${pageHead("Analytics", "Counts of actual records only — no accuracy, time-saved, resolution-rate or confidence metric is invented, and no chart implies causation or a prediction.")}
    <section class="card"><form id="rangeForm" class="filters">
      ${field("an-from", "Incidents from", `<input id="an-from" name="from" type="date" value="${esc(an.from)}">`)}
      ${field("an-to", "To", `<input id="an-to" name="to" type="date" value="${esc(an.to)}">`)}
      <div class="field"><span class="field-spacer" aria-hidden="true"></span><span class="btn-row no-margin">
        <button class="btn btn-primary" type="submit">Apply range</button>
        <button class="btn btn-ghost" type="button" id="rangeReset">All dates</button></span></div>
    </form>
    <p class="hint" role="status">${esc(inc.length)} incident(s) in range (${esc(vol.rangeText)}).
    ${small ? "That is a very small sample — read these as records, not trends." : ""}
    Outcome charts below cover all loaded records, because actions and memories have their own dates; each chart names its population.</p></section>
    ${!b.incidents.length && !b.actions.length ? `<p class="empty">No incidents or actions yet, so there is nothing honest to chart about your work.
      Simulated seed memory is still shown separately below.</p>` : ""}
    <div class="grid">
      ${barChart("Incidents by component", byService.map(([k, v]) => ({ key: k, label: k, value: v })),
        "incidents", `Population: incidents in the selected range. Time range: ${vol.rangeText}. Ordered by count, then component name. Counts only — a taller bar does not prove a component is the cause.`)}
      ${barChart("Incidents by severity", (cfg().severities || []).map((s) =>
        ({ key: s, label: titleCase(s), value: sev.get(s) || 0 })), "incidents",
        `Population: incidents in the selected range. Time range: ${vol.rangeText}. Fixed severity order; unspecified is kept visible rather than silently dropped.`)}
    </div>
    ${volumeChart("Incident volume over time", vol, "incidents",
      "Zero periods are included as gaps. Seed memories are excluded; a sparse chart is the honest one for a new organisation.")}
    <div class="grid">
      ${barChart("Outcome distribution — action records", withOther(states.map((s) =>
        ({ key: s.id, label: s.label, value: actionStates.get(s.id) || 0 })), b.actions.length), "actions",
        "Population: live action records. Time range: all loaded records — the incident date filter is not applied here. The only place Suggested and Attempted can exist.")}
      ${barChart("Outcome distribution — retained memories", withOther(states.filter((s) =>
        ["verified_successful","failed","inconclusive"].includes(s.id)).map((s) =>
        ({ key: s.id, label: s.label, value: memoryStates.get(s.id) || 0 })), b.memories.length), "memories",
        `Population: ${b.memories.length} retained memories (${b.memories.filter(isSeedMemory).length} simulated seed stories). Time range: all loaded memories — the incident date filter is not applied here. Raw "temporary" counts as Failed, never as success. Never blended with actions or incidents.`)}
    </div>
    <section class="card"><h2>Recurring patterns</h2>
      <p>Patterns are shown only from an actual reflection request, with observed counts separated from interpretation.</p>
      <p class="btn-row"><a class="btn" href="#/memory">Request a reflection in the Memory Centre</a></p></section>`);
  $("#rangeForm").onsubmit = (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target);
    const from = f.get("from") || "", to = f.get("to") || "";
    if (from && to && from > to) { toast("Start date is after end date — range not applied.", "error"); return; }
    an.from = from; an.to = to;
    render(true);
  };
  $("#rangeReset").onclick = () => { an.from = ""; an.to = ""; render(true); };
}

/* ---------- deploy risk & benchmark ---------- */
function toolsPage() {
  const c = cfg(), seq = state.routeSeq;
  shell("tools", "Deploy risk & benchmark", `
    ${pageHead("Deploy risk & benchmark", "Two explicit, one-call tools. Deploy risk asks memory before a change; the benchmark is a simulated sanity check whose caveats travel with every number.")}
    <section class="card"><h2>Before you deploy: has this broken us before?</h2>
      <div class="scenario-grid">${(c.deploy_examples || []).map((e, i) => `
        <button type="button" class="scenario" data-example="${esc(i)}"><b>${esc(e.service)}</b>
        <span>${esc(e.change)}</span></button>`).join("")}</div>
      <form id="riskForm" class="form" novalidate>
        ${field("d-service", "Component" + req, `<input id="d-service" name="service" required maxlength="100" list="services">
          <datalist id="services">${(c.services || []).map((s) => `<option value="${esc(s.name)}"></option>`).join("")}</datalist>`)}
        ${field("d-change", "Planned change" + req,
          `<textarea id="d-change" name="change" required rows="2" maxlength="2000"></textarea>`, "", true)}
        <div class="wide"><button class="btn btn-primary" type="submit">Check deploy risk from memory</button></div>
      </form><div id="riskOut" aria-live="polite"></div></section>
    <section class="card"><h2>Memory on vs off benchmark — simulated sanity check</h2>
      <p class="hint">26 reworded held-out simulated cases. Memory-off is a generic runbook, not a same-LLM
      ablation; cases were designed around the seed patterns. In mock mode retrieval is local TF-IDF, NOT Hindsight.
      It runs only when you press the button.</p>
      <button class="btn btn-primary" id="benchBtn">Run benchmark</button>
      <div id="benchOut" aria-live="polite"></div></section>
    <section class="card"><h2>Pattern model — trained on patterns, not the seed data</h2>
      <p class="hint">Naive Bayes over incident wording and signals, trained on a synthetic pattern corpus
      generated from templates distinct from the 78 seed stories and 26 benchmark cases, and measured on a
      separate held-out set. Advisory only; it is not Hindsight memory.</p>
      <button class="btn btn-primary" id="mlBtn">Show model and held-out metrics</button>
      <div id="mlOut" aria-live="polite"></div>
      <form id="mlPredictForm" class="form" novalidate>
        ${field("ml-text", "Try the pattern model on incident wording",
          `<textarea id="ml-text" name="text" rows="2" maxlength="5000" placeholder="e.g. vendor endpoint returning 502s while our hosts are healthy"></textarea>`, "", true)}
        ${field("ml-fix", "Proposed fix (optional, for temporary-fix risk)",
          `<input id="ml-fix" name="proposed_fix" maxlength="2000" placeholder="e.g. restart it and monitor">`, "", true)}
        <div class="wide"><button class="btn" type="submit">Predict pattern (advisory)</button></div>
      </form><div id="mlPredictOut" aria-live="polite"></div></section>`);

  $$("[data-example]").forEach((btn) => btn.onclick = () => {
    const e = c.deploy_examples[Number(btn.dataset.example)];
    $("#d-service").value = e.service; $("#d-change").value = e.change;
    $("#riskForm").requestSubmit();
  });
  $("#riskForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target), out = $("#riskOut"), btn = $("button[type=submit]", ev.target);
    if (!String(f.get("service") || "").trim() || !String(f.get("change") || "").trim())
      return showError(out, new Error("Component and planned change are both required."));
    setBusy(btn, true, "Recalling…"); out.innerHTML = `<p class="loading" role="status">Recalling incidents like this change…</p>`;
    try {
      const r = await PKApi.deployRisk({ service: String(f.get("service")).trim(), change: String(f.get("change")).trim() });
      if (seq !== state.routeSeq) return;
      out.innerHTML = `<div class="alert ${r.risk_level === "high" ? "alert-error" : r.risk_level === "medium" ? "alert-warning" : "alert-info"}">
          <b>Risk level: ${esc(titleCase(r.risk_level))}</b> — ${esc(r.verdict)}
          <br><span class="mut">Provider ${esc(r.memory_mode)}${r.is_hindsight ? "" : " (mock — NOT Hindsight)"} · history includes labelled simulated stories.</span></div>
        <h3>Why</h3><ul>${(r.reasons || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
        <h3>Suggested pre-checks</h3><ul>${(r.pre_checks || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
        ${doNotDoHtml(r.do_not_do)}
        ${(r.evidence || []).length ? `<h3>Evidence</h3>${r.evidence.map((m) => memoryCard(m)).join("")}` : ""}
        <p class="hint">Decision support only — ATHRIX never deploys, blocks or rolls back anything.</p>`;
    } catch (e) { showError(out, e); } finally { setBusy(btn, false); }
  };
  $("#mlPredictForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target), out = $("#mlPredictOut");
    const text = String(f.get("text") || "").trim();
    if (!text) return showError(out, new Error("Enter incident wording first."));
    out.innerHTML = `<p class="loading" role="status">Predicting…</p>`;
    try {
      const r = await PKApi.mlPredict({ text,
        proposed_fix: String(f.get("proposed_fix") || "").trim() });
      if (seq !== state.routeSeq) return;
      out.innerHTML = mlPatternHtml({ ...r, model_version: r.model_version });
    } catch (e) { showError(out, e); }
  };
  $("#mlBtn").onclick = async (ev) => {
    const out = $("#mlOut"), btn = ev.currentTarget;
    setBusy(btn, true, "Loading model record…");
    out.innerHTML = `<p class="loading" role="status">Loading…</p>`;
    try {
      const r = await PKApi.mlModel();
      if (seq !== state.routeSeq) return;
      const m = r.metrics || {}, pct = (x) => x == null ? "—" : Math.round(x * 1000) / 10 + "%";
      out.innerHTML = `<dl class="facts">
          <dt>Model</dt><dd>${esc(r.model.version)} · ${esc(r.model.algorithm)}</dd>
          <dt>Training examples</dt><dd>${esc(r.model.training_examples)} synthetic pattern examples · vocabulary ${esc(r.model.vocabulary_size)}</dd>
          <dt>Held-out accuracy</dt><dd>${esc(pct(m.accuracy))} · top-3 ${esc(pct(m.top3_accuracy))}</dd>
          <dt>Novel (OOD) rejection</dt><dd>${esc(pct((m.ood || {}).rejection_rate))}</dd>
          <dt>Leakage check</dt><dd>max train/eval similarity ${esc(m.max_train_eval_similarity ?? "—")} ·
            max train/seed+benchmark similarity ${esc(m.max_train_seed_similarity ?? "—")} (threshold 0.5)</dd>
        </dl>
        <div class="table-wrap"><table>
          <caption class="sr-only">Per-pattern precision and recall on the synthetic held-out set</caption>
          <thead><tr><th scope="col">Pattern</th><th scope="col">Precision</th><th scope="col">Recall</th><th scope="col">Support</th></tr></thead>
          <tbody>${Object.entries(m.per_category || {}).map(([k, v]) => `<tr>
            <td>${esc(titleCase(k))}</td><td>${esc(pct(v.precision))}</td>
            <td>${esc(pct(v.recall))}</td><td>${esc(v.support)}</td></tr>`).join("")}</tbody>
        </table></div>
        <p class="hint">${esc(m.caveat || "")} ${esc(r.note || "")}</p>`;
    } catch (e) { showError(out, e); } finally { setBusy(btn, false); }
  };
  $("#benchBtn").onclick = async (ev) => {
    const out = $("#benchOut"), btn = ev.currentTarget;
    setBusy(btn, true, "Measuring 26 simulated cases…");
    out.innerHTML = `<p class="loading" role="status">Measuring…</p>`;
    try {
      const b = await PKApi.benchmark();
      if (seq !== state.routeSeq) return;
      const side = (name, s) => `<div class="memory-card"><p class="kicker">${esc(name)}</p>
        <div class="metric-value metric-value-lg">${esc(s.correct)}/${esc(s.total)}</div>
        <p class="mut">Accuracy on these simulated cases ${esc(s.accuracy)} · repeated failed fixes
        ${esc(s.repeated_failed_fixes)} · average defined steps ${esc(s.avg_defined_steps)}
        (length of a defined step list, not real resolution time)</p></div>`;
      out.innerHTML = `<div class="alert alert-warning"><b>Read this with the numbers:</b> ${esc(b.note)}</div>
        <div class="grid">${side("Memory on · " + b.provider + (b.is_hindsight ? "" : " (mock, NOT Hindsight)"), b.memory_on)}
        ${side("Memory off · generic runbook", b.memory_off)}</div>
        <p>Novel cases correctly answered “no relevant history”: <b>${esc(b.novel_cases.correct_no_history)}/${esc(b.novel_cases.total)}</b>
        · bank: ${esc(b.memories_in_bank)} memories (${esc(b.seed_memories)} simulated seed).</p>
        <details><summary>All 26 cases</summary><div class="table-wrap"><table>
          <caption class="sr-only">All 26 simulated benchmark cases, memory on versus generic runbook</caption>
          <thead><tr><th scope="col">Case</th><th scope="col">Expected</th><th scope="col">Memory on</th><th scope="col">Runbook would do</th></tr></thead>
          <tbody>${(b.cases || []).map((x) => `<tr>
            <td><code>${esc(x.id)}</code> ${esc(x.service)}<div class="mut">${esc(x.symptoms)}</div></td>
            <td>${esc(x.expected_arc || "no history")}</td>
            <td>${x.memory_on.correct ? "Correct" : "Incorrect"}: ${esc(x.memory_on.arc || "no history")}</td>
            <td class="mut">${esc(x.memory_off.recommended_fix)}
              ${x.memory_off.repeats_failed_fix ? `<span class="outcome outcome-failed">Repeats a failed fix</span>` : ""}</td></tr>`).join("")}
          </tbody></table></div></details>`;
    } catch (e) { showError(out, e); } finally { setBusy(btn, false); }
  };
}

/* ---------- settings / help ---------- */
function settingsPage() {
  const c = cfg(), b = boot(), seq = state.routeSeq;
  shell("settings", "Settings & status", `
    ${pageHead("Settings & service status", "Only real, backed controls live here. There is no theme, team, billing, alert or preferences endpoint in this backend, so none is faked.")}
    <section class="card"><h2>Service status</h2><div id="statusArea">${serviceStatusHtml(c.service_status)}</div>
      <p class="btn-row"><button class="btn" id="statusBtn">Re-check status</button></p>
      <dl class="facts">
        <dt>Data mode</dt><dd>${esc(c.data_mode)}</dd>
        <dt>Memory mode</dt><dd>${esc(c.memory_mode)}${c.is_hindsight ? "" : " — NOT Hindsight"}</dd>
        <dt>Baseline</dt><dd>${esc(c.baseline_label || "")}</dd>
        <dt>Organisation</dt><dd>${esc((b.organisation && b.organisation.name) || "")}</dd>
        <dt>Signed in as</dt><dd>${esc((b.user && b.user.name) || "")} · ${esc((b.user && b.user.email) || "")}</dd>
      </dl></section>
    ${shieldPanelHtml()}
    <section class="card"><h2>Display preferences (this browser only)</h2>
      <p class="hint">Stored in this browser's local storage and applied immediately. Not an account setting; no incident data is stored.</p>
      <form id="prefsForm" class="form">
        ${field("p-density", "Density", `<select id="p-density" name="density">
          <option value="comfortable" ${state.prefs.density !== "compact" ? "selected" : ""}>Comfortable</option>
          <option value="compact" ${state.prefs.density === "compact" ? "selected" : ""}>Compact</option></select>`)}
        <div class="field"><label class="check"><input type="checkbox" name="reducedMotion" ${state.prefs.reducedMotion ? "checked" : ""}>
          <span>Reduce motion (your operating-system preference is always respected too)</span></label></div>
        <div class="wide"><button class="btn btn-primary" type="submit">Save display preferences</button></div>
      </form></section>
    <section class="card"><h2>Account security</h2>
      <p class="hint">Your session is held in an HttpOnly cookie JavaScript cannot read, and expires after 24 hours.
      Changing your password revokes every other session.</p>
      <form id="pwForm" class="form">
        ${field("pw-current", "Current password", `<input id="pw-current" name="current_password" type="password" required maxlength="200" autocomplete="current-password">`)}
        ${field("pw-new", "New password (12+ characters)", `<input id="pw-new" name="new_password" type="password" required minlength="12" maxlength="200" autocomplete="new-password">`)}
        ${field("pw-mfa", "MFA code (if MFA is enabled)", `<input id="pw-mfa" name="mfa_code" maxlength="64" autocomplete="one-time-code">`)}
        <div class="wide btn-row"><button class="btn btn-primary" type="submit">Change password</button>
        <button class="btn btn-ghost" type="button" id="revokeBtn">Sign out everywhere</button></div>
      </form><div id="pwOut" aria-live="polite"></div></section>
    <section class="card"><h2>Two-factor authentication (MFA)</h2>
      <div id="mfaArea"><p class="hint">Checking MFA status…</p></div></section>
    <section class="card"><h2>Organisation settings</h2>
      <p class="hint">Require MFA for everyone in this organisation, and set how long records are retained. Saving is a human decision — nothing changes until you press save.</p>
      <div id="orgSettingsArea" aria-live="polite"><p class="loading" role="status">Loading organisation settings…</p></div></section>
    <section class="card"><h2>Active sessions</h2>
      <p class="hint">Revoke a session you do not recognise. Your current session is marked and cannot be revoked here — use Sign out instead.</p>
      <div id="sessionsArea" aria-live="polite"><p class="loading" role="status">Loading sessions…</p></div></section>
    <section class="card"><h2>Audit log</h2>
      <p class="hint">Who changed what, in order. Export downloads the backend audit export as CSV.</p>
      <p class="btn-row"><button class="btn" type="button" id="exportAuditBtn">Export audit CSV</button></p>
      <div id="auditArea" aria-live="polite"><p class="loading" role="status">Loading audit log…</p></div></section>
    <section class="card"><h2>Notification outbox</h2>
      <p class="hint">Queued outbound notifications (for example memory retains or alerts waiting to send). Retry asks the backend to try again — it never invents a delivery.</p>
      <p class="btn-row"><button class="btn" type="button" id="outboxRetryBtn">Retry outbox</button></p>
      <div id="outboxArea" aria-live="polite"><p class="loading" role="status">Loading outbox…</p></div></section>
    <section class="card"><h2>Simulated demo data</h2>
      <p>Seed the 78 labelled simulated stories into this organisation. Idempotent: existing stories are skipped.
      They become memories, not incidents, and stay labelled simulated.</p>
      <button class="btn" id="seedBtn">Seed simulated demo data</button>
      <div id="seedOut" aria-live="polite"></div></section>`);
  $("#pwForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target);
    try {
      await PKApi.changePassword({ current_password: String(f.get("current_password")),
        new_password: String(f.get("new_password")) });
      ev.target.reset(); toast("Password changed. All other sessions revoked.");
    } catch (err) { showError($("#pwOut"), err); }
  };
  $("#revokeBtn").onclick = async () => {
    try { await PKApi.revokeSessions(); } catch (e) { /* sign out locally regardless */ }
    PKApi.clearToken(); state.boot = null; state.analysisCache.clear();
    toast("Signed out everywhere."); location.hash = "#/login";
  };
  (async () => {
    const area = $("#mfaArea"); if (!area) return;
    let st;
    try { st = await PKApi.mfaStatus(); }
    catch (e) { showError(area, e); return; }
    if (seq !== state.routeSeq) return;
    if (!st.mfa_enabled) {
      area.innerHTML = `<p class="hint">MFA is <b>off</b>. Add an authenticator
        app (Google/Microsoft Authenticator, 1Password, …) so a stolen
        password alone cannot sign in.</p>
        <form id="mfaEnrollForm" class="form">
          ${field("mfa-pw", "Confirm your password", `<input id="mfa-pw" name="password" type="password" maxlength="200" autocomplete="current-password">`)}
          <div class="wide"><button class="btn btn-primary" type="submit">Set up MFA</button></div>
        </form><div id="mfaSetupOut" aria-live="polite"></div>`;
      $("#mfaEnrollForm").onsubmit = async (ev) => {
        ev.preventDefault();
        const out = $("#mfaSetupOut");
        try {
          const r = await PKApi.mfaEnroll(
            { password: new FormData(ev.target).get("password") || "" });
          out.innerHTML = `<p>Add this secret to your authenticator app
            (manual entry), then confirm with the 6-digit code it shows.
            The secret is shown only now.</p>
            <p><code>${esc(r.secret)}</code></p>
            <p class="hint">${esc(r.otpauth_uri)}</p>
            <form id="mfaConfirmForm" class="form">
              ${field("mfa-code", "6-digit code", `<input id="mfa-code" name="code" required maxlength="6" autocomplete="one-time-code" inputmode="numeric">`)}
              <div class="wide"><button class="btn btn-primary" type="submit">Confirm and enable MFA</button></div>
            </form><div id="mfaConfirmOut" aria-live="polite"></div>`;
          $("#mfaConfirmForm").onsubmit = async (ev2) => {
            ev2.preventDefault();
            try {
              const done = await PKApi.mfaConfirm(
                { code: new FormData(ev2.target).get("code") });
              $("#mfaConfirmOut").innerHTML =
                `<div class="alert"><b>MFA enabled.</b> Save these recovery
                 codes somewhere safe — each works once and they are shown
                 only now.</div><p><code>${done.recovery_codes.map(esc).join("<br>")}</code></p>`;
              toast("MFA enabled. Other sessions signed out.");
            } catch (e) { showError($("#mfaConfirmOut"), e); }
          };
        } catch (e) { showError(out, e); }
      };
    } else {
      area.innerHTML = `<p class="hint">MFA is <b>on</b> for this account.
        Recovery codes remaining: ${esc(st.recovery_codes_remaining)}.</p>
        <form id="mfaManageForm" class="form">
          ${field("mfa-mpw", "Confirm your password", `<input id="mfa-mpw" name="password" type="password" maxlength="200" autocomplete="current-password">`)}
          ${field("mfa-mcode", "MFA or recovery code", `<input id="mfa-mcode" name="code" required maxlength="64" autocomplete="one-time-code">`)}
          <div class="wide btn-row">
            <button class="btn" type="button" id="mfaRegenBtn">Regenerate recovery codes</button>
            <button class="btn btn-ghost" type="button" id="mfaDisableBtn">Disable MFA</button></div>
        </form><div id="mfaManageOut" aria-live="polite"></div>`;
      $("#mfaManageForm").onsubmit = (ev) => ev.preventDefault();
      const manage = () => { const f = new FormData($("#mfaManageForm"));
        return { password: f.get("password") || "", code: f.get("code") }; };
      $("#mfaRegenBtn").onclick = async () => {
        try {
          const r = await PKApi.mfaRecoveryCodes(manage());
          $("#mfaManageOut").innerHTML =
            `<div class="alert">Old recovery codes no longer work. Save
             these; shown only now.</div><p><code>${r.recovery_codes.map(esc).join("<br>")}</code></p>`;
        } catch (e) { showError($("#mfaManageOut"), e); }
      };
      $("#mfaDisableBtn").onclick = async () => {
        try {
          await PKApi.mfaDisable(manage());
          toast("MFA disabled. Other sessions signed out."); render(true);
        } catch (e) { showError($("#mfaManageOut"), e); }
      };
    }
  })();
  $("#statusBtn").onclick = async (e) => {
    setBusy(e.currentTarget, true, "Checking…");
    try {
      const s = await PKApi.serviceStatus();
      if (seq !== state.routeSeq) return;
      state.config.service_status = s; $("#statusArea").innerHTML = serviceStatusHtml(s);
      toast("Status re-checked. This request probes nothing remote.");
    } catch (err) { showError($("#statusArea"), err); } finally { setBusy(e.currentTarget, false); }
  };
  $("#prefsForm").onsubmit = (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target);
    state.prefs = { density: f.get("density"), reducedMotion: f.has("reducedMotion") };
    savePrefs(); toast("Display preferences saved in this browser.");
  };
  $("#seedBtn").onclick = async (e) => {
    setBusy(e.currentTarget, true, "Seeding…");
    try {
      const r = await PKApi.seedDemo();
      await refreshBoot(); // deliberate second call so the UI shows the seeded bank
      if (seq !== state.routeSeq) return;
      toast(`Seed: ${r.created} created, ${r.skipped} already present. Data refreshed.`);
      render(true);
    } catch (err) { showError($("#seedOut"), err); setBusy(e.currentTarget, false); }
  };
  wireSettingsExtras(seq);
}

function helpPage() {
  const c = cfg();
  shell("help", "Help & about", `
    ${pageHead("Help & about", c.title)}
    <section class="card"><h2>The workflow</h2><ol>
      <li>An engineer submits an incident with component, environment, severity and optional sanitised logs.</li>
      <li>The backend structures it and recalls potentially relevant past experiences through the memory provider.</li>
      <li>Facts, hypotheses, recalled memories and suggestions are shown separately. No relevant memory is a valid answer.</li>
      <li>The engineer investigates and records what was actually attempted.</li>
      <li>Only an engineer-confirmed outcome is retained — Verified successful needs evidence; Failed and Inconclusive are kept as useful history.</li>
      <li>The next similar incident can recall it, and Reflect can surface recurring patterns.</li></ol>
      <p>ATHRIX is decision support. It never executes commands, deploys, or remediates production.</p></section>
    <section class="card"><h2>The trust model</h2>
      <dl class="facts">${(c.outcome_states || []).map((o) =>
        `<dt>${outcomeBadge(o.id, null, o.label)}</dt><dd>${esc(o.meaning)}</dd>`).join("")}</dl>
      <ul>
        <li>A recalled incident is a possible lead, not proof of the same cause.</li>
        <li>Structured summaries and signals are local structuring. An optional server-side
        LLM may add reasoning over the evidence when configured; when no LLM is configured,
        or it is disabled, unavailable or its output is invalid, the incident page says so
        and the core evidence workflow still works. LLM leads are not facts.</li>
        <li>Suggestions are investigation leads with why they may be relevant and what
        evidence is missing. Humans approve actions and confirm outcomes; there is no
        automatic remediation.</li>
        <li>Memory-off is a generic runbook, not a same-LLM ablation.</li>
        <li>Raw “temporary” relief that recurred is shown as Failed (raw: temporary) — never upgraded.</li>
        <li>Simulated stories and mock memory are labelled everywhere they appear. Structured
        data is real local SQLite; mock memory is not Hindsight; configured is not verified.</li>
        <li>Never paste secrets or personal data. Backend redaction is a safety net, not a compliance product.</li>
      </ul></section>
    <section class="card"><h2>SHIELD, SELF-HEAL and FUTUREGUARD</h2>
      <ul>
        <li><b>ATHRIX SHIELD</b> (Settings) shows security posture and Security Monitor
        alerts. Suspicious is not confirmed, and no secret value is ever shown.</li>
        <li><b>ATHRIX SELF-HEAL</b> (Incident Command Centre) shows measured health —
        Healthy, Degraded, Recovering or Unavailable — and only allowlisted, reversible
        recovery a human approves. It does not promise 100% uptime.</li>
        <li><b>ATHRIX FUTUREGUARD</b> asks WHAT COULD BREAK NEXT? from remembered
        history and current signals. A prediction is not a confirmed incident, risk is
        shown as a level with evidence, and no percentage is invented.</li>
        <li><b>Dependency Risk Map</b> (Intelligence) shows blast radius: what depends
        on what, and what to check first if a service breaks.</li>
      </ul></section>
    ${pdfComplianceHtml(null)}
    ${persistenceHtml()}
    <section class="card"><h2>Team ATHRIX</h2>
      <ul>${(c.team || []).map((t) => `<li><b>${esc(t.name)}</b> — ${esc(t.role)}</li>`).join("")}</ul>
      <p class="mut">Codename ${esc(c.codename)} · version ${esc(c.version)} · data: ${esc(c.data_mode)}</p></section>`);
}

function notFoundPage(msg) {
  shell("", "Not found", `${pageHead("Page not found", msg || "That route does not exist in ATHRIX.")}
    <p class="btn-row"><a class="btn btn-primary" href="#/">Go to Incident Command Centre</a>
    <a class="btn" href="#/history">Investigation history</a></p>`);
}

/* ---------- advanced operations ----------
   Command, Intelligence, Runbooks and Integrations, plus the incident
   response controls. Same rules as the rest of ATHRIX: human-in-the-loop
   (the agent recommends and warns; the engineer decides, applies and
   verifies), every dynamic value escaped, sequential calls only (no
   parallel fan-out, no polling), and every section has its own loading,
   empty and error-with-retry state so one failing endpoint never blanks
   a page. Backend payloads are read defensively: a list may arrive as a
   bare array or under items/results, and optional fields render an
   honest "not reported" instead of crashing. */
const WORKFLOW_STAGES = ["new", "acknowledged", "investigating", "mitigated",
  "escalated", "resolved"];
const WORKFLOW_ACTIONS = [
  ["acknowledged", "Acknowledge"], ["investigating", "Start investigating"],
  ["mitigated", "Mark mitigated"], ["escalated", "Escalate"],
];
const asList = (payload, keys) => {
  if (Array.isArray(payload)) return payload;
  if (!payload || typeof payload !== "object") return [];
  for (const key of (keys || ["items", "results", "data"]))
    if (Array.isArray(payload[key])) return payload[key];
  return [];
};
const pick = (obj, keys, fallback) => {
  if (!obj || typeof obj !== "object") return fallback;
  for (const key of keys)
    if (obj[key] !== undefined && obj[key] !== null && obj[key] !== "") return obj[key];
  return fallback;
};
const numVal = (value) => {
  const num = Number(value);
  return value === null || value === undefined || value === "" || !isFinite(num)
    ? null : num;
};
const pctText = (rate) => {
  const num = numVal(rate);
  if (num === null) return "not reported";
  return Math.round(num <= 1 ? num * 100 : num) + "%";
};
const minutesText = (mins) => {
  const num = numVal(mins);
  if (num === null) return "not reported";
  const abs = Math.abs(Math.round(num));
  if (abs < 60) return abs + " min";
  const hrs = Math.floor(abs / 60), rest = abs % 60;
  return hrs + " h" + (rest ? " " + rest + " min" : "");
};
const loadingHtml = (label) =>
  `<p class="loading" role="status">Loading ${esc(label)}…</p>`;
const emptyHtml = (text) => `<p class="empty">${esc(text)}</p>`;
function sectionErrorHtml(err, retryLabel) {
  return `${errorHtml(err)}<p class="btn-row"><button class="btn" type="button" data-retry>${esc(retryLabel || "Retry")}</button></p>`;
}
function wireRetry(area, fn) {
  const btn = area && $("[data-retry]", area);
  if (btn) btn.onclick = () => fn();
}
/* Destructive controls arm first, then act — no accidental one-click
   revoke/delete, and the armed label says exactly what will happen. */
function armConfirm(btn, armedLabel, action) {
  if (btn.dataset.armed === "1") { action(); return; }
  btn.dataset.armed = "1";
  btn.dataset.label = btn.textContent;
  btn.textContent = armedLabel;
  btn.classList.add("btn-danger");
  setTimeout(() => {
    if (btn.isConnected && btn.dataset.armed === "1") {
      btn.dataset.armed = ""; btn.textContent = btn.dataset.label;
      btn.classList.remove("btn-danger");
    }
  }, 6000);
}
async function copyText(text, what) {
  try { await navigator.clipboard.writeText(String(text)); toast(what + " copied."); }
  catch (err) { toast("Copy unavailable in this browser — select the text and copy it manually.", "error"); }
}
/* Export payloads arrive as {filename, content} or {items}; either way
   the file is built locally as a Blob, so no export URL is ever opened
   and the session stays in the central API client. */
function downloadPayload(payload, fallbackName, format) {
  let content = payload && typeof payload.content === "string" ? payload.content : null;
  if (content === null) {
    const items = asList(payload);
    if (format === "csv" && items.length) {
      const cols = Object.keys(items[0]);
      const cell = (val) => '"' + String(val ?? "").replaceAll('"', '""') + '"';
      content = [cols.join(",")].concat(items.map((row) =>
        cols.map((col) => cell(typeof row[col] === "object" && row[col] !== null
          ? JSON.stringify(row[col]) : row[col])).join(","))).join("\n");
    } else {
      content = JSON.stringify(items.length ? items : payload, null, 2);
    }
  }
  const name = String(pick(payload, ["filename", "file_name"], fallbackName))
    .replace(/[^\w.\- ]/g, "_");
  const type = format === "csv" ? "text/csv" : "application/json";
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement("a");
  link.href = url; link.download = name;
  document.body.appendChild(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
  return name;
}
async function runExport(btn, out, call, fallbackName, format) {
  setBusy(btn, true, "Preparing export…");
  try {
    const payload = await call();
    const name = downloadPayload(payload, fallbackName, format);
    toast("Export downloaded: " + name);
    if (out) out.innerHTML = `<div class="alert alert-success" role="status">Export downloaded as <b>${esc(name)}</b>.</div>`;
  } catch (err) {
    if (out) showError(out, err); else toast(errorMessage(err), "error");
  } finally { setBusy(btn, false); }
}

/* ---------- SLA / workflow / priority / verdict badges ---------- */
function slaState(incident) {
  const sla = incident && incident.sla;
  if (!sla || typeof sla !== "object") return { kind: "none", mins: null };
  const mins = numVal(sla.minutes_remaining);
  if (sla.breached === true || (mins !== null && mins < 0))
    return { kind: "breached", mins };
  if (mins !== null && mins <= 60 && incident.status !== "resolved")
    return { kind: "at-risk", mins };
  return { kind: "ok", mins };
}
function slaBadge(incident) {
  const sla = slaState(incident);
  if (sla.kind === "none") return `<span class="badge">SLA not reported</span>`;
  if (sla.kind === "breached")
    return `<span class="badge badge-sla-breached">SLA breached${sla.mins !== null ? " by " + esc(minutesText(sla.mins)) : ""}</span>`;
  if (sla.kind === "at-risk")
    return `<span class="badge badge-sla-risk">SLA at risk — ${esc(minutesText(sla.mins))} left</span>`;
  return `<span class="badge badge-sla-ok">SLA ${sla.mins !== null ? esc(minutesText(sla.mins)) + " left" : "on track"}</span>`;
}
const workflowBadge = (stage) => stage
  ? `<span class="badge badge-workflow badge-workflow-${esc(WORKFLOW_STAGES.includes(stage) ? stage : "other")}">Workflow: ${esc(titleCase(stage))}</span>`
  : `<span class="badge">Workflow not reported</span>`;
const priorityBadge = (priority) => priority
  ? `<span class="badge badge-priority-${esc(["critical", "high", "medium", "low"].includes(priority) ? priority : "other")}">Priority: ${esc(titleCase(priority))}</span>`
  : "";
const verdictBadge = (verdict) => {
  const known = ["proven", "mixed", "risky", "untested"].includes(verdict)
    ? verdict : "untested";
  const sym = { proven: "✓", mixed: "◐", risky: "✕", untested: "?" }[known];
  return `<span class="badge badge-verdict-${esc(known)}"><span aria-hidden="true">${sym}</span> ${esc(titleCase(known))}</span>`;
};

/* ---------- notifications ---------- */
function unreadCount() {
  if (state.notificationsUnread !== null) return state.notificationsUnread;
  const seeded = numVal(boot().notifications_unread);
  return seeded === null ? 0 : seeded;
}
function notificationsBellHtml() {
  const count = unreadCount();
  return `<a class="btn btn-small bell-btn" id="notificationsBell" href="#/"
    aria-label="Notifications${count ? ", " + esc(count) + " unread" : ", none unread"}">${icon("bell")}<span>Notifications</span>${count ? `<span class="bell-count" aria-hidden="true">${esc(count > 99 ? "99+" : count)}</span>` : ""}</a>`;
}
function refreshBell() {
  const bell = $("#notificationsBell");
  if (!bell) return;
  const count = unreadCount();
  bell.setAttribute("aria-label",
    "Notifications" + (count ? ", " + count + " unread" : ", none unread"));
  let badge = $(".bell-count", bell);
  if (count && !badge) {
    badge = document.createElement("span");
    badge.className = "bell-count"; badge.setAttribute("aria-hidden", "true");
    bell.appendChild(badge);
  }
  if (badge) {
    if (count) badge.textContent = count > 99 ? "99+" : String(count);
    else badge.remove();
  }
}
function notificationHtml(note) {
  const title = pick(note, ["title", "subject", "kind"], "Notification");
  const body = pick(note, ["message", "body", "detail", "text"], "");
  const at = pick(note, ["created_at", "created_at_text", "at"], "");
  const unread = !(note.read === true || note.read_at);
  const incidentId = pick(note, ["incident_id"], null);
  return `<article class="memory-card${unread ? " note-unread" : ""}">
    <p><b>${esc(title)}</b> ${unread ? `<span class="badge badge-sla-risk">Unread</span>` : `<span class="badge">Read</span>`}</p>
    ${body ? `<p>${esc(body)}</p>` : ""}
    <p class="mut">${esc(at ? fmtTime(at) : "time not reported")}${incidentId !== null
      ? ` · <a href="#/incident/${encodeURIComponent(incidentId)}">Open incident #${esc(incidentId)}</a>` : ""}</p>
  </article>`;
}
async function wireNotifications(seq) {
  const area = $("#notificationsArea");
  if (!area) return;
  const load = async () => {
    area.innerHTML = loadingHtml("notifications");
    try {
      const payload = await PKApi.listNotifications();
      if (seq !== state.routeSeq) return;
      const notes = asList(payload, ["items", "notifications", "results"]);
      const unread = numVal(pick(payload, ["unread", "unread_count",
        "notifications_unread"], null));
      state.notificationsUnread = unread !== null ? unread
        : notes.filter((note) => !(note.read === true || note.read_at)).length;
      refreshBell();
      area.innerHTML = `
        <p class="hint" role="status">${esc(notes.length)} notification(s) · ${esc(state.notificationsUnread)} unread.</p>
        ${notes.length ? notes.slice(0, 10).map(notificationHtml).join("")
          : emptyHtml("No notifications. SLA warnings, assignments and escalations will appear here.")}
        ${state.notificationsUnread ? `<p class="btn-row"><button class="btn" type="button" id="markReadBtn">Mark all as read</button></p>` : ""}`;
      const markBtn = $("#markReadBtn", area);
      if (markBtn) markBtn.onclick = async () => {
        setBusy(markBtn, true, "Marking read…");
        try {
          await PKApi.markNotificationsRead({});
          state.notificationsUnread = 0; refreshBell();
          toast("Notifications marked as read.");
          if (seq === state.routeSeq) load();
        } catch (err) { toast(errorMessage(err), "error"); setBusy(markBtn, false); }
      };
    } catch (err) {
      if (seq !== state.routeSeq) return;
      area.innerHTML = sectionErrorHtml(err, "Retry notifications");
      wireRetry(area, load);
    }
  };
  return load();
}

/* ---------- Command dashboard extras ---------- */
function incidentMiniList(rows, emptyText) {
  if (!rows.length) return `<p class="mut">${esc(emptyText)}</p>`;
  return `<ul class="mini-list">${rows.slice(0, 6).map((incident) =>
    `<li><a href="${incidentLink(incident)}">#${esc(incident.id)} ${esc(incident.title)}</a>
     ${sevBadge(incident.severity)} ${slaBadge(incident)}
     <span class="mut">${esc(incident.service || "component not recorded")} · ${esc(incident.assignee_name || incident.assignee_email || "Unassigned")}</span></li>`).join("")}</ul>`;
}
function commandExtrasHtml(incidents) {
  const open = incidents.filter((incident) => incident.status === "open");
  const withSla = incidents.filter((incident) => slaState(incident).kind !== "none");
  const breached = open.filter((incident) => slaState(incident).kind === "breached");
  const atRisk = open.filter((incident) => slaState(incident).kind === "at-risk")
    .sort((one, two) => (slaState(one).mins ?? 0) - (slaState(two).mins ?? 0));
  const workflowCounts = counts(open, (incident) =>
    WORKFLOW_STAGES.includes(incident.workflow_stage)
      ? incident.workflow_stage : "not reported");
  const byService = new Map();
  incidents.forEach((incident) => {
    const service = incident.service || "(not recorded)";
    const row = byService.get(service) || { service, total: 0, open: 0 };
    row.total++; if (incident.status === "open") row.open++;
    byService.set(service, row);
  });
  const recurrence = [...byService.values()]
    .sort((one, two) => two.open - one.open || two.total - one.total
      || one.service.localeCompare(two.service)).slice(0, 5);
  const metricCard = (value, label, note, cls) =>
    `<div class="metric ${esc(cls || "")}"><div class="metric-label">${esc(label)}</div>
     <div class="metric-value">${esc(value)}</div><div class="metric-note">${esc(note)}</div></div>`;
  return `
  <div class="metrics" aria-label="SLA summary">
    ${metricCard(breached.length, "SLA breached", withSla.length
      ? "Open incidents past their SLA due time — act on these first."
      : "No SLA data reported by the backend yet, so this is not proof of safety.",
      breached.length ? "metric-danger" : "")}
    ${metricCard(atRisk.length, "SLA at risk", "Open incidents with 60 minutes or less of SLA remaining.",
      atRisk.length ? "metric-warning" : "")}
    ${metricCard(open.filter((incident) => !incident.assignee_email && !incident.assignee_name).length,
      "Unassigned open", "Open incidents with no assignee recorded.")}
    ${metricCard(open.filter((incident) => incident.workflow_stage === "escalated"
      || numVal(incident.escalation_level) > 0).length,
      "Escalated", "Open incidents escalated or above escalation level 0.")}
  </div>
  <div class="grid">
    <section class="card"><h2>SLA breached — needs a human now</h2>
      ${incidentMiniList(breached, withSla.length
        ? "No open incident has breached its SLA."
        : "No SLA data reported for these incidents yet.")}
    </section>
    <section class="card"><h2>SLA at risk (60 minutes or less)</h2>
      ${incidentMiniList(atRisk, "Nothing is inside the last SLA hour right now.")}
    </section>
  </div>
  <div class="grid">
    <section class="card"><h2>Workflow counts (open incidents)</h2>
      ${open.length ? `<div class="table-wrap"><table>
        <caption class="sr-only">Open incidents by workflow stage</caption>
        <thead><tr><th scope="col">Workflow stage</th><th scope="col">Open incidents</th></tr></thead>
        <tbody>${[...workflowCounts.entries()]
          .sort((one, two) => two[1] - one[1] || one[0].localeCompare(two[0]))
          .map(([stage, count]) => `<tr><td>${workflowBadge(stage === "not reported" ? "" : stage)}</td><td>${esc(count)}</td></tr>`).join("")}
        </tbody></table></div>`
        : `<p class="mut">No open incidents, so no workflow counts.</p>`}
      <p class="hint">Acknowledge, investigate, mitigate or escalate from the incident page — a human moves every stage.</p>
    </section>
    <section class="card"><h2>Recurrence risk — top services</h2>
      <p class="hint">From loaded records only: services with the most open and total incidents.
      The Intelligence page shows the backend recurrence-risk analysis.</p>
      ${recurrence.length ? `<div class="table-wrap"><table>
        <caption class="sr-only">Services ranked by open then total incidents</caption>
        <thead><tr><th scope="col">Service</th><th scope="col">Open</th><th scope="col">Total</th></tr></thead>
        <tbody>${recurrence.map((row) => `<tr><td>${esc(row.service)}</td><td>${esc(row.open)}</td><td>${esc(row.total)}</td></tr>`).join("")}
        </tbody></table></div>
      <p class="btn-row"><a class="btn btn-small" href="#/intelligence">Open Intelligence</a></p>`
        : `<p class="mut">No incidents yet, so no recurrence pattern can be shown.</p>`}
    </section>
  </div>
  <section class="card" id="notificationsSection"><h2>Notifications</h2>
    <div id="notificationsArea" aria-live="polite">${loadingHtml("notifications")}</div>
  </section>`;
}

/* ---------- incident response controls ---------- */
function incidentOpsHtml(incident) {
  const stage = incident.workflow_stage || "";
  return `
  <section class="card"><h2>Response control — a human drives this incident</h2>
    <p class="hint">ATHRIX recommends and warns from memory; it never assigns, escalates or
    remediates by itself. Every change below is your decision and is recorded.</p>
    <div class="grid">
      <div>
        <h3>Assignment</h3>
        <p>Currently: <b>${esc(incident.assignee_name || incident.assignee_email || "Unassigned")}</b>${incident.assignee_name && incident.assignee_email ? ` · ${esc(incident.assignee_email)}` : ""}</p>
        <form id="assignForm" class="form" novalidate>
          ${field("assign-email", "Assign to (email)" + req,
            `<input id="assign-email" name="assignee_email" type="email" required maxlength="254"
              value="${esc(incident.assignee_email || "")}" placeholder="engineer@example.org" autocomplete="email">`,
            "The assignee must belong to this organisation.", true)}
          <div class="wide"><button class="btn btn-primary" type="submit">Assign incident</button></div>
        </form><div id="assignOut" aria-live="polite"></div>
      </div>
      <div>
        <h3>Workflow stage</h3>
        <p>Current stage: ${workflowBadge(stage)}
          ${incident.escalation_level ? ` · escalation level ${esc(incident.escalation_level)}` : ""}</p>
        <p class="btn-row" role="group" aria-label="Move workflow stage">
          ${WORKFLOW_ACTIONS.map(([value, label]) =>
            `<button class="btn ${value === "escalated" ? "btn-danger" : ""}" type="button"
              data-workflow="${esc(value)}" aria-pressed="${stage === value ? "true" : "false"}"
              ${stage === value ? "disabled" : ""}>${esc(label)}${stage === value ? " (current)" : ""}</button>`).join("")}
        </p>
        <div id="workflowOut" aria-live="polite"></div>
        <h3>Export</h3>
        <p class="hint">Downloads the organisation incident export from the backend.</p>
        <p class="btn-row">
          <button class="btn btn-small" type="button" id="incidentExportCsv">Export incidents CSV</button>
          <button class="btn btn-small" type="button" id="incidentExportJson">Export incidents JSON</button>
        </p><div id="incidentExportOut" aria-live="polite"></div>
      </div>
    </div>
  </section>

  <section class="card"><h2>Postmortem — learn from this incident</h2>
    <p class="hint">Generate a draft postmortem from the recorded evidence, review it like an
    engineer (not a rubber stamp), then save the confirmed learning so future incidents can
    recall what actually worked and what failed. Mock memory stays labelled mock — NOT Hindsight.</p>
    <p class="btn-row"><button class="btn" type="button" id="postmortemBtn">Generate / view postmortem</button></p>
    <div id="postmortemArea" aria-live="polite"></div>
    <h3>Save postmortem learning</h3>
    <form id="postmortemForm" class="form" novalidate>
      ${field("pm-summary", "Summary" + req,
        `<textarea id="pm-summary" name="summary" required rows="2" maxlength="5000"></textarea>`, "", true)}
      ${field("pm-cause", "Root cause (engineer-confirmed)",
        `<textarea id="pm-cause" name="root_cause" rows="2" maxlength="5000"></textarea>`,
        "Only what the evidence supports — leave blank rather than guessing.", true)}
      ${field("pm-worked", "What worked",
        `<textarea id="pm-worked" name="what_worked" rows="2" maxlength="5000"></textarea>`, "", true)}
      ${field("pm-failed", "What failed",
        `<textarea id="pm-failed" name="what_failed" rows="2" maxlength="5000"></textarea>`,
        "Failed and temporary fixes are valuable memory too — record them honestly.", true)}
      ${field("pm-actions", "Action items (one per line)",
        `<textarea id="pm-actions" name="action_items" rows="3" maxlength="5000"></textarea>`, "", true)}
      <div class="field wide"><label class="check"><input type="checkbox" name="engineer_confirmed">
        <span><b>I reviewed this postmortem as the engineer.</b> Save it as learning for future incidents.</span></label></div>
      <div class="wide"><button class="btn btn-primary" type="submit">Save postmortem learning</button></div>
    </form><div id="postmortemSaveOut" aria-live="polite"></div>
  </section>

  <section class="card"><h2>Runbook recommendation &amp; outcome</h2>
    <p class="hint">Recommendations come from runbook effectiveness — which runbooks worked,
    failed, or are still untested for this kind of incident. Recording the real outcome is
    what makes the next recommendation smarter.</p>
    <p class="btn-row"><button class="btn" type="button" id="runbookRecBtn">Load runbook recommendations</button>
      <a class="btn btn-ghost" href="#/runbooks">Open Runbooks</a></p>
    <div id="runbookRecArea" aria-live="polite"></div>
    <h3>Record a runbook run outcome</h3>
    <form id="runbookRunForm" class="form" novalidate>
      ${field("rr-runbook", "Runbook" + req,
        `<select id="rr-runbook" name="runbook_id" required>
           <option value="">Load recommendations first, then choose…</option></select>`,
        "The list loads with the recommendations above.", true)}
      ${field("rr-outcome", "Outcome" + req,
        `<select id="rr-outcome" name="outcome_state" required>
           <option value="">Choose…</option>
           <option value="verified_successful">Verified successful — I checked it worked</option>
           <option value="failed">Failed — it did not work (including temporary relief)</option>
           <option value="inconclusive">Inconclusive — cannot tell yet</option>
         </select>`)}
      ${field("rr-minutes", "Minutes taken",
        `<input id="rr-minutes" name="minutes" type="number" min="0" max="100000" step="1" inputmode="numeric">`)}
      ${field("rr-notes", "Notes",
        `<textarea id="rr-notes" name="notes" rows="2" maxlength="5000"></textarea>`, "", true)}
      <div class="field wide"><label class="check"><input type="checkbox" name="engineer_confirmed">
        <span><b>I am the engineer confirming this runbook outcome.</b></span></label></div>
      <div class="wide"><button class="btn btn-primary" type="submit">Record runbook outcome</button></div>
    </form><div id="runbookRunOut" aria-live="polite"></div>
  </section>`;
}
function applyIncidentUpdate(payload) {
  const updated = payload && (payload.incident || payload);
  if (updated && updated.id !== undefined && updated.title !== undefined)
    updateIncident(updated);
  if (payload && payload.timeline_event) pushTimeline(payload.timeline_event);
}
function wireIncidentOps(incident, seq) {
  const id = incident.id;
  const assignForm = $("#assignForm");
  if (assignForm) assignForm.onsubmit = async (ev) => {
    ev.preventDefault();
    const email = String(new FormData(ev.target).get("assignee_email") || "").trim();
    const btn = $("button[type=submit]", ev.target);
    if (!email) { showError($("#assignOut"), new Error("Enter the assignee email.")); return; }
    setBusy(btn, true, "Assigning…");
    try {
      const payload = await PKApi.assignIncident(id, { assignee_email: email });
      applyIncidentUpdate(payload);
      if (seq !== state.routeSeq) return;
      toast("Incident assigned to " + email + ".");
      render(true);
    } catch (err) {
      markFieldErrors(ev.target, err.fieldErrors);
      showError($("#assignOut"), err); setBusy(btn, false);
    }
  };
  $$("[data-workflow]").forEach((btn) => btn.onclick = async () => {
    const stage = btn.dataset.workflow;
    setBusy(btn, true, "Updating…");
    try {
      const payload = await PKApi.setWorkflow(id, { stage });
      applyIncidentUpdate(payload);
      if (seq !== state.routeSeq) return;
      toast("Workflow stage: " + titleCase(stage) + ".");
      render(true);
    } catch (err) { showError($("#workflowOut"), err); setBusy(btn, false); }
  });
  const csvBtn = $("#incidentExportCsv"), jsonBtn = $("#incidentExportJson");
  if (csvBtn) csvBtn.onclick = () => runExport(csvBtn, $("#incidentExportOut"),
    () => PKApi.exportIncidents("csv"), "athrix-incidents.csv", "csv");
  if (jsonBtn) jsonBtn.onclick = () => runExport(jsonBtn, $("#incidentExportOut"),
    () => PKApi.exportIncidents("json"), "athrix-incidents.json", "json");

  const pmBtn = $("#postmortemBtn"), pmArea = $("#postmortemArea");
  if (pmBtn) pmBtn.onclick = async () => {
    setBusy(pmBtn, true, "Generating…");
    pmArea.innerHTML = loadingHtml("postmortem");
    try {
      const payload = await PKApi.getPostmortem(id);
      if (seq !== state.routeSeq) return;
      const markdown = String(pick(payload, ["markdown", "content", "text"], ""));
      pmArea.innerHTML = markdown
        ? `<div class="alert alert-info" role="status">Draft postmortem below — review and correct it before saving the learning. It is a draft from recorded evidence, not a verdict.</div>
           <pre class="logs code-block" tabindex="0" aria-label="Postmortem markdown">${esc(markdown)}</pre>
           <p class="btn-row"><button class="btn btn-small" type="button" id="pmCopyBtn">Copy markdown</button>
           <button class="btn btn-small" type="button" id="pmDownloadBtn">Download markdown</button></p>`
        : emptyHtml("The backend returned no postmortem markdown for this incident yet. You can still save the learning form below.");
      const copyBtn = $("#pmCopyBtn", pmArea);
      if (copyBtn) copyBtn.onclick = () => copyText(markdown, "Postmortem markdown");
      const dlBtn = $("#pmDownloadBtn", pmArea);
      if (dlBtn) dlBtn.onclick = () => downloadPayload(
        { filename: "athrix-postmortem-incident-" + id + ".md", content: markdown },
        "athrix-postmortem.md", "md");
    } catch (err) {
      if (seq !== state.routeSeq) return;
      pmArea.innerHTML = sectionErrorHtml(err, "Retry postmortem");
      wireRetry(pmArea, () => pmBtn.onclick());
    } finally { setBusy(pmBtn, false); }
  };
  const pmForm = $("#postmortemForm");
  if (pmForm) pmForm.onsubmit = async (ev) => {
    ev.preventDefault();
    const formData = new FormData(ev.target);
    const value = (key) => String(formData.get(key) || "").trim();
    const btn = $("button[type=submit]", ev.target), out = $("#postmortemSaveOut");
    if (!value("summary")) { showError(out, new Error("A summary is required.")); return; }
    if (!formData.has("engineer_confirmed")) {
      showError(out, new Error("Tick the engineer review confirmation before saving postmortem learning."));
      return;
    }
    setBusy(btn, true, "Saving learning…");
    try {
      const payload = await PKApi.savePostmortem(id, {
        summary: value("summary"), root_cause: value("root_cause"),
        what_worked: value("what_worked"), what_failed: value("what_failed"),
        action_items: value("action_items").split("\n").map((line) => line.trim()).filter(Boolean),
      });
      if (seq !== state.routeSeq) return;
      const retained = payload && payload.retained;
      const queued = payload && payload.queued;
      out.innerHTML = `<div class="alert alert-success" role="status"><b>Postmortem learning saved.</b>
        ${retained ? "Retained as memory for future recall." : ""}
        ${queued ? "Queued for retention — check the outbox in Settings if it does not land." : ""}
        ${!retained && !queued ? "The backend accepted it; retention state was not reported." : ""}
        ${cfg().is_hindsight ? "" : " Mock memory is NOT Hindsight."}</div>`;
      toast("Postmortem learning saved.");
    } catch (err) {
      markFieldErrors(ev.target, err.fieldErrors);
      showError(out, err);
    } finally { setBusy(btn, false); }
  };

  const recBtn = $("#runbookRecBtn"), recArea = $("#runbookRecArea");
  if (recBtn) recBtn.onclick = async () => {
    setBusy(recBtn, true, "Loading…");
    recArea.innerHTML = loadingHtml("runbook recommendations");
    try {
      const overview = await PKApi.intelligenceOverview();
      if (seq !== state.routeSeq) return;
      let recs = asList(overview && overview.runbook_recommendations,
        ["items", "recommendations", "results"]);
      const forService = recs.filter((rec) =>
        !rec.service || rec.service === incident.service);
      if (forService.length) recs = forService;
      const runbooks = asList(await PKApi.listRunbooks(),
        ["items", "runbooks", "results"]);
      if (seq !== state.routeSeq) return;
      recArea.innerHTML = recs.length
        ? `<div class="table-wrap"><table>
            <caption class="sr-only">Recommended runbooks for this incident</caption>
            <thead><tr><th scope="col">Runbook</th><th scope="col">Service</th>
            <th scope="col">Why recommended</th><th scope="col">Success rate</th><th scope="col">Verdict</th></tr></thead>
            <tbody>${recs.map((rec) => `<tr>
              <td><b>${esc(pick(rec, ["title", "name"], "Runbook " + pick(rec, ["runbook_id", "id"], "")))}</b></td>
              <td>${esc(rec.service || "not reported")}</td>
              <td>${esc(pick(rec, ["reason", "note", "why"], "not reported"))}</td>
              <td>${esc(pctText(rec.success_rate))}</td>
              <td>${rec.verdict ? verdictBadge(rec.verdict) : "not reported"}</td></tr>`).join("")}
            </tbody></table></div>`
        : emptyHtml("No runbook recommendation for this incident yet — that is an honest answer, not a gap to fill with a guess. Record outcomes and postmortems so recommendations can form.");
      const select = $("#rr-runbook");
      if (select) {
        const options = runbooks.length ? runbooks : recs;
        select.innerHTML = `<option value="">Choose a runbook…</option>` + options.map((book) => {
          const bookId = pick(book, ["id", "runbook_id"], "");
          return `<option value="${esc(bookId)}">${esc(pick(book, ["title", "name"], "Runbook " + bookId))}${book.service ? " — " + esc(book.service) : ""}</option>`;
        }).join("");
      }
    } catch (err) {
      if (seq !== state.routeSeq) return;
      recArea.innerHTML = sectionErrorHtml(err, "Retry recommendations");
      wireRetry(recArea, () => recBtn.onclick());
    } finally { setBusy(recBtn, false); }
  };
  const runForm = $("#runbookRunForm");
  if (runForm) runForm.onsubmit = async (ev) => {
    ev.preventDefault();
    const formData = new FormData(ev.target);
    const btn = $("button[type=submit]", ev.target), out = $("#runbookRunOut");
    const runbookId = String(formData.get("runbook_id") || "");
    const outcome = String(formData.get("outcome_state") || "");
    if (!runbookId) { showError(out, new Error("Load recommendations and choose a runbook first.")); return; }
    if (!outcome) { showError(out, new Error("Choose the confirmed outcome.")); return; }
    if (!formData.has("engineer_confirmed")) {
      showError(out, new Error("Only an engineer can confirm a runbook outcome — tick the confirmation."));
      return;
    }
    const minutes = numVal(formData.get("minutes"));
    setBusy(btn, true, "Recording…");
    try {
      await PKApi.recordRunbookRun(runbookId, {
        incident_id: isNaN(Number(id)) ? id : Number(id),
        outcome_state: outcome, minutes: minutes === null ? null : Math.round(minutes),
        notes: String(formData.get("notes") || "").trim(),
        engineer_confirmed: true,
      });
      if (seq !== state.routeSeq) return;
      out.innerHTML = `<div class="alert alert-success" role="status"><b>Runbook outcome recorded:</b>
        ${esc(outcomeLabel(outcome))}. Runbook effectiveness now includes this run.</div>`;
      toast("Runbook outcome recorded.");
    } catch (err) {
      markFieldErrors(ev.target, err.fieldErrors);
      showError(out, err);
    } finally { setBusy(btn, false); }
  };
}

/* ---------- Why ATHRIX / PDF compliance panel ----------
   Each required capability phrase is labelled verbatim, with a live
   count from records already loaded (or the effectiveness endpoint).
   A zero is shown as a zero with what would make it non-zero — never
   dressed up as proof. Mock memory stays labelled mock, NOT Hindsight. */
function pdfComplianceHtml(effectiveness) {
  const data = boot();
  const memories = data.memories || [], incidents = data.incidents || [];
  const actions = data.actions || [];
  const liveMemories = memories.filter((memory) => !isSeedMemory(memory));
  const withRootCause = memories.filter((memory) =>
    pick(memory, ["root_cause", "confirmed_cause", "cause"], "")).length;
  const resolutionSteps = actions.length + memories.filter((memory) =>
    pick(memory, ["fix_attempted", "resolution", "resolution_steps"], "")).length;
  const effRows = asList(effectiveness, ["items", "runbooks", "results"]);
  const worked = effRows.reduce((sum, row) => sum + (numVal(row.verified) || 0), 0);
  const failedRuns = effRows.reduce((sum, row) => sum + (numVal(row.failed) || 0), 0);
  const temporary = memories.filter((memory) =>
    memory.raw_outcome === "temporary" || memory.outcome_raw === "temporary"
    || String(memory.outcome_state || "").includes("temporary")).length;
  const postmortemLearning = memories.filter((memory) =>
    String(memory.source || "").includes("postmortem")
    || String(memory.kind || "").includes("postmortem")).length;
  const timed = effRows.filter((row) => numVal(row.avg_minutes) !== null
    && (numVal(row.verified) || 0) > 0);
  const estMinutes = timed.length
    ? Math.round(timed.reduce((sum, row) => sum + numVal(row.avg_minutes), 0) / timed.length)
    : null;
  const breached = incidents.filter((incident) =>
    incident.status === "open" && slaState(incident).kind === "breached").length;
  const atRisk = incidents.filter((incident) =>
    incident.status === "open" && slaState(incident).kind === "at-risk").length;
  const row = (phrase, evidence) =>
    `<tr><td><b>${esc(phrase)}</b></td><td>${esc(evidence)}</td></tr>`;
  return `<section class="card"><h2>Why ATHRIX / PDF compliance</h2>
    <p class="hint">The required capabilities, labelled exactly, with live counts from this
    organisation's records. ATHRIX is self-learning and human-in-the-loop — not self-driving:
    it remembers and recommends, the engineer decides, applies and verifies.
    ${cfg().is_hindsight ? "Memory provider: Hindsight (configured)."
      : "Memory provider: mock — NOT Hindsight, so remembered counts prove the workflow, not Hindsight."}</p>
    <div class="table-wrap"><table>
      <caption class="sr-only">PDF capability phrases with live evidence counts</caption>
      <thead><tr><th scope="col">Capability</th><th scope="col">Live evidence in this organisation</th></tr></thead>
      <tbody>
      ${row("Past incidents remembered",
        memories.length + " retained memories (" + liveMemories.length
        + " live engineer-confirmed, " + (memories.length - liveMemories.length)
        + " labelled simulated seed stories), recalled on similar incidents.")}
      ${row("Root cause",
        withRootCause + " retained memories carry an engineer-confirmed root cause; "
        + "unverified hypotheses are never shown as the cause.")}
      ${row("Resolution steps",
        resolutionSteps + " recorded resolution steps (attempted actions plus confirmed fixes) "
        + "kept with their outcomes.")}
      ${row("Runbooks that worked/failed/were temporary",
        worked + " verified runbook runs, " + failedRuns + " failed runbook runs, "
        + temporary + " temporary-relief outcomes kept labelled Failed (raw: temporary). "
        + "See Runbooks for the effectiveness leaderboard.")}
      ${row("Learns from post-mortems",
        postmortemLearning + " postmortem learnings retained so far; save one from any "
        + "incident page and future similar incidents can recall it.")}
      ${row("Faster fix for similar issue (with est. time)",
        estMinutes !== null
          ? "Est. time from proven runbooks: about " + minutesText(estMinutes)
            + " average for a verified fix. Recommendations show their own success rate."
          : "Est. time not available yet — record a verified runbook run with minutes taken "
            + "and the estimate appears here from real runs, not a guess.")}
      ${row("Production-down speed/SLA",
        breached + " open incidents SLA breached, " + atRisk + " at risk within 60 minutes. "
        + "Command lists them first so production-down work starts with what is already late.")}
      </tbody></table></div>
    <p class="btn-row"><a class="btn btn-small" href="#/">Incident Command Centre</a>
      <a class="btn btn-small" href="#/runbooks">Runbooks that worked</a>
      <a class="btn btn-small" href="#/memory">Past incidents remembered</a></p>
  </section>`;
}

/* ---------- ATHRIX SHIELD / SELF-HEAL / FUTUREGUARD ----------
   Naming layer over the advanced backend. Same discipline as the rest
   of ATHRIX: whitelisted fields only (a secret value can never reach
   the page even if a payload carried one), every dynamic value
   escaped, sequential calls, and each panel has its own loading,
   empty and error-with-retry state. Predicted, suspicious, simulated
   and confirmed are always labelled as different things. */
function deepPick(obj, paths, fallback) {
  for (const path of paths) {
    let cur = obj;
    for (const key of path) {
      if (!cur || typeof cur !== "object") { cur = undefined; break; }
      cur = cur[key];
    }
    if (cur !== undefined && cur !== null && cur !== "") return cur;
  }
  return fallback;
}
function itemText(value) {
  if (value === null || value === undefined || value === "") return "";
  if (typeof value === "object") {
    const picked = pick(value, ["text", "summary", "title", "name", "signal",
      "detail", "description", "action", "step", "label", "service"], "");
    return picked ? String(picked) : "";
  }
  return String(value);
}
function itemList(value) {
  if (value === null || value === undefined || value === "") return [];
  const rows = Array.isArray(value) ? value : [value];
  return rows.flatMap((entry) => Array.isArray(entry) ? itemList(entry)
    : [itemText(entry)]).filter(Boolean);
}
function labelledListHtml(label, value, emptyText) {
  const items = itemList(value);
  if (!items.length)
    return `<h4>${esc(label)}</h4><p class="mut">${esc(emptyText)}</p>`;
  return `<h4>${esc(label)}</h4><ul>${items.map((entry) =>
    `<li>${esc(entry)}</li>`).join("")}</ul>`;
}
function boolText(value) {
  if (value === true) return "Yes";
  if (value === false) return "No";
  if (value === undefined || value === null || value === "")
    return "not reported";
  return String(value);
}
function countOrText(value) {
  const num = numVal(value);
  if (num !== null) return String(num);
  return value === undefined || value === null || value === ""
    ? "not reported" : String(value);
}
function riskLevelOf(entry) {
  const raw = String(pick(entry, ["risk_level", "level", "risk", "severity"],
    "")).toLowerCase();
  if (raw === "med") return "medium";
  return ["low", "medium", "high", "critical"].includes(raw) ? raw : "";
}
function riskBadge(entry) {
  const level = riskLevelOf(entry);
  if (!level) return `<span class="badge">Risk level: not reported</span>`;
  return `<span class="badge badge-level-${esc(level)}">Risk level: ${esc(titleCase(level))}</span>`;
}

/* ----- Incident Command Centre summary (GET /api/command-centre) ----- */
function commandCentrePanelHtml() {
  return `<section class="card" id="commandCentreSection">
    <h2>Incident Command Centre — live summary</h2>
    <p class="hint">Actual incidents, measured health, security alerts and
    predictions in one place. Actual, predicted and simulated are never
    blended into one number.</p>
    <div id="commandCentreArea" aria-live="polite">${loadingHtml("Incident Command Centre summary")}</div>
  </section>`;
}
function commandCentreHtml(payload) {
  const root = (payload && (payload.command_centre || payload.summary))
    || payload || {};
  const open = deepPick(root, [["incidents", "open"], ["open_incidents"],
    ["incidents_open"], ["actual", "open_incidents"]], null);
  const suspicious = deepPick(root, [["security", "suspicious"],
    ["shield", "suspicious_count"], ["security_alerts", "suspicious"],
    ["suspicious_alerts"]], null);
  const confirmed = deepPick(root, [["security", "confirmed"],
    ["shield", "confirmed_count"], ["security_alerts", "confirmed"],
    ["confirmed_alerts"]], null);
  const health = deepPick(root, [["selfheal", "state"], ["self_heal", "state"],
    ["health", "state"], ["health_state"], ["selfheal_state"]], "");
  const topRisk = deepPick(root, [["futureguard", "top_risk_level"],
    ["futureguard", "highest_risk"], ["future_guard", "top_risk_level"],
    ["top_risk_level"]], "");
  const predictions = deepPick(root, [["futureguard", "predictions"],
    ["futureguard", "count"], ["futureguard_count"]], null);
  const deployRisk = deepPick(root, [["deploy_risk", "level"],
    ["deploy_risk"], ["deployment_risk"]], "");
  const actions = asList(root, ["action_items", "actions", "next_actions"]);
  const metric = (value, label, note) => `<div class="metric">
    <div class="metric-label">${esc(label)}</div>
    <div class="metric-value">${esc(value)}</div>
    <div class="metric-note">${esc(note)}</div></div>`;
  if (open === null && suspicious === null && confirmed === null && !health
      && !topRisk && predictions === null && !deployRisk && !actions.length)
    return emptyHtml("No Incident Command Centre summary reported yet. "
      + "The panels below still show what each part of ATHRIX reports on its own.");
  return `<div class="metrics" aria-label="Incident Command Centre summary">
    ${metric(countOrText(open), "Open incidents (actual)",
      "Real records in this organisation, not predictions.")}
    ${metric(countOrText(suspicious) + " suspicious / "
      + countOrText(confirmed) + " confirmed",
      "ATHRIX SHIELD security alerts",
      "Suspicious is a signal to check, not a confirmed breach.")}
    ${metric(health ? titleCase(health) : "not reported",
      "ATHRIX SELF-HEAL health",
      "Measured checks only — no uptime promise.")}
    ${metric(topRisk ? titleCase(topRisk)
      : (predictions !== null ? countOrText(predictions) + " prediction(s)"
        : "not reported"),
      "ATHRIX FUTUREGUARD top risk (predicted)",
      "A prediction to prepare for, not a confirmed incident.")}
    ${metric(deployRisk ? titleCase(deployRisk) : "not reported",
      "Deploy risk", "As reported by the backend; a human still decides.")}
  </div>
  ${actions.length ? labelledListHtml("Action items for a human", actions,
    "No action items reported.") : ""}`;
}
async function loadCommandCentrePanel(seq) {
  const area = $("#commandCentreArea");
  if (!area) return;
  area.innerHTML = loadingHtml("Incident Command Centre summary");
  try {
    const payload = await PKApi.commandCentre();
    if (seq !== state.routeSeq) return;
    area.innerHTML = commandCentreHtml(payload);
  } catch (err) {
    if (seq !== state.routeSeq) return;
    area.innerHTML = sectionErrorHtml(err, "Retry Command Centre summary");
    wireRetry(area, () => loadCommandCentrePanel(seq));
  }
}

/* ----- ATHRIX SHIELD (Settings; GET /api/shield/status) ----- */
function shieldPanelHtml() {
  return `<section class="card" id="shieldSection">
    <h2>ATHRIX SHIELD — security posture &amp; Security Monitor</h2>
    <p class="hint">Secrets stay backend-only and no secret value is ever
    shown here. Suspicious activity is labelled suspicious until a human
    confirms it — suspicious is not a confirmed breach, and no critical
    service is disabled automatically.</p>
    <div id="shieldArea" aria-live="polite">${loadingHtml("ATHRIX SHIELD")}</div>
  </section>`;
}
function shieldHtml(payload) {
  const root = (payload && (payload.shield || payload.security)) || payload || {};
  const postureRaw = pick(root, ["posture", "security_posture", "status",
    "level", "overall"], "");
  const posture = postureRaw && typeof postureRaw === "object"
    ? pick(postureRaw, ["level", "status", "label", "summary"], "")
    : postureRaw;
  const alerts = asList(root, ["alerts", "security_alerts", "events", "items"]);
  const hasAlerts = ["alerts", "security_alerts", "events", "items"]
    .some((key) => Array.isArray(root[key]));
  const classify = (alert) => {
    const raw = String(pick(alert, ["classification", "status", "kind",
      "state"], "")).toLowerCase();
    return raw.includes("confirm") ? "confirmed"
      : raw.includes("suspicious") ? "suspicious" : "";
  };
  const suspicious = pick(root, ["suspicious_count", "suspicious"], null);
  const confirmed = pick(root, ["confirmed_count", "confirmed"], null);
  const mfa = (root.mfa && typeof root.mfa === "object") ? root.mfa : {};
  const sessions = (root.sessions && typeof root.sessions === "object")
    ? root.sessions : {};
  const apiKeys = (root.api_keys && typeof root.api_keys === "object")
    ? root.api_keys : {};
  const coverage = pick(mfa, ["coverage", "enrolled_rate", "enabled_rate"], null);
  const checks = asList(root, ["checks", "controls", "posture_checks"]);
  const fact = (label, value) => `<dt>${esc(label)}</dt><dd>${esc(value)}</dd>`;
  return `
  <dl class="facts">
    ${fact("Security posture", posture ? titleCase(posture) : "not reported")}
    ${fact("Suspicious alerts (not confirmed)", suspicious !== null
      ? countOrText(suspicious)
      : (hasAlerts ? String(alerts.filter((alert) =>
          classify(alert) === "suspicious").length) : "not reported"))}
    ${fact("Confirmed alerts", confirmed !== null ? countOrText(confirmed)
      : (hasAlerts ? String(alerts.filter((alert) =>
          classify(alert) === "confirmed").length) : "not reported"))}
    ${fact("MFA required for everyone", boolText(pick(root,
      ["mfa_required", "require_mfa"], pick(mfa, ["required"], null))))}
    ${fact("MFA coverage", coverage !== null ? pctText(coverage)
      : boolText(pick(mfa, ["enabled", "enrolled"], null)))}
    ${fact("Active sessions", countOrText(pick(root, ["active_sessions"],
      pick(sessions, ["active", "count", "total"], null))))}
    ${fact("API keys (active)", countOrText(pick(root, ["active_api_keys"],
      pick(apiKeys, ["active", "count", "total"], null))))}
  </dl>
  <p class="hint">Manage MFA and sessions on this page; create, rotate or
  revoke API keys in <a href="#/integrations">Integrations</a>. Response to
  an alert is human-led: alert, contain, revoke, preserve evidence, notify,
  then retain the verified outcome.</p>
  ${checks.length ? `<h3>Security checks</h3><div class="table-wrap"><table>
    <caption class="sr-only">ATHRIX SHIELD security posture checks</caption>
    <thead><tr><th scope="col">Check</th><th scope="col">Status</th>
    <th scope="col">Detail</th></tr></thead>
    <tbody>${checks.map((check) => `<tr>
      <td><b>${esc(pick(check, ["name", "check", "title"], "not reported"))}</b></td>
      <td>${esc(titleCase(pick(check, ["status", "state", "result"],
        "not reported")))}</td>
      <td>${esc(pick(check, ["detail", "note", "description"], ""))}</td>
    </tr>`).join("")}</tbody></table></div>`
    : emptyHtml("No SHIELD posture checks reported yet.")}
  <h3>Security Monitor alerts</h3>
  ${alerts.length ? alerts.slice(0, 10).map((alert) => {
    const kind = classify(alert);
    const at = pick(alert, ["created_at", "at", "detected_at"], "");
    return `<article class="memory-card">
      <p><b>${esc(pick(alert, ["title", "kind", "event", "name"],
        "Security alert"))}</b>
      ${kind === "confirmed"
        ? `<span class="badge badge-confirmed">Confirmed</span>`
        : kind === "suspicious"
          ? `<span class="badge badge-suspicious">Suspicious — not confirmed</span>`
          : `<span class="badge">Classification not reported</span>`}
      ${alert.severity ? sevBadge(alert.severity) : ""}</p>
      ${pick(alert, ["detail", "description", "summary"], "")
        ? `<p>${esc(pick(alert, ["detail", "description", "summary"], ""))}</p>` : ""}
      <p class="mut">${esc(at ? fmtTime(at) : "time not reported")}</p>
    </article>`;
  }).join("")
    : emptyHtml("No security alerts reported. That is the backend's report, "
      + "not a guarantee that nothing could happen.")}`;
}
async function loadShieldPanel(seq) {
  const area = $("#shieldArea");
  if (!area) return;
  area.innerHTML = loadingHtml("ATHRIX SHIELD");
  try {
    const payload = await PKApi.shieldStatus();
    if (seq !== state.routeSeq) return;
    area.innerHTML = shieldHtml(payload);
  } catch (err) {
    if (seq !== state.routeSeq) return;
    area.innerHTML = sectionErrorHtml(err, "Retry ATHRIX SHIELD");
    wireRetry(area, () => loadShieldPanel(seq));
  }
}

/* ----- ATHRIX SELF-HEAL (GET /api/selfheal/status,
   POST /api/selfheal/recover) ----- */
function selfHealPanelHtml() {
  return `<section class="card" id="selfHealSection">
    <h2>ATHRIX SELF-HEAL — health &amp; allowlisted recovery</h2>
    <p class="hint">Measured health only: Healthy, Degraded, Recovering or
    Unavailable. SELF-HEAL repairs recoverable faults with allowlisted,
    reversible steps a human approves — it never deletes data, disables
    authentication or restarts a critical service on its own, and it does
    not promise 100% uptime.</p>
    <div id="selfHealArea" aria-live="polite">${loadingHtml("ATHRIX SELF-HEAL")}</div>
    <p class="btn-row">
      <button class="btn" type="button" id="selfHealRecheckBtn">Recheck health</button>
      <button class="btn" type="button" id="selfHealRetryOutboxBtn">Retry outbox (human-approved)</button>
      <button class="btn" type="button" id="selfHealRecoverBtn">Run allowlisted recovery (human-approved)</button>
    </p>
    <div id="selfHealOut" aria-live="polite"></div>
  </section>`;
}
function selfHealStateOf(root) {
  const raw = String(pick(root, ["state", "status", "health", "overall"],
    "")).toLowerCase();
  if (["healthy", "ok", "up"].includes(raw)) return "healthy";
  if (["degraded", "warning", "partial"].includes(raw)) return "degraded";
  if (["recovering", "recovery"].includes(raw)) return "recovering";
  if (["unavailable", "down", "failed"].includes(raw)) return "unavailable";
  return "";
}
function selfHealHtml(payload) {
  const root = (payload && (payload.selfheal || payload.self_heal
    || payload.health)) || payload || {};
  const healthState = selfHealStateOf(root);
  const checks = asList(root, ["checks", "components", "services", "items"]);
  const log = asList(root, ["recovery_log", "recovery_events", "events",
    "log", "history"]);
  const outbox = (root.outbox && typeof root.outbox === "object")
    ? root.outbox : {};
  const memory = pick(root, ["memory_status", "hindsight_status",
    "memory"], "");
  const checkedAt = pick(root, ["checked_at", "updated_at", "at"], "");
  return `
  <p>${healthState
    ? `<span class="badge badge-state-${esc(healthState)}">SELF-HEAL state: ${esc(titleCase(healthState))}</span>`
    : `<span class="badge">SELF-HEAL state: not reported</span>`}
    <span class="mut">States are Healthy / Degraded / Recovering / Unavailable.
    ${checkedAt ? "Last checked " + esc(fmtTime(checkedAt)) + "." : ""}</span></p>
  ${memory ? `<p class="hint">Memory: ${esc(typeof memory === "object"
    ? pick(memory, ["status", "state", "detail"], "not reported") : memory)}.
    If Hindsight is down, incident intake is preserved, memory is labelled
    unavailable (never faked), and retains wait in the retry queue.</p>` : ""}
  <p class="btn-row" role="status">
    <span class="badge">Outbox pending: ${esc(countOrText(
      pick(outbox, ["pending", "pending_count", "queued"], null)))}</span>
    <span class="badge">Outbox failed: ${esc(countOrText(
      pick(outbox, ["failed", "failed_count"], null)))}</span></p>
  ${checks.length ? `<h3>Health checks</h3><div class="table-wrap"><table>
    <caption class="sr-only">ATHRIX SELF-HEAL measured health checks</caption>
    <thead><tr><th scope="col">Check</th><th scope="col">Status</th>
    <th scope="col">Detail</th></tr></thead>
    <tbody>${checks.map((check) => `<tr>
      <td><b>${esc(pick(check, ["name", "check", "component", "service"],
        "not reported"))}</b></td>
      <td>${esc(titleCase(pick(check, ["status", "state", "result"],
        "not reported")))}</td>
      <td>${esc(pick(check, ["detail", "note", "description"], ""))}${numVal(
        pick(check, ["latency_ms"], null)) !== null
        ? ` <span class="mut">(${esc(numVal(check.latency_ms))} ms measured)</span>` : ""}</td>
    </tr>`).join("")}</tbody></table></div>`
    : emptyHtml("No SELF-HEAL health checks reported yet. Recheck health, "
      + "or check the backend is running — nothing is invented here.")}
  <h3>Recovery log</h3>
  ${log.length ? `<div class="table-wrap"><table>
    <caption class="sr-only">ATHRIX SELF-HEAL recovery log</caption>
    <thead><tr><th scope="col">When</th><th scope="col">Action</th>
    <th scope="col">Result</th><th scope="col">Detail</th></tr></thead>
    <tbody>${log.slice(0, 10).map((entry) => {
      const at = pick(entry, ["at", "created_at", "time"], "");
      return `<tr><td>${esc(at ? fmtTime(at) : "not reported")}</td>
      <td><b>${esc(pick(entry, ["action", "kind", "title"], "not reported"))}</b></td>
      <td>${esc(titleCase(pick(entry, ["result", "status", "outcome"],
        "not reported")))}</td>
      <td>${esc(pick(entry, ["detail", "note", "description"], ""))}</td></tr>`;
    }).join("")}</tbody></table></div>`
    : emptyHtml("No recovery actions recorded yet. When an allowlisted "
      + "recovery runs, it is logged here with its result.")}`;
}
async function loadSelfHealPanel(seq) {
  const area = $("#selfHealArea");
  if (!area) return;
  area.innerHTML = loadingHtml("ATHRIX SELF-HEAL");
  try {
    const payload = await PKApi.selfHealStatus();
    if (seq !== state.routeSeq) return;
    area.innerHTML = selfHealHtml(payload);
  } catch (err) {
    if (seq !== state.routeSeq) return;
    area.innerHTML = sectionErrorHtml(err, "Retry ATHRIX SELF-HEAL");
    wireRetry(area, () => loadSelfHealPanel(seq));
  }
}
function wireSelfHealButtons(seq) {
  const recheck = $("#selfHealRecheckBtn");
  const retryOutbox = $("#selfHealRetryOutboxBtn");
  const recover = $("#selfHealRecoverBtn");
  const out = $("#selfHealOut");
  if (recheck) recheck.onclick = async () => {
    setBusy(recheck, true, "Rechecking…");
    try { await loadSelfHealPanel(seq); }
    finally { setBusy(recheck, false); }
  };
  if (retryOutbox) retryOutbox.onclick = () =>
    armConfirm(retryOutbox, "Confirm retry outbox? (human-approved)",
      async () => {
        setBusy(retryOutbox, true, "Retrying outbox…");
        try {
          const payload = await PKApi.retryOutbox();
          if (seq !== state.routeSeq) return;
          const sent = pick(payload, ["sent", "delivered", "retried",
            "processed"], null);
          if (out) out.innerHTML = `<div class="alert alert-success" role="status">
            <b>Outbox retry requested by you.</b>${sent !== null
              ? " Processed " + esc(sent) + " item(s) as reported." : ""}
            A queued item is only delivered when the backend says so.</div>`;
          toast("Outbox retry requested.");
          await loadSelfHealPanel(seq);
        } catch (err) { if (out) showError(out, err); }
        finally { setBusy(retryOutbox, false); }
      });
  if (recover) recover.onclick = () =>
    armConfirm(recover, "Confirm allowlisted recovery? (human-approved)",
      async () => {
        setBusy(recover, true, "Running recovery…");
        try {
          const payload = await PKApi.selfHealRecover({
            action: "allowlisted_recovery",
            human_approved: true, human_confirmed: true });
          if (seq !== state.routeSeq) return;
          const detail = pick(payload, ["detail", "message", "summary",
            "result", "status"], "");
          if (out) out.innerHTML = `<div class="alert alert-success" role="status">
            <b>Allowlisted recovery requested by you.</b>${detail
              ? " " + esc(detail) : ""}
            Health is rechecked below; a recovery is only done when the
            checks say so.</div>`;
          toast("Allowlisted recovery requested.");
          await loadSelfHealPanel(seq);
        } catch (err) { if (out) showError(out, err); }
        finally { setBusy(recover, false); }
      });
}

/* ----- ATHRIX FUTUREGUARD (GET /api/futureguard,
   POST /api/futureguard/ack | /api/futureguard/outcome) ----- */
function futureGuardPanelHtml(suffix) {
  return `<section class="card" id="futureGuardSection-${esc(suffix)}">
    <h2>ATHRIX FUTUREGUARD — WHAT COULD BREAK NEXT?</h2>
    <p class="hint">Predictions from remembered history, recurrence,
    dependencies and current signals, so employees can prepare. A
    prediction is <b>predicted — not confirmed</b>: risk is a level
    (Low / Medium / High / Critical) with its signals and evidence, and
    no percentage is invented. Only a verified outcome you record is
    retained as learning.</p>
    <div id="futureGuardArea-${esc(suffix)}" aria-live="polite">${loadingHtml("ATHRIX FUTUREGUARD")}</div>
  </section>`;
}
function futureGuardHtml(payload) {
  const root = (payload && (payload.futureguard || payload.future_guard))
    || payload || {};
  const rows = asList(root, ["predictions", "risks", "items", "alerts",
    "results"]);
  const summary = pick(root, ["summary", "note", "detail"], "");
  if (!rows.length)
    return `${summary ? `<p>${esc(summary)}</p>` : ""}${emptyHtml(
      "No FUTUREGUARD predictions reported yet. As confirmed outcomes, "
      + "recurrence and dependency data accumulate, what could break next "
      + "will be listed here with its evidence — predicted, never "
      + "presented as already confirmed.")}`;
  return `${summary ? `<p>${esc(summary)}</p>` : ""}${rows.slice(0, 8).map((row) => {
    const predId = pick(row, ["id", "prediction_id", "risk_id"], null);
    const statusRaw = String(pick(row, ["status", "state", "outcome"],
      "")).toLowerCase();
    const confirmed = statusRaw.includes("confirm")
      || statusRaw === "happened" || row.confirmed === true;
    const acknowledged = statusRaw.includes("ack")
      || !!pick(row, ["acknowledged_at", "ack_at"], "");
    const windowText = pick(row, ["time_window", "window", "when"], "");
    const confidence = pick(row, ["confidence_note", "confidence_limits",
      "confidence"], "");
    const score = numVal(pick(row, ["risk_score", "score"], null));
    return `<article class="memory-card">
      <p><b>${esc(pick(row, ["title", "service", "component", "name"],
        "Predicted risk"))}</b>
      ${pick(row, ["service", "component"], "")
        && pick(row, ["title"], "")
        ? `<span class="badge">${esc(pick(row, ["service", "component"], ""))}</span>` : ""}
      ${riskBadge(row)}
      ${confirmed
        ? `<span class="badge badge-confirmed">Confirmed outcome recorded</span>`
        : `<span class="badge badge-suspicious">Predicted — not confirmed</span>`}
      ${acknowledged ? `<span class="badge">Acknowledged</span>` : ""}</p>
      ${pick(row, ["summary", "detail", "description"], "")
        ? `<p>${esc(pick(row, ["summary", "detail", "description"], ""))}</p>` : ""}
      ${score !== null ? `<p class="mut">Risk score as reported by the
        backend: ${esc(score)} (a score, not a probability).</p>` : ""}
      ${windowText ? `<p class="mut">Time window (only shown because the
        data supports one): ${esc(windowText)}</p>` : ""}
      ${confidence ? `<p class="mut">Confidence limits: ${esc(
        typeof confidence === "object"
          ? pick(confidence, ["note", "detail", "label"], "not reported")
          : confidence)}</p>` : ""}
      <div class="grid">
        <div>${labelledListHtml("Signals", pick(row, ["signals", "signal"],
          null), "No signals reported for this prediction.")}</div>
        <div>${labelledListHtml("Historical evidence", pick(row,
          ["historical_evidence", "evidence", "history", "past_incidents"],
          null), "No historical evidence reported — treat this as weaker.")}</div>
      </div>
      ${labelledListHtml("Preventive action", pick(row,
        ["preventive_action", "preventive_actions", "prevention",
         "recommended_action"], null),
        "No preventive action reported yet — a human decides the next step.")}
      ${labelledListHtml("Preparation checklist", pick(row,
        ["prep_checklist", "preparation_checklist", "checklist",
         "employee_prep"], null),
        "No preparation checklist reported yet.")}
      ${predId !== null ? `<p class="btn-row">
        <button class="btn btn-small" type="button"
          data-fg-ack="${esc(predId)}">Acknowledge prediction</button>
        <button class="btn btn-small" type="button"
          data-fg-outcome="confirmed" data-fg-id="${esc(predId)}">Record outcome: it happened (confirmed)</button>
        <button class="btn btn-small btn-ghost" type="button"
          data-fg-outcome="did_not_occur" data-fg-id="${esc(predId)}">Record outcome: it did not happen</button>
      </p>` : `<p class="mut">No prediction id was reported, so
        acknowledgement and outcome cannot be recorded for this row.</p>`}
    </article>`;
  }).join("")}`;
}
async function loadFutureGuardPanel(seq, suffix) {
  const area = $("#futureGuardArea-" + suffix);
  if (!area) return;
  area.innerHTML = loadingHtml("ATHRIX FUTUREGUARD");
  try {
    const payload = await PKApi.futureGuard();
    if (seq !== state.routeSeq) return;
    area.innerHTML = futureGuardHtml(payload);
    $$("[data-fg-ack]", area).forEach((btn) => btn.onclick = async () => {
      const predId = btn.dataset.fgAck;
      setBusy(btn, true, "Acknowledging…");
      try {
        await PKApi.futureGuardAck({ id: predId, prediction_id: predId,
          risk_id: predId, acknowledged: true, human_confirmed: true });
        if (seq !== state.routeSeq) return;
        toast("FUTUREGUARD prediction acknowledged.");
        await loadFutureGuardPanel(seq, suffix);
      } catch (err) { toast(errorMessage(err), "error"); setBusy(btn, false); }
    });
    $$("[data-fg-outcome]", area).forEach((btn) => btn.onclick = () =>
      armConfirm(btn, btn.dataset.fgOutcome === "confirmed"
        ? "Confirm: record that it happened?"
        : "Confirm: record that it did not happen?", async () => {
        const predId = btn.dataset.fgId;
        const outcome = btn.dataset.fgOutcome;
        setBusy(btn, true, "Recording outcome…");
        try {
          await PKApi.futureGuardOutcome({ id: predId,
            prediction_id: predId, risk_id: predId, outcome,
            confirmed: outcome === "confirmed", human_confirmed: true,
            engineer_confirmed: true });
          if (seq !== state.routeSeq) return;
          toast("FUTUREGUARD outcome recorded. Only verified outcomes "
            + "are retained as learning.");
          await loadFutureGuardPanel(seq, suffix);
        } catch (err) { toast(errorMessage(err), "error"); setBusy(btn, false); }
      }));
  } catch (err) {
    if (seq !== state.routeSeq) return;
    area.innerHTML = sectionErrorHtml(err, "Retry ATHRIX FUTUREGUARD");
    wireRetry(area, () => loadFutureGuardPanel(seq, suffix));
  }
}

/* ----- Dependency Risk Map (GET /api/dependencies/risk-map) ----- */
function dependencyRiskMapHtml(payload, fallbackSection) {
  const root = (payload && (payload.risk_map || payload.dependency_risk_map))
    || payload || {};
  const rows = asList(root, ["items", "services", "nodes", "results",
    "dependencies"]);
  const edges = dependencyEdges(root);
  if (!rows.length && !edges.length) {
    const fallback = blastRadiusHtml(fallbackSection);
    return `<p class="hint">The Dependency Risk Map endpoint reported no
      rows, so the Intelligence blast-radius data is shown instead,
      labelled as such.</p>${fallback}`;
  }
  const riskRows = rows.filter((row) => riskLevelOf(row)
    || pick(row, ["preventive_action", "historical_incidents",
      "incident_count"], null) !== null);
  return `${blastRadiusHtml(root)}
  ${riskRows.length ? `<h3>Risk by service</h3><div class="table-wrap"><table>
    <caption class="sr-only">Dependency Risk Map: risk level, historical
    incidents and preventive action by service</caption>
    <thead><tr><th scope="col">Service</th><th scope="col">Risk level</th>
    <th scope="col">Historical incidents</th>
    <th scope="col">Preventive action</th></tr></thead>
    <tbody>${riskRows.map((row) => `<tr>
      <td><b>${esc(pick(row, ["service", "component", "name"],
        "not reported"))}</b></td>
      <td>${riskBadge(row)}</td>
      <td>${esc(countOrText(pick(row, ["historical_incidents",
        "incident_count", "incidents"], null)))}</td>
      <td>${esc(itemList(pick(row, ["preventive_action",
        "preventive_actions"], null)).join("; ")
        || "not reported")}</td>
    </tr>`).join("")}</tbody></table></div>` : ""}
  <p class="hint">Downstream impact here is potential, not guaranteed:
  check these services first, then let the evidence decide.</p>`;
}
async function loadDependencyRiskMap(seq, fallbackSection) {
  const area = $("#riskMapArea");
  if (!area) return;
  area.innerHTML = loadingHtml("Dependency Risk Map");
  try {
    const payload = await PKApi.dependencyRiskMap();
    if (seq !== state.routeSeq) return;
    area.innerHTML = dependencyRiskMapHtml(payload, fallbackSection);
  } catch (err) {
    if (seq !== state.routeSeq) return;
    area.innerHTML = `${partialErrorHtml("Dependency Risk Map endpoint", err)}
      <p class="hint">Showing the Intelligence blast-radius data instead,
      labelled as such.</p>${blastRadiusHtml(fallbackSection)}
      <p class="btn-row"><button class="btn" type="button" data-retry>Retry Dependency Risk Map</button></p>`;
    wireRetry(area, () => loadDependencyRiskMap(seq, fallbackSection));
  }
}

/* ---------- Intelligence page ---------- */
function recurrenceHtml(section) {
  const rows = asList(section, ["items", "top_services", "services", "results"]);
  if (!rows.length) return emptyHtml("No recurrence-risk data reported yet. As incidents and confirmed outcomes accumulate, services that keep breaking will be ranked here.");
  return `<div class="table-wrap"><table>
    <caption class="sr-only">Recurrence risk by service</caption>
    <thead><tr><th scope="col">Service</th><th scope="col">Recurrence risk</th>
    <th scope="col">Incidents</th><th scope="col">Why</th></tr></thead>
    <tbody>${rows.map((entry) => {
      const level = pick(entry, ["risk_level", "level", "risk"], "");
      const score = numVal(pick(entry, ["score", "risk_score"], null));
      return `<tr><td><b>${esc(pick(entry, ["service", "component", "name"], "not reported"))}</b></td>
        <td>${level ? `<span class="badge badge-level-${esc(["high", "medium", "low"].includes(String(level).toLowerCase()) ? String(level).toLowerCase() : "other")}">${esc(titleCase(level))}</span>` : "not reported"}${score !== null ? ` · score ${esc(score)}` : ""}</td>
        <td>${esc(pick(entry, ["incident_count", "count", "open", "total"], "not reported"))}</td>
        <td>${esc(pick(entry, ["reason", "note", "detail"], "not reported"))}</td></tr>`;
    }).join("")}</tbody></table></div>`;
}
function dependencyEdges(section) {
  const edges = [];
  asList(section, ["items", "edges", "services", "results"]).forEach((entry) => {
    const from = pick(entry, ["service", "from", "source", "source_service"], "");
    const targets = [].concat(entry.dependents || entry.affected
      || entry.downstream || entry.depends_on || entry.to || []);
    targets.forEach((target) => {
      const name = typeof target === "string" ? target
        : pick(target, ["service", "name", "to"], "");
      if (from && name) edges.push({ from: String(from), to: String(name) });
    });
    const singleTo = pick(entry, ["depends_on_service", "target", "target_service"], "");
    if (from && singleTo && !targets.length)
      edges.push({ from: String(from), to: String(singleTo) });
  });
  if (section && Array.isArray(section.edges) && !edges.length)
    section.edges.forEach((edge) => {
      const from = pick(edge, ["from", "source", "service"], "");
      const to = pick(edge, ["to", "target", "depends_on"], "");
      if (from && to) edges.push({ from: String(from), to: String(to) });
    });
  return edges;
}
function blastRadiusHtml(section) {
  const rows = asList(section, ["items", "services", "results"]);
  const edges = dependencyEdges(section);
  if (!rows.length && !edges.length)
    return emptyHtml("No service dependency map reported yet. Add dependencies in Integrations so blast radius can be shown before a change.");
  const names = [...new Set(edges.flatMap((edge) => [edge.from, edge.to]))].slice(0, 9);
  let svg = "";
  if (names.length > 1) {
    const cx = 260, cy = 150, radius = 105;
    const pos = new Map(names.map((name, idx) => {
      const angle = (2 * Math.PI * idx) / names.length - Math.PI / 2;
      return [name, [Math.round(cx + radius * Math.cos(angle)),
        Math.round(cy + radius * Math.sin(angle))]];
    }));
    svg = `<div class="chart-scroll"><svg class="map-svg" viewBox="0 0 520 300" role="img"
      aria-label="Service dependency map with ${esc(names.length)} services; the table below lists every dependency in text">
      ${edges.filter((edge) => pos.has(edge.from) && pos.has(edge.to)).map((edge) => {
        const start = pos.get(edge.from), end = pos.get(edge.to);
        return `<line class="map-edge" x1="${esc(start[0])}" y1="${esc(start[1])}" x2="${esc(end[0])}" y2="${esc(end[1])}"/>`;
      }).join("")}
      ${names.map((name) => {
        const point = pos.get(name);
        return `<circle class="map-node" cx="${esc(point[0])}" cy="${esc(point[1])}" r="26"/>
          <text class="map-label" x="${esc(point[0])}" y="${esc(point[1] + 4)}" text-anchor="middle">${esc(String(name).slice(0, 14))}</text>`;
      }).join("")}
    </svg></div>`;
  }
  const tableRows = rows.length ? rows.map((entry) => {
    const affected = [].concat(entry.dependents || entry.affected
      || entry.downstream || []);
    return `<tr><td><b>${esc(pick(entry, ["service", "component", "name"], "not reported"))}</b></td>
      <td>${esc(pick(entry, ["blast_radius", "affected_count", "dependents_count"],
        affected.length || "not reported"))}</td>
      <td>${affected.length ? esc(affected.map((item) =>
        typeof item === "string" ? item : pick(item, ["service", "name"], "")).filter(Boolean).join(", "))
        : esc(pick(entry, ["note", "detail"], "not reported"))}</td></tr>`;
  }).join("") : edges.map((edge) =>
    `<tr><td><b>${esc(edge.from)}</b></td><td>1</td><td>${esc(edge.to)}</td></tr>`).join("");
  return `${svg}<div class="table-wrap"><table>
    <caption class="sr-only">Blast radius: services and what they affect</caption>
    <thead><tr><th scope="col">Service</th><th scope="col">Blast radius</th>
    <th scope="col">Affected / dependent services</th></tr></thead>
    <tbody>${tableRows}</tbody></table></div>
    <p class="hint">Read it as: if this service breaks or changes, these are the services to check first. A human still decides.</p>`;
}
function similarGraphHtml(section) {
  const pairs = asList(section, ["items", "edges", "links", "pairs", "results"]);
  const nodes = section && Array.isArray(section.nodes) ? section.nodes : [];
  if (!pairs.length && !nodes.length)
    return emptyHtml("No similar-incident graph reported yet. Past incidents remembered will link here when the backend finds genuinely similar incidents.");
  const labelOf = (value, fallback) => {
    if (value === null || value === undefined || value === "") return fallback;
    const node = nodes.find((entry) => sameId(pick(entry, ["id"], ""), value));
    return node ? pick(node, ["title", "label", "name"], "#" + value) : "#" + value;
  };
  const shown = pairs.slice(0, 12);
  const names = [...new Set(shown.flatMap((pair) => [
    String(labelOf(pick(pair, ["incident_id", "from", "source", "a"], ""), "incident")),
    String(labelOf(pick(pair, ["similar_incident_id", "to", "target", "b", "similar_id"], ""), "similar")),
  ]))].slice(0, 10);
  let svg = "";
  if (names.length > 1) {
    const cx = 260, cy = 150, radius = 105;
    const pos = new Map(names.map((name, idx) => {
      const angle = (2 * Math.PI * idx) / names.length - Math.PI / 2;
      return [name, [Math.round(cx + radius * Math.cos(angle)),
        Math.round(cy + radius * Math.sin(angle))]];
    }));
    svg = `<div class="chart-scroll"><svg class="map-svg" viewBox="0 0 520 300" role="img"
      aria-label="Similar incident graph; the list below gives every link in text">
      ${shown.map((pair) => {
        const start = pos.get(String(labelOf(pick(pair, ["incident_id", "from", "source", "a"], ""), "incident")));
        const end = pos.get(String(labelOf(pick(pair, ["similar_incident_id", "to", "target", "b", "similar_id"], ""), "similar")));
        return start && end
          ? `<line class="map-edge" x1="${esc(start[0])}" y1="${esc(start[1])}" x2="${esc(end[0])}" y2="${esc(end[1])}"/>` : "";
      }).join("")}
      ${names.map((name) => {
        const point = pos.get(name);
        return `<circle class="map-node" cx="${esc(point[0])}" cy="${esc(point[1])}" r="24"/>
          <text class="map-label" x="${esc(point[0])}" y="${esc(point[1] + 4)}" text-anchor="middle">${esc(String(name).slice(0, 12))}</text>`;
      }).join("")}
    </svg></div>`;
  }
  const list = shown.length ? `<ul class="mini-list">${shown.map((pair) => {
    const fromId = pick(pair, ["incident_id", "from", "source", "a"], null);
    const toId = pick(pair, ["similar_incident_id", "to", "target", "b", "similar_id"], null);
    const score = numVal(pick(pair, ["score", "similarity"], null));
    const link = (value, text) => value !== null && !isNaN(Number(value))
      ? `<a href="#/incident/${encodeURIComponent(value)}">${esc(text)}</a>` : esc(text);
    return `<li>${link(fromId, labelOf(fromId, "Incident"))} ↔ ${link(toId, labelOf(toId, "Similar incident"))}
      ${score !== null ? `<span class="mut">similarity ${esc(score <= 1 ? Math.round(score * 100) + "%" : score)}</span>` : ""}
      ${pair.reason ? `<span class="mut">${esc(pair.reason)}</span>` : ""}</li>`;
  }).join("")}</ul>` : `<p class="mut">${esc(nodes.length)} incident node(s) reported, with no similarity links yet.</p>`;
  return svg + list
    + `<p class="hint">A similar incident is a possible lead, not proof of the same root cause — check the current evidence.</p>`;
}
function whatChangedHtml(section) {
  const rows = asList(section, ["items", "correlations", "changes", "results"]);
  if (!rows.length) return emptyHtml("No what-changed correlation reported yet. Recent changes recorded on incidents will be correlated here.");
  return `<div class="table-wrap"><table>
    <caption class="sr-only">What changed before incidents, with correlation notes</caption>
    <thead><tr><th scope="col">Service</th><th scope="col">What changed</th>
    <th scope="col">When</th><th scope="col">Correlation</th><th scope="col">Incident</th></tr></thead>
    <tbody>${rows.slice(0, 15).map((entry) => {
      const incidentId = pick(entry, ["incident_id"], null);
      return `<tr><td>${esc(pick(entry, ["service", "component"], "not reported"))}</td>
        <td>${esc(pick(entry, ["change", "title", "description", "recent_change"], "not reported"))}</td>
        <td>${esc(pick(entry, ["changed_at", "at", "created_at"], "")
          ? fmtTime(pick(entry, ["changed_at", "at", "created_at"], "")) : "not reported")}</td>
        <td>${esc(pick(entry, ["correlation", "note", "detail"], "not reported"))}</td>
        <td>${incidentId !== null ? `<a href="#/incident/${encodeURIComponent(incidentId)}">#${esc(incidentId)}</a>` : "—"}</td></tr>`;
    }).join("")}</tbody></table></div>
    <p class="hint">Correlation is a lead for investigation, not proof the change caused the incident.</p>`;
}
function runbookRecsHtml(section) {
  const rows = asList(section, ["items", "recommendations", "results"]);
  if (!rows.length) return emptyHtml("No runbook recommendations yet. Record runbook outcomes and postmortem learning so ATHRIX can recommend what actually worked.");
  return `<div class="table-wrap"><table>
    <caption class="sr-only">Recommended runbooks with effectiveness</caption>
    <thead><tr><th scope="col">Runbook</th><th scope="col">Service</th>
    <th scope="col">Why</th><th scope="col">Success rate</th>
    <th scope="col">Est. time</th><th scope="col">Verdict</th></tr></thead>
    <tbody>${rows.map((entry) => `<tr>
      <td><b>${esc(pick(entry, ["title", "name"], "Runbook " + pick(entry, ["runbook_id", "id"], "")))}</b></td>
      <td>${esc(entry.service || "not reported")}</td>
      <td>${esc(pick(entry, ["reason", "note", "why"], "not reported"))}</td>
      <td>${esc(pctText(entry.success_rate))}</td>
      <td>${esc(minutesText(pick(entry, ["avg_minutes", "est_minutes", "estimated_minutes"], null)))}</td>
      <td>${entry.verdict ? verdictBadge(entry.verdict) : "not reported"}</td></tr>`).join("")}
    </tbody></table></div>
    <p class="hint">Faster fix for similar issue (with est. time): estimates come from recorded verified runs, never invented.</p>`;
}
function intelligencePage() {
  const seq = state.routeSeq;
  shell("intelligence", "Intelligence", `
    ${pageHead("Intelligence", "Past incidents remembered, recurrence risk, blast radius, similar incidents and what changed — evidence for a human decision, never an auto-fix. Root cause and Resolution steps stay engineer-confirmed.")}
    <div id="intelArea" aria-live="polite">${loadingHtml("intelligence")}</div>
    ${futureGuardPanelHtml("intelligence")}`);
  const area = $("#intelArea");
  const load = async () => {
    area.innerHTML = loadingHtml("intelligence");
    try {
      const overview = await PKApi.intelligenceOverview();
      if (seq !== state.routeSeq) return;
      let effectiveness = null;
      try { effectiveness = await PKApi.runbookEffectiveness(); }
      catch (err) { effectiveness = null; }
      if (seq !== state.routeSeq) return;
      const sla = overview && overview.sla;
      const outbox = overview && overview.outbox;
      area.innerHTML = `
        ${sla || outbox ? `<div class="metrics" aria-label="Production-down speed and SLA summary">
          <div class="metric ${numVal(sla && sla.breached) ? "metric-danger" : ""}">
            <div class="metric-label">Production-down speed/SLA — breached</div>
            <div class="metric-value">${esc(pick(sla, ["breached", "breached_count"], "not reported"))}</div>
            <div class="metric-note">Open incidents past SLA due time.</div></div>
          <div class="metric ${numVal(sla && sla.at_risk) ? "metric-warning" : ""}">
            <div class="metric-label">SLA at risk</div>
            <div class="metric-value">${esc(pick(sla, ["at_risk", "at_risk_count"], "not reported"))}</div>
            <div class="metric-note">Inside the last SLA hour.</div></div>
          <div class="metric"><div class="metric-label">Outbox pending</div>
            <div class="metric-value">${esc(pick(outbox, ["pending", "pending_count", "queued"], "not reported"))}</div>
            <div class="metric-note">Queued notifications / retains. Retry in Settings.</div></div>
        </div>` : ""}
        ${pdfComplianceHtml(effectiveness)}
        <section class="card"><h2>Recurrence risk</h2>
          <p class="hint">Services most likely to break again, from remembered incidents — warn early, fix the cause, not just the symptom.</p>
          ${recurrenceHtml(overview && overview.recurrence_risk)}</section>
        <section class="card"><h2>Dependency Risk Map — blast radius</h2>
          <p class="hint">Services, databases, APIs, queues and providers, what depends on what,
          and what could cascade if one breaks. Potential impact is labelled as potential,
          never as a guaranteed failure.</p>
          <div id="riskMapArea" aria-live="polite">${loadingHtml("Dependency Risk Map")}</div></section>
        <div class="grid">
          <section class="card"><h2>Similar-incident graph</h2>
            <p class="hint">Past incidents remembered and how they link to current work.</p>
            ${similarGraphHtml(overview && overview.similar_graph)}</section>
          <section class="card"><h2>Runbook recommendations</h2>
            ${runbookRecsHtml(overview && overview.runbook_recommendations)}</section>
        </div>
        <section class="card"><h2>What changed — correlation</h2>
          ${whatChangedHtml(overview && overview.what_changed)}</section>`;
      await loadDependencyRiskMap(seq, overview && overview.blast_radius);
    } catch (err) {
      if (seq !== state.routeSeq) return;
      area.innerHTML = pdfComplianceHtml(null) + sectionErrorHtml(err, "Retry intelligence");
      wireRetry(area, load);
    }
    await loadFutureGuardPanel(seq, "intelligence");
  };
  load();
}

/* ---------- Runbooks page ---------- */
function linesOf(value) {
  if (Array.isArray(value)) return value.map((item) =>
    typeof item === "string" ? item : pick(item, ["text", "step", "title"], String(item))).filter(Boolean);
  if (typeof value === "string") return value.split("\n").map((line) => line.trim()).filter(Boolean);
  return [];
}
function runbooksPage() {
  const seq = state.routeSeq;
  shell("runbooks", "Runbooks", `
    ${pageHead("Runbooks — learns from post-mortems, runbook effectiveness",
      "Runbooks that worked/failed/were temporary, ranked by real engineer-confirmed runs. "
      + "Learns from post-mortems: every saved postmortem and recorded run outcome updates "
      + "which runbook ATHRIX recommends next time, for a faster fix for similar issue (with est. time). "
      + "A human still chooses, applies and verifies every step.")}
    <section class="card"><h2>Runbook effectiveness leaderboard — which runbooks worked</h2>
      <p class="hint">Proven means verified runs back it; mixed means it sometimes works;
      risky means failures dominate; untested means nobody has confirmed a run yet.
      Temporary relief counts as failed, never as success.</p>
      <div id="effectivenessArea" aria-live="polite">${loadingHtml("runbook effectiveness")}</div>
    </section>
    <section class="card"><h2>Runbooks</h2>
      <div id="runbooksArea" aria-live="polite">${loadingHtml("runbooks")}</div>
    </section>
    <div class="grid">
      <section class="card"><h2>Create a runbook</h2>
        <form id="runbookCreateForm" class="form" novalidate>
          ${field("rb-title", "Title" + req, `<input id="rb-title" name="title" required maxlength="200" placeholder="e.g. Restart stuck payment workers safely">`, "", true)}
          ${field("rb-service", "Service" + req, `<input id="rb-service" name="service" required maxlength="160" placeholder="e.g. payments-api">`)}
          ${field("rb-desc", "Description", `<textarea id="rb-desc" name="description" rows="2" maxlength="2000"></textarea>`, "", true)}
          ${field("rb-steps", "Resolution steps (one per line)" + req,
            `<textarea id="rb-steps" name="steps" required rows="5" maxlength="8000" placeholder="Check queue depth&#10;Drain one worker&#10;Verify error rate drops"></textarea>`, "", true)}
          ${field("rb-guardrails", "Guardrails (one per line)",
            `<textarea id="rb-guardrails" name="guardrails" rows="3" maxlength="4000" placeholder="Never restart all workers at once&#10;Stop if error rate rises"></textarea>`,
            "Guardrails are the do-not-do lines an engineer must see before acting.", true)}
          <div class="wide"><button class="btn btn-primary" type="submit">Create runbook</button></div>
        </form><div id="runbookCreateOut" aria-live="polite"></div>
      </section>
      <section class="card"><h2>Record a runbook outcome</h2>
        <p class="hint">This is how runbook effectiveness learns. Only engineer-confirmed
        outcomes count; failed and temporary results are recorded honestly.</p>
        <form id="runbookOutcomeForm" class="form" novalidate>
          ${field("ro-runbook", "Runbook" + req,
            `<select id="ro-runbook" name="runbook_id" required><option value="">Loading runbooks…</option></select>`, "", true)}
          ${field("ro-incident", "Incident ID",
            `<input id="ro-incident" name="incident_id" inputmode="numeric" maxlength="40" placeholder="Optional">`)}
          ${field("ro-outcome", "Outcome" + req,
            `<select id="ro-outcome" name="outcome_state" required>
               <option value="">Choose…</option>
               <option value="verified_successful">Verified successful</option>
               <option value="failed">Failed (including temporary relief)</option>
               <option value="inconclusive">Inconclusive</option>
             </select>`)}
          ${field("ro-minutes", "Minutes taken",
            `<input id="ro-minutes" name="minutes" type="number" min="0" max="100000" step="1" inputmode="numeric">`,
            "Feeds the est. time for a faster fix next time.")}
          ${field("ro-notes", "Notes", `<textarea id="ro-notes" name="notes" rows="2" maxlength="5000"></textarea>`, "", true)}
          <div class="field wide"><label class="check"><input type="checkbox" name="engineer_confirmed">
            <span><b>I am the engineer confirming this outcome.</b></span></label></div>
          <div class="wide"><button class="btn btn-primary" type="submit">Record outcome</button></div>
        </form><div id="runbookOutcomeOut" aria-live="polite"></div>
      </section>
    </div>`);

  const effArea = $("#effectivenessArea"), booksArea = $("#runbooksArea");
  const loadEffectiveness = async () => {
    effArea.innerHTML = loadingHtml("runbook effectiveness");
    try {
      const payload = await PKApi.runbookEffectiveness();
      if (seq !== state.routeSeq) return;
      const rows = asList(payload, ["items", "runbooks", "results"])
        .slice().sort((one, two) =>
          (numVal(two.success_rate) ?? -1) - (numVal(one.success_rate) ?? -1)
          || (numVal(two.runs) || 0) - (numVal(one.runs) || 0));
      effArea.innerHTML = rows.length ? `<div class="table-wrap"><table>
        <caption class="sr-only">Runbooks ranked by verified success rate</caption>
        <thead><tr><th scope="col">Runbook</th><th scope="col">Service</th>
        <th scope="col">Success rate</th><th scope="col">Runs</th>
        <th scope="col">Verified</th><th scope="col">Failed</th>
        <th scope="col">Avg minutes (est. time)</th><th scope="col">Verdict</th></tr></thead>
        <tbody>${rows.map((entry) => `<tr>
          <td><b>${esc(entry.title || "Runbook " + pick(entry, ["id", "runbook_id"], ""))}</b></td>
          <td>${esc(entry.service || "not reported")}</td>
          <td><b>${esc(pctText(entry.success_rate))}</b></td>
          <td>${esc(entry.runs ?? "not reported")}</td>
          <td>${esc(entry.verified ?? "not reported")}</td>
          <td>${esc(entry.failed ?? "not reported")}</td>
          <td>${esc(minutesText(entry.avg_minutes))}</td>
          <td>${verdictBadge(entry.verdict)}</td></tr>`).join("")}
        </tbody></table></div>`
        : emptyHtml("No runbook effectiveness data yet. Create a runbook, use it on a real incident, and record the confirmed outcome — proven, mixed, risky or untested will be earned from runs, not asserted.");
    } catch (err) {
      if (seq !== state.routeSeq) return;
      effArea.innerHTML = sectionErrorHtml(err, "Retry effectiveness");
      wireRetry(effArea, loadEffectiveness);
    }
  };
  const loadRunbooks = async () => {
    booksArea.innerHTML = loadingHtml("runbooks");
    try {
      const payload = await PKApi.listRunbooks();
      if (seq !== state.routeSeq) return;
      const books = asList(payload, ["items", "runbooks", "results"]);
      booksArea.innerHTML = books.length ? books.map((book) => {
        const steps = linesOf(book.steps), guardrails = linesOf(book.guardrails);
        return `<article class="memory-card">
          <h3>${esc(book.title || "Untitled runbook")}</h3>
          <p class="btn-row"><span class="badge">${esc(book.service || "service not reported")}</span>
            ${book.verdict ? verdictBadge(book.verdict) : ""}</p>
          ${book.description ? `<p>${esc(book.description)}</p>` : ""}
          <h4>Resolution steps</h4>
          ${steps.length ? `<ol>${steps.map((step) => `<li>${esc(step)}</li>`).join("")}</ol>`
            : `<p class="mut">No steps recorded.</p>`}
          <h4>Guardrails — do not skip</h4>
          ${guardrails.length ? `<ul>${guardrails.map((rule) => `<li>${esc(rule)}</li>`).join("")}</ul>`
            : `<p class="mut">No guardrails recorded. Add the do-not-do lines before relying on this runbook.</p>`}
          <p class="btn-row"><button class="btn btn-small" type="button"
            data-record-runbook="${esc(book.id)}">Record outcome for this runbook</button></p>
        </article>`;
      }).join("") : emptyHtml("No runbooks yet. Create the first one from a fix that genuinely worked — with its guardrails.");
      const select = $("#ro-runbook");
      if (select) select.innerHTML = `<option value="">Choose a runbook…</option>`
        + books.map((book) => `<option value="${esc(book.id)}">${esc(book.title || "Runbook " + book.id)}${book.service ? " — " + esc(book.service) : ""}</option>`).join("");
      $$("[data-record-runbook]", booksArea).forEach((btn) => btn.onclick = () => {
        const target = $("#ro-runbook");
        if (target) { target.value = btn.dataset.recordRunbook; target.focus(); }
        const form = $("#runbookOutcomeForm");
        if (form) form.scrollIntoView();
      });
    } catch (err) {
      if (seq !== state.routeSeq) return;
      booksArea.innerHTML = sectionErrorHtml(err, "Retry runbooks");
      wireRetry(booksArea, loadRunbooks);
    }
  };
  const loadAll = async () => { await loadEffectiveness(); await loadRunbooks(); };
  loadAll();

  $("#runbookCreateForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const formData = new FormData(ev.target);
    const value = (key) => String(formData.get(key) || "").trim();
    const btn = $("button[type=submit]", ev.target), out = $("#runbookCreateOut");
    if (!value("title") || !value("service") || !value("steps")) {
      showError(out, new Error("Title, service and at least one resolution step are required."));
      return;
    }
    setBusy(btn, true, "Creating…");
    try {
      await PKApi.createRunbook({
        title: value("title"), service: value("service"),
        description: value("description"),
        steps: linesOf(value("steps")), guardrails: linesOf(value("guardrails")),
      });
      if (seq !== state.routeSeq) return;
      ev.target.reset();
      out.innerHTML = `<div class="alert alert-success" role="status"><b>Runbook created.</b> It starts untested — record real run outcomes to earn a verdict.</div>`;
      toast("Runbook created.");
      loadAll();
    } catch (err) {
      markFieldErrors(ev.target, err.fieldErrors);
      showError(out, err);
    } finally { setBusy(btn, false); }
  };
  $("#runbookOutcomeForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const formData = new FormData(ev.target);
    const btn = $("button[type=submit]", ev.target), out = $("#runbookOutcomeOut");
    const runbookId = String(formData.get("runbook_id") || "");
    const outcome = String(formData.get("outcome_state") || "");
    const incidentRaw = String(formData.get("incident_id") || "").trim();
    if (!runbookId || !outcome) {
      showError(out, new Error("Choose a runbook and the confirmed outcome.")); return;
    }
    if (!formData.has("engineer_confirmed")) {
      showError(out, new Error("Only an engineer can confirm a runbook outcome — tick the confirmation."));
      return;
    }
    const minutes = numVal(formData.get("minutes"));
    setBusy(btn, true, "Recording…");
    try {
      await PKApi.recordRunbookRun(runbookId, {
        incident_id: incidentRaw
          ? (isNaN(Number(incidentRaw)) ? incidentRaw : Number(incidentRaw)) : null,
        outcome_state: outcome, minutes: minutes === null ? null : Math.round(minutes),
        notes: String(formData.get("notes") || "").trim(),
        engineer_confirmed: true,
      });
      if (seq !== state.routeSeq) return;
      out.innerHTML = `<div class="alert alert-success" role="status"><b>Outcome recorded:</b>
        ${esc(outcomeLabel(outcome))}. The leaderboard now includes this run.</div>`;
      toast("Runbook outcome recorded.");
      loadEffectiveness();
    } catch (err) {
      markFieldErrors(ev.target, err.fieldErrors);
      showError(out, err);
    } finally { setBusy(btn, false); }
  };
}

/* ---------- Integrations page ---------- */
function secretOnceHtml(secret) {
  return `<div class="alert alert-warning" role="alert">
    <b>Copy this API key now — it is shown once and cannot be shown again.</b>
    Store it in your secret manager, never in code, chat or a ticket.
    Anyone with this key can submit incidents as your organisation.</div>
    <div class="field wide"><label for="secretOnce">New API key (shown once)</label>
      <input id="secretOnce" readonly value="${esc(secret)}" autocomplete="off" spellcheck="false"></div>
    <p class="btn-row"><button class="btn btn-primary" type="button" id="copySecretBtn">Copy API key</button>
      <button class="btn btn-ghost" type="button" id="dismissSecretBtn">I have stored it — hide it</button></p>`;
}
function wireSecretOnce(area) {
  const copyBtn = $("#copySecretBtn", area), dismissBtn = $("#dismissSecretBtn", area);
  const input = $("#secretOnce", area);
  if (input) { input.focus(); input.select(); }
  if (copyBtn) copyBtn.onclick = () => copyText(input ? input.value : "", "API key");
  if (dismissBtn) dismissBtn.onclick = () => {
    area.innerHTML = `<div class="alert alert-success" role="status">Key hidden. If you lost it, rotate the key to get a new one — the old one stops working.</div>`;
  };
}
function integrationsPage() {
  const seq = state.routeSeq;
  shell("integrations", "Integrations", `
    ${pageHead("Integrations", "API keys for webhook incident ingest, a log preview tool that redacts secrets before anything is stored, and the service dependencies behind blast radius. Keys are shown once; a human creates, rotates and revokes them.")}
    <section class="card"><h2>API keys</h2>
      <p class="hint">Create a key per sender (monitoring tool, CI, on-call bot) so you can
      revoke one without breaking the others. The full key is shown once at creation or
      rotation — after that only its prefix is listed.</p>
      <form id="apiKeyCreateForm" class="form" novalidate>
        ${field("ak-name", "Key name" + req, `<input id="ak-name" name="name" required maxlength="120" placeholder="e.g. uptime-monitor webhook">`)}
        <div class="field"><span class="field-spacer" aria-hidden="true"></span>
          <button class="btn btn-primary" type="submit">Create API key</button></div>
      </form>
      <div id="apiKeySecretArea" aria-live="polite"></div>
      <div id="apiKeysArea" aria-live="polite">${loadingHtml("API keys")}</div>
    </section>

    <section class="card"><h2>Webhook ingest example</h2>
      <p class="hint">Send incidents from your monitoring tool. Replace the placeholders with
      your ATHRIX address and a key you created above — the example never contains a real key.</p>
      <pre class="logs code-block" tabindex="0" aria-label="Webhook ingest curl example">curl -X POST "$ATHRIX_URL/api/incidents/inject" \\
  -H "Authorization: Bearer YOUR_API_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{
    "title": "Payments API returning 502s",
    "service": "payments-api",
    "severity": "critical",
    "environment": "production",
    "description": "Error rate above 20% for 5 minutes",
    "recent_change": "Deploy 1.42.0 at 09:15"
  }'</pre>
      <p class="hint">Production-down speed/SLA: a critical webhook incident starts its SLA clock
      immediately and appears on Command, breached or at risk, until a human mitigates it.</p>
    </section>

    <section class="card"><h2>Log paste preview — redaction check</h2>
      <p class="hint">Paste logs here to preview exactly how ATHRIX classifies levels and
      redacts secrets <b>before</b> anything is stored. Nothing is saved by this tool.</p>
      <form id="logPreviewForm" class="form" novalidate>
        ${field("lp-text", "Log text" + req,
          `<textarea id="lp-text" name="text" required rows="7" maxlength="50000"
             placeholder="Paste log lines here — secrets are redacted in the preview"></textarea>`, "", true)}
        <div class="wide"><button class="btn btn-primary" type="submit">Preview redaction</button></div>
      </form>
      <div id="logPreviewArea" aria-live="polite"></div>
    </section>

    <section class="card"><h2>Service dependencies</h2>
      <p class="hint">Record what depends on what, so Intelligence can show blast radius
      before a change or during an outage.</p>
      <form id="dependencyForm" class="form" novalidate>
        ${field("dep-service", "Service" + req, `<input id="dep-service" name="service" required maxlength="160" placeholder="e.g. checkout">`)}
        ${field("dep-depends", "Depends on" + req, `<input id="dep-depends" name="depends_on" required maxlength="160" placeholder="e.g. payments-api">`)}
        ${field("dep-notes", "Notes", `<input id="dep-notes" name="notes" maxlength="500" placeholder="e.g. hard dependency, no fallback">`, "", true)}
        <div class="wide"><button class="btn btn-primary" type="submit">Add dependency</button></div>
      </form>
      <div id="dependenciesArea" aria-live="polite">${loadingHtml("dependencies")}</div>
    </section>`);

  const keysArea = $("#apiKeysArea"), secretArea = $("#apiKeySecretArea");
  const loadKeys = async () => {
    keysArea.innerHTML = loadingHtml("API keys");
    try {
      const payload = await PKApi.listApiKeys();
      if (seq !== state.routeSeq) return;
      const keys = asList(payload, ["items", "api_keys", "keys", "results"]);
      keysArea.innerHTML = keys.length ? `<div class="table-wrap"><table>
        <caption class="sr-only">API keys, prefixes only — full keys are shown once</caption>
        <thead><tr><th scope="col">Name</th><th scope="col">Prefix</th>
        <th scope="col">Created</th><th scope="col">Last used</th>
        <th scope="col">Status</th><th scope="col">Actions</th></tr></thead>
        <tbody>${keys.map((key) => `<tr>
          <td><b>${esc(key.name || "Unnamed key")}</b></td>
          <td><code class="copyable">${esc(pick(key, ["prefix", "key_prefix"], "not reported"))}</code></td>
          <td>${esc(pick(key, ["created_at", "created_at_text"], "")
            ? fmtTime(pick(key, ["created_at", "created_at_text"], "")) : "not reported")}</td>
          <td>${esc(pick(key, ["last_used_at", "last_used"], "")
            ? fmtTime(pick(key, ["last_used_at", "last_used"], "")) : "never reported")}</td>
          <td>${esc(key.revoked_at || key.status === "revoked" ? "Revoked" : titleCase(key.status || "active"))}</td>
          <td><span class="btn-row no-margin">
            <button class="btn btn-small" type="button" data-rotate-key="${esc(key.id)}">Rotate</button>
            <button class="btn btn-small btn-ghost" type="button" data-revoke-key="${esc(key.id)}">Revoke</button>
          </span></td></tr>`).join("")}
        </tbody></table></div>`
        : emptyHtml("No API keys yet. Create one for your first webhook sender.");
      $$("[data-rotate-key]", keysArea).forEach((btn) => btn.onclick = () =>
        armConfirm(btn, "Confirm rotate? Old key stops working", async () => {
          setBusy(btn, true, "Rotating…");
          try {
            const payload = await PKApi.rotateApiKey(btn.dataset.rotateKey);
            if (seq !== state.routeSeq) return;
            const secret = pick(payload, ["api_key", "key", "plaintext", "secret", "token"], "");
            secretArea.innerHTML = secret ? secretOnceHtml(secret)
              : `<div class="alert alert-warning" role="alert">Key rotated, but the backend did not return the new key. Rotate again to receive one.</div>`;
            wireSecretOnce(secretArea);
            toast("API key rotated. The old key no longer works.");
            loadKeys();
          } catch (err) { toast(errorMessage(err), "error"); setBusy(btn, false); }
        }));
      $$("[data-revoke-key]", keysArea).forEach((btn) => btn.onclick = () =>
        armConfirm(btn, "Confirm revoke? Senders using it will fail", async () => {
          setBusy(btn, true, "Revoking…");
          try {
            await PKApi.deleteApiKey(btn.dataset.revokeKey);
            if (seq !== state.routeSeq) return;
            toast("API key revoked.");
            loadKeys();
          } catch (err) { toast(errorMessage(err), "error"); setBusy(btn, false); }
        }));
    } catch (err) {
      if (seq !== state.routeSeq) return;
      keysArea.innerHTML = sectionErrorHtml(err, "Retry API keys");
      wireRetry(keysArea, loadKeys);
    }
  };
  $("#apiKeyCreateForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const name = String(new FormData(ev.target).get("name") || "").trim();
    const btn = $("button[type=submit]", ev.target);
    if (!name) { showError(secretArea, new Error("Give the key a name so you know what to revoke later.")); return; }
    setBusy(btn, true, "Creating…");
    try {
      const payload = await PKApi.createApiKey({ name });
      if (seq !== state.routeSeq) return;
      const secret = pick(payload, ["api_key", "key", "plaintext", "secret", "token"], "");
      secretArea.innerHTML = secret ? secretOnceHtml(secret)
        : `<div class="alert alert-warning" role="alert">Key created, but the backend did not return it. Rotate it to receive a key you can copy.</div>`;
      wireSecretOnce(secretArea);
      ev.target.reset();
      loadKeys();
    } catch (err) {
      markFieldErrors(ev.target, err.fieldErrors);
      showError(secretArea, err);
    } finally { setBusy(btn, false); }
  };

  $("#logPreviewForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const text = String(new FormData(ev.target).get("text") || "");
    const btn = $("button[type=submit]", ev.target), area = $("#logPreviewArea");
    if (!text.trim()) { showError(area, new Error("Paste some log text first.")); return; }
    setBusy(btn, true, "Previewing…");
    area.innerHTML = loadingHtml("log preview");
    try {
      const payload = await PKApi.logPreview({ text });
      if (seq !== state.routeSeq) return;
      const levels = payload && payload.levels && typeof payload.levels === "object"
        ? Object.entries(payload.levels) : [];
      const lines = asList(payload && payload.lines, ["items"]);
      area.innerHTML = `
        <p class="btn-row" role="status">
          <span class="badge ${numVal(payload.secrets_found) ? "badge-sla-breached" : "badge-sla-ok"}">
            Secrets found &amp; redacted: ${esc(payload.secrets_found ?? "not reported")}</span>
          ${levels.map(([level, count]) =>
            `<span class="badge">${esc(titleCase(level))}: ${esc(count)}</span>`).join("")}
        </p>
        <h3>Redacted text — this is what would be stored</h3>
        <pre class="logs code-block" tabindex="0" aria-label="Redacted log text">${esc(payload.redacted_text || "")}</pre>
        ${lines.length ? `<h3>Classified lines</h3><ul class="mini-list">${lines.slice(0, 30).map((line) => {
          const textValue = typeof line === "string" ? line
            : pick(line, ["text", "line", "redacted"], "");
          const level = typeof line === "string" ? "" : pick(line, ["level"], "");
          return `<li>${level ? `<span class="badge">${esc(titleCase(level))}</span> ` : ""}<code>${esc(textValue)}</code></li>`;
        }).join("")}</ul>` : ""}`;
    } catch (err) {
      if (seq !== state.routeSeq) return;
      area.innerHTML = sectionErrorHtml(err, "Retry log preview");
      wireRetry(area, () => $("#logPreviewForm").requestSubmit
        ? $("#logPreviewForm").requestSubmit()
        : $("#logPreviewForm").onsubmit({ preventDefault() {}, target: $("#logPreviewForm") }));
    } finally { setBusy(btn, false); }
  };

  const depsArea = $("#dependenciesArea");
  const loadDeps = async () => {
    depsArea.innerHTML = loadingHtml("dependencies");
    try {
      const payload = await PKApi.listDependencies();
      if (seq !== state.routeSeq) return;
      const deps = asList(payload, ["items", "dependencies", "results"]);
      depsArea.innerHTML = deps.length ? `<div class="table-wrap"><table>
        <caption class="sr-only">Service dependencies</caption>
        <thead><tr><th scope="col">Service</th><th scope="col">Depends on</th>
        <th scope="col">Notes</th><th scope="col">Actions</th></tr></thead>
        <tbody>${deps.map((dep) => `<tr>
          <td><b>${esc(pick(dep, ["service", "from", "source_service"], "not reported"))}</b></td>
          <td>${esc(pick(dep, ["depends_on", "to", "target_service"], "not reported"))}</td>
          <td>${esc(pick(dep, ["notes", "note", "relationship"], ""))}</td>
          <td><button class="btn btn-small btn-ghost" type="button"
            data-delete-dep="${esc(dep.id)}">Delete</button></td></tr>`).join("")}
        </tbody></table></div>`
        : emptyHtml("No dependencies recorded yet. Add checkout → payments-api style links so blast radius is real.");
      $$("[data-delete-dep]", depsArea).forEach((btn) => btn.onclick = () =>
        armConfirm(btn, "Confirm delete dependency?", async () => {
          setBusy(btn, true, "Deleting…");
          try {
            await PKApi.deleteDependency(btn.dataset.deleteDep);
            if (seq !== state.routeSeq) return;
            toast("Dependency deleted.");
            loadDeps();
          } catch (err) { toast(errorMessage(err), "error"); setBusy(btn, false); }
        }));
    } catch (err) {
      if (seq !== state.routeSeq) return;
      depsArea.innerHTML = sectionErrorHtml(err, "Retry dependencies");
      wireRetry(depsArea, loadDeps);
    }
  };
  $("#dependencyForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const formData = new FormData(ev.target);
    const value = (key) => String(formData.get(key) || "").trim();
    const btn = $("button[type=submit]", ev.target);
    if (!value("service") || !value("depends_on")) {
      showError(depsArea, new Error("Both service and depends-on are required.")); return;
    }
    setBusy(btn, true, "Adding…");
    try {
      await PKApi.createDependency({
        service: value("service"), depends_on: value("depends_on"),
        notes: value("notes"),
      });
      if (seq !== state.routeSeq) return;
      ev.target.reset();
      toast("Dependency added.");
      loadDeps();
    } catch (err) {
      markFieldErrors(ev.target, err.fieldErrors);
      showError(depsArea, err);
    } finally { setBusy(btn, false); }
  };
  const loadAll = async () => { await loadKeys(); await loadDeps(); };
  loadAll();
}

/* ---------- history extras: server search, saved views, export ---------- */
function wireHistoryExtras(seq) {
  const hist = state.history;
  const out = $("#historyActionOut");
  const searchBtn = $("#serverSearchBtn"), resultsArea = $("#serverResults");
  if (searchBtn) searchBtn.onclick = async () => {
    setBusy(searchBtn, true, "Searching server…");
    resultsArea.innerHTML = loadingHtml("server search results");
    try {
      const payload = await PKApi.listIncidents({
        q: hist.q, service: hist.service, severity: hist.severity,
        status: hist.status, workflow_stage: hist.workflow_stage,
        page: 1, page_size: 25,
      });
      if (seq !== state.routeSeq) return;
      const rows = asList(payload, ["items", "incidents", "results"]);
      const total = pick(payload, ["total", "count"], rows.length);
      resultsArea.innerHTML = `<h3>Server search results</h3>
        <p class="hint" role="status">${esc(total)} matching incident(s) on the server;
        showing ${esc(rows.length)} (page ${esc(pick(payload, ["page"], 1))}).</p>
        ${rows.length ? `<div class="table-wrap"><table>
          <caption class="sr-only">Server search results</caption>
          <thead><tr><th scope="col">Incident</th><th scope="col">Service</th>
          <th scope="col">Severity</th><th scope="col">Status</th>
          <th scope="col">Workflow</th><th scope="col">SLA</th><th scope="col">Assignee</th></tr></thead>
          <tbody>${rows.map((incident) => `<tr>
            <td><a href="${incidentLink(incident)}">#${esc(incident.id)} ${esc(incident.title)}</a></td>
            <td>${esc(incident.service || "not reported")}</td>
            <td>${sevBadge(incident.severity)}</td><td>${statusBadge(incident.status)}</td>
            <td>${workflowBadge(incident.workflow_stage)}</td><td>${slaBadge(incident)}</td>
            <td>${esc(incident.assignee_name || incident.assignee_email || "Unassigned")}</td></tr>`).join("")}
          </tbody></table></div>`
          : emptyHtml("The server found no incidents matching these filters.")}`;
    } catch (err) {
      if (seq !== state.routeSeq) return;
      resultsArea.innerHTML = sectionErrorHtml(err, "Retry server search");
      wireRetry(resultsArea, () => searchBtn.onclick());
    } finally { setBusy(searchBtn, false); }
  };
  const csvBtn = $("#exportIncidentsCsv"), jsonBtn = $("#exportIncidentsJson");
  if (csvBtn) csvBtn.onclick = () => runExport(csvBtn, out,
    () => PKApi.exportIncidents("csv"), "athrix-incidents.csv", "csv");
  if (jsonBtn) jsonBtn.onclick = () => runExport(jsonBtn, out,
    () => PKApi.exportIncidents("json"), "athrix-incidents.json", "json");

  const viewsArea = $("#savedViewsArea");
  const applyView = (view) => {
    const filters = (view && (view.filters || view.query || view.params)) || view || {};
    Object.assign(hist, {
      q: filters.q || "", service: filters.service || "",
      severity: filters.severity || "", status: filters.status || "",
      workflow_stage: filters.workflow_stage || "",
      environment: filters.environment || hist.environment || "",
      page: 1,
    });
    toast("Saved view applied: " + (view.name || "view"));
    render(true);
  };
  const loadViews = async () => {
    if (!viewsArea) return;
    viewsArea.innerHTML = loadingHtml("saved views");
    try {
      const payload = await PKApi.listSavedViews();
      if (seq !== state.routeSeq) return;
      const views = asList(payload, ["items", "saved_views", "views", "results"]);
      viewsArea.innerHTML = views.length ? `<ul class="mini-list">${views.map((view) => {
        const filters = view.filters || view.query || view.params || {};
        const summary = ["q", "service", "severity", "status", "workflow_stage"]
          .filter((key) => filters[key])
          .map((key) => key + ": " + filters[key]).join(" · ") || "all incidents";
        return `<li><b>${esc(view.name || "Unnamed view")}</b>
          <span class="mut">${esc(summary)}</span>
          <span class="btn-row no-margin">
            <button class="btn btn-small" type="button" data-apply-view="${esc(view.id)}">Apply</button>
            <button class="btn btn-small btn-ghost" type="button" data-delete-view="${esc(view.id)}">Delete</button>
          </span></li>`;
      }).join("")}</ul>`
        : emptyHtml("No saved views yet. Set filters above and save them as a view for the team.");
      $$("[data-apply-view]", viewsArea).forEach((btn) => btn.onclick = () => {
        const view = views.find((entry) => sameId(entry.id, btn.dataset.applyView));
        if (view) applyView(view);
      });
      $$("[data-delete-view]", viewsArea).forEach((btn) => btn.onclick = () =>
        armConfirm(btn, "Confirm delete view?", async () => {
          setBusy(btn, true, "Deleting…");
          try {
            await PKApi.deleteSavedView(btn.dataset.deleteView);
            if (seq !== state.routeSeq) return;
            toast("Saved view deleted.");
            loadViews();
          } catch (err) { toast(errorMessage(err), "error"); setBusy(btn, false); }
        }));
    } catch (err) {
      if (seq !== state.routeSeq) return;
      viewsArea.innerHTML = sectionErrorHtml(err, "Retry saved views");
      wireRetry(viewsArea, loadViews);
    }
  };
  const viewForm = $("#savedViewForm");
  if (viewForm) viewForm.onsubmit = async (ev) => {
    ev.preventDefault();
    const name = String(new FormData(ev.target).get("name") || "").trim();
    const btn = $("button[type=submit]", ev.target);
    if (!name) { showError(viewsArea, new Error("Give the view a name.")); return; }
    setBusy(btn, true, "Saving view…");
    try {
      await PKApi.createSavedView({
        name,
        filters: {
          q: hist.q, service: hist.service, severity: hist.severity,
          status: hist.status, workflow_stage: hist.workflow_stage,
        },
      });
      if (seq !== state.routeSeq) return;
      ev.target.reset();
      toast("Saved view created: " + name);
      loadViews();
    } catch (err) {
      markFieldErrors(ev.target, err.fieldErrors);
      showError(viewsArea, err);
    } finally { setBusy(btn, false); }
  };
  loadViews();
}

/* ---------- settings extras: org, sessions, audit, outbox ---------- */
function wireSettingsExtras(seq) {
  const orgArea = $("#orgSettingsArea"), sessionsArea = $("#sessionsArea");
  const auditArea = $("#auditArea"), outboxArea = $("#outboxArea");

  const loadOrg = async () => {
    if (!orgArea) return;
    orgArea.innerHTML = loadingHtml("organisation settings");
    try {
      const payload = await PKApi.getOrgSettings();
      if (seq !== state.routeSeq) return;
      const settings = (payload && payload.settings) || payload || {};
      const mfaRequired = settings.mfa_required === true
        || settings.require_mfa === true;
      const retention = pick(settings, ["retention_days", "data_retention_days"], "");
      orgArea.innerHTML = `<form id="orgSettingsForm" class="form" novalidate>
        <div class="field wide"><label class="check">
          <input type="checkbox" name="mfa_required" ${mfaRequired ? "checked" : ""}>
          <span><b>Require MFA for everyone in this organisation</b>
          (members without MFA will be asked to enrol)</span></label></div>
        ${field("org-retention", "Retention (days)",
          `<input id="org-retention" name="retention_days" type="number" min="1" max="36500" step="1"
            inputmode="numeric" value="${esc(retention)}">`,
          "How long incident and memory records are kept before retention cleanup.")}
        <div class="wide"><button class="btn btn-primary" type="submit">Save organisation settings</button></div>
      </form><div id="orgSettingsOut" aria-live="polite"></div>`;
      $("#orgSettingsForm", orgArea).onsubmit = async (ev) => {
        ev.preventDefault();
        const formData = new FormData(ev.target);
        const btn = $("button[type=submit]", ev.target);
        const days = numVal(formData.get("retention_days"));
        setBusy(btn, true, "Saving…");
        try {
          await PKApi.saveOrgSettings({
            mfa_required: formData.has("mfa_required"),
            retention_days: days === null ? null : Math.round(days),
          });
          if (seq !== state.routeSeq) return;
          $("#orgSettingsOut", orgArea).innerHTML =
            `<div class="alert alert-success" role="status"><b>Organisation settings saved.</b></div>`;
          toast("Organisation settings saved.");
        } catch (err) {
          markFieldErrors(ev.target, err.fieldErrors);
          showError($("#orgSettingsOut", orgArea), err);
        } finally { setBusy(btn, false); }
      };
    } catch (err) {
      if (seq !== state.routeSeq) return;
      orgArea.innerHTML = sectionErrorHtml(err, "Retry organisation settings");
      wireRetry(orgArea, loadOrg);
    }
  };

  const loadSessions = async () => {
    if (!sessionsArea) return;
    sessionsArea.innerHTML = loadingHtml("sessions");
    try {
      const payload = await PKApi.listSessions();
      if (seq !== state.routeSeq) return;
      const sessions = asList(payload, ["items", "sessions", "results"]);
      sessionsArea.innerHTML = sessions.length ? `<div class="table-wrap"><table>
        <caption class="sr-only">Active sessions</caption>
        <thead><tr><th scope="col">Session</th><th scope="col">Created</th>
        <th scope="col">Last seen</th><th scope="col">Device / address</th>
        <th scope="col">Actions</th></tr></thead>
        <tbody>${sessions.map((session) => {
          const current = session.current === true || session.is_current === true;
          return `<tr>
            <td><code class="copyable">${esc(String(session.id).slice(0, 12))}</code>
              ${current ? `<span class="badge badge-sla-ok">Current session</span>` : ""}</td>
            <td>${esc(pick(session, ["created_at", "created_at_text"], "")
              ? fmtTime(pick(session, ["created_at", "created_at_text"], "")) : "not reported")}</td>
            <td>${esc(pick(session, ["last_seen_at", "last_active_at", "expires_at"], "")
              ? fmtTime(pick(session, ["last_seen_at", "last_active_at", "expires_at"], "")) : "not reported")}</td>
            <td>${esc(pick(session, ["user_agent", "device", "ip", "ip_address"], "not reported"))}</td>
            <td>${current ? `<span class="mut">Sign out to end this one</span>`
              : `<button class="btn btn-small btn-ghost" type="button"
                   data-revoke-session="${esc(session.id)}">Revoke session</button>`}</td></tr>`;
        }).join("")}
        </tbody></table></div>`
        : emptyHtml("No active sessions reported.");
      $$("[data-revoke-session]", sessionsArea).forEach((btn) => btn.onclick = () =>
        armConfirm(btn, "Confirm revoke session?", async () => {
          setBusy(btn, true, "Revoking…");
          try {
            await PKApi.deleteSession(btn.dataset.revokeSession);
            if (seq !== state.routeSeq) return;
            toast("Session revoked.");
            loadSessions();
          } catch (err) { toast(errorMessage(err), "error"); setBusy(btn, false); }
        }));
    } catch (err) {
      if (seq !== state.routeSeq) return;
      sessionsArea.innerHTML = sectionErrorHtml(err, "Retry sessions");
      wireRetry(sessionsArea, loadSessions);
    }
  };

  const loadAudit = async () => {
    if (!auditArea) return;
    auditArea.innerHTML = loadingHtml("audit log");
    try {
      const payload = await PKApi.listAudit();
      if (seq !== state.routeSeq) return;
      const entries = asList(payload, ["items", "audit", "entries", "results"]);
      auditArea.innerHTML = entries.length ? `<div class="table-wrap"><table>
        <caption class="sr-only">Audit log, most recent first as returned</caption>
        <thead><tr><th scope="col">When</th><th scope="col">Action</th>
        <th scope="col">Actor</th><th scope="col">Detail</th></tr></thead>
        <tbody>${entries.slice(0, 50).map((entry) => `<tr>
          <td>${esc(pick(entry, ["created_at", "at", "event_at"], "")
            ? fmtTime(pick(entry, ["created_at", "at", "event_at"], "")) : "not reported")}</td>
          <td><b>${esc(pick(entry, ["action", "kind", "event"], "not reported"))}</b></td>
          <td>${esc(pick(entry, ["actor_name", "actor_email", "actor", "user_email"], "not reported"))}</td>
          <td>${esc(pick(entry, ["detail", "description", "summary"], ""))}</td></tr>`).join("")}
        </tbody></table></div>
        ${entries.length > 50 ? `<p class="hint">Showing 50 of ${esc(entries.length)} entries — export CSV for the full log.</p>` : ""}`
        : emptyHtml("No audit entries reported yet.");
    } catch (err) {
      if (seq !== state.routeSeq) return;
      auditArea.innerHTML = sectionErrorHtml(err, "Retry audit log");
      wireRetry(auditArea, loadAudit);
    }
  };
  const exportAuditBtn = $("#exportAuditBtn");
  if (exportAuditBtn) exportAuditBtn.onclick = () => runExport(
    exportAuditBtn, auditArea, () => PKApi.exportAudit("csv"),
    "athrix-audit.csv", "csv");

  const loadOutbox = async () => {
    if (!outboxArea) return;
    outboxArea.innerHTML = loadingHtml("outbox");
    try {
      const payload = await PKApi.getOutbox();
      if (seq !== state.routeSeq) return;
      const items = asList(payload, ["items", "outbox", "entries", "results"]);
      const pending = pick(payload, ["pending", "pending_count", "queued"], null);
      const failed = pick(payload, ["failed", "failed_count"], null);
      outboxArea.innerHTML = `
        <p class="btn-row" role="status">
          <span class="badge">Pending: ${esc(pending ?? items.filter((item) =>
            ["pending", "queued"].includes(String(item.status || ""))).length)}</span>
          <span class="badge ${numVal(failed) ? "badge-sla-breached" : ""}">Failed: ${esc(failed ?? items.filter((item) =>
            String(item.status || "") === "failed").length)}</span>
        </p>
        ${items.length ? `<div class="table-wrap"><table>
          <caption class="sr-only">Outbox entries</caption>
          <thead><tr><th scope="col">Kind</th><th scope="col">Status</th>
          <th scope="col">Attempts</th><th scope="col">Detail</th></tr></thead>
          <tbody>${items.slice(0, 25).map((item) => `<tr>
            <td>${esc(pick(item, ["kind", "type", "event"], "not reported"))}</td>
            <td>${esc(titleCase(item.status || "not reported"))}</td>
            <td>${esc(item.attempts ?? "not reported")}</td>
            <td>${esc(pick(item, ["detail", "error", "last_error", "summary"], ""))}</td></tr>`).join("")}
          </tbody></table></div>`
          : emptyHtml("Outbox is empty — nothing is waiting to send.")}`;
    } catch (err) {
      if (seq !== state.routeSeq) return;
      outboxArea.innerHTML = sectionErrorHtml(err, "Retry outbox");
      wireRetry(outboxArea, loadOutbox);
    }
  };
  const retryBtn = $("#outboxRetryBtn");
  if (retryBtn) retryBtn.onclick = async () => {
    setBusy(retryBtn, true, "Retrying outbox…");
    try {
      const payload = await PKApi.retryOutbox();
      if (seq !== state.routeSeq) return;
      const sent = pick(payload, ["sent", "delivered", "retried", "processed"], null);
      toast(sent !== null ? "Outbox retry processed " + sent + " item(s)."
        : "Outbox retry requested.");
      loadOutbox();
    } catch (err) {
      showError(outboxArea, err);
    } finally { setBusy(retryBtn, false); }
  };

  const loadAll = async () => {
    await loadShieldPanel(seq);
    await loadOrg(); await loadSessions(); await loadAudit(); await loadOutbox();
  };
  loadAll();
}

/* ---------- router / boot ---------- */
function render(preservePlace) {
  // preservePlace === true only for in-place writes/refreshes on the same
  // page. Route changes (hashchange passes an event object, not true) keep
  // the accessible default: focus main, scroll to top.
  const keep = preservePlace === true;
  const savedScroll = keep ? window.scrollY : 0;
  const active = keep && document.activeElement;
  const savedFocusId = active && active.id ? active.id : null;
  state.routeSeq++;
  const rawFull = location.hash.replace(/^#\/?/, "");
  const qAt = rawFull.indexOf("?");
  const raw = qAt >= 0 ? rawFull.slice(0, qAt) : rawFull;
  state.authQuery = new URLSearchParams(qAt >= 0 ? rawFull.slice(qAt + 1) : "");
  let route = "", arg = "";
  try {
    [route, arg] = raw.split("/").map((x) => decodeURIComponent(x || ""));
  } catch (e) { route = "__malformed__"; } // -> not-found page, never a crash
  try {
    if (!PKApi.hasToken()) {
      if (route !== "login" && route !== "signup") { location.hash = "#/login"; return; }
      authPage(route);
    } else if (route === "login" || route === "signup") {
      location.hash = "#/"; return;
    } else {
      if (!state.boot) return; // initial load renders when bootstrap arrives
      const pages = { "": overviewPage, new: newIncidentPage, history: historyPage,
        intelligence: intelligencePage, runbooks: runbooksPage,
        integrations: integrationsPage,
        memory: memoryPage, analytics: analyticsPage, tools: toolsPage,
        settings: settingsPage, help: helpPage };
      if (route === "incident" && arg) incidentPage(arg);
      else if (route === "memory-item" && arg) memoryItemPage(arg);
      else if (Object.hasOwn(pages, route) && !arg) pages[route]();
      else notFoundPage();
    }
  } catch (err) {
    /* Error boundary: one broken page must never blank the app or lose
       the mock banner. Show a friendly retry inside the normal shell;
       if even the shell fails, fall back to a plain retry screen. */
    try {
      shell("", "Something went wrong", `${pageHead("Something went wrong on this page",
        "ATHRIX hit an unexpected display error. Your records are unchanged — nothing was written by this failure.")}
        ${errorHtml(err)}
        <p class="btn-row"><button class="btn btn-primary" id="pageRetryBtn">Retry this page</button>
        <a class="btn" href="#/">Go to Incident Command Centre</a>
        <a class="btn" href="#/history">Investigation history</a></p>`);
      $("#pageRetryBtn").onclick = () => render(true);
    } catch (shellErr) {
      $("#app").innerHTML = `<main id="main" class="auth-wrap" tabindex="-1">
        <h1>ATHRIX</h1>${errorHtml(err)}
        <p>Your records are unchanged. Reload to try again.</p>
        <button class="btn btn-primary" id="retryBtn">Retry</button></main>`;
      $("#retryBtn").onclick = () => location.reload();
    }
  }
  const main = $("#main");
  if (keep) {
    const again = savedFocusId && document.getElementById(savedFocusId);
    if (again && !again.disabled) again.focus({ preventScroll: true });
    else if (main) main.focus({ preventScroll: true });
    window.scrollTo(0, savedScroll);
  } else {
    if (main) main.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
}

PKApi.setUnauthorizedHandler(() => {
  PKApi.clearToken(); state.boot = null; state.analysisCache.clear();
    state.retainEvidence.clear(); state.outcomeRequestIds = {};
  if (!/^#\/(login|signup)/.test(location.hash)) location.hash = "#/login";
});
window.addEventListener("hashchange", render);
const skipLink = $(".skip-link");
if (skipLink) skipLink.addEventListener("click", (e) => {
  e.preventDefault(); // "#main" would otherwise route to a not-found page
  const main = $("#main");
  if (main) { main.focus(); main.scrollIntoView(); }
});
applyPrefs();
(async () => {
  try {
    state.config = await PKApi.config();          
    if (PKApi.hasToken()) {
      try { await refreshBoot(); }                 // 1 consolidated call
      catch (e) {
        if (e.status === 401) { PKApi.clearToken(); }
        else {
          $("#app").innerHTML = `<main id="main" class="auth-wrap">${pageHead("ATHRIX")}
            ${errorHtml(e)}<p>Your session was kept. Retry when the backend is reachable.</p>
            <button class="btn btn-primary" id="retryBtn">Retry</button>
            <button class="btn btn-ghost" id="signOut">Sign out</button></main>`;
          $("#retryBtn").onclick = () => location.reload();
          $("#signOut").onclick = () => { PKApi.clearToken(); location.hash = "#/login"; render(); };
          return;
        }
      }
    }
    render();
  } catch (e) {
    $("#app").innerHTML = `<main id="main" class="auth-wrap"><h1>ATHRIX</h1>${errorHtml(e)}
      <p>The backend could not be reached, so no data is shown rather than stale or invented data.</p>
      <button class="btn btn-primary" id="retryBtn">Retry</button></main>`;
  }
})();
