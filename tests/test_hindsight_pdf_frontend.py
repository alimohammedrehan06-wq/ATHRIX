"""PDF-compliance frontend checks: on-screen Retain/Recall/Reflect evidence,
honest LLM and error states, and a page/control audit against the real
FastAPI routes.

No browser is available, so pages are executed in Node against a DOM stub
and the generated markup is asserted. That is DOM-stub evidence, NOT
screenshot, keyboard or screen-reader verification, and no live
Hindsight/LLM call is made anywhere here.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
APP = (DIST / "app.js").read_text()
API = (DIST / "api.js").read_text()

# ---------------------------------------------------------------- audit ---

def test_frontend_calls_only_real_backend_routes():
    backend = (ROOT / "recallops" / "main.py").read_text()
    routes = {(m.upper(), p) for m, p in
              re.findall(r'@app\.(get|post|put|patch|delete)\("([^"]+)"', backend)}
    used = {  # (method, backend route): fragment that must be in dist/api.js
        ("GET", "/api/config"): '"/api/config"',
        ("GET", "/api/service-status"): '"/api/service-status"',
        ("GET", "/api/bootstrap"): '"/api/bootstrap"',
        ("GET", "/api/benchmark"): '"/api/benchmark"',
        ("POST", "/api/auth/signup"): '"/api/auth/signup"',
        ("POST", "/api/auth/login"): '"/api/auth/login"',
        ("POST", "/api/incidents"): '"/api/incidents"',
        ("POST", "/api/incidents/inject"): '"/api/incidents/inject"',
        ("POST", "/api/incidents/{incident_id}/analysis"): '"/analysis"',
        ("POST", "/api/incidents/{incident_id}/notes"): '"/notes"',
        ("POST", "/api/incidents/{incident_id}/actions"): '"/actions"',
        ("POST", "/api/incidents/{incident_id}/actions/{action_id}/attempted"):
            '"/attempted"',
        ("POST", "/api/incidents/{incident_id}/outcome"): '"/outcome"',
        ("POST", "/api/memory/recall"): '"/api/memory/recall"',
        ("POST", "/api/memory/reflect"): '"/api/memory/reflect"',
        ("POST", "/api/deploys/risk-check"): '"/api/deploys/risk-check"',
        ("POST", "/api/seed-demo"): '"/api/seed-demo"',
    }
    for route, fragment in used.items():
        assert route in routes, f"frontend uses invented route {route}"
        assert fragment in API, fragment
    # Incident retrieval reuses the one bootstrap; no invented detail call.
    assert API.count("fetch(") == 1 and "fetch(" not in APP


def test_every_visible_control_is_wired():
    button_ids = set(re.findall(r'<button[^>]*(?<![-\w])id="([^"]+)"', APP))
    wired = {  # id -> handler evidence; createBtn is its form's submit
        "navToggle": '$("#navToggle").onclick', "navScrim": '$("#navScrim").onclick',
        "refreshBtn": '$("#refreshBtn").onclick', "logoutBtn": '$("#logoutBtn").onclick',
        "createBtn": '$("#incidentForm").onsubmit', "retryBoot": '$("#retryBoot").onclick',
        "copyId": '$("#copyId").onclick', "runAnalysis": "runBtn.onclick",
        "od-confirm": '$("#od-confirm").onclick', "od-cancel": '$("#od-cancel").onclick',
        "seedMore": "seedMore.onclick", "resetFilters": '$("#resetFilters").onclick',
        "prevPage": "prev.onclick", "nextPage": "next.onclick",
        "rangeReset": '$("#rangeReset").onclick', "benchBtn": '$("#benchBtn").onclick',
        "mlBtn": '$("#mlBtn").onclick', "statusBtn": '$("#statusBtn").onclick', "seedBtn": '$("#seedBtn").onclick',
        "signOut": '$("#signOut").onclick',
        "guidedFillBtn": '$("#guidedFillBtn").onclick',
        "guidedClearBtn": '$("#guidedClearBtn").onclick',
        "retryBtn": '$("#retryBtn").onclick',
        "revokeBtn": '$("#revokeBtn").onclick',
        "mfaRegenBtn": '$("#mfaRegenBtn").onclick',
        "mfaDisableBtn": '$("#mfaDisableBtn").onclick',
        "copySecretBtn": '$("#copySecretBtn"', "dismissSecretBtn": '$("#dismissSecretBtn"',
        "exportAuditBtn": '$("#exportAuditBtn"', "exportIncidentsCsv": '$("#exportIncidentsCsv"',
        "exportIncidentsJson": '$("#exportIncidentsJson"', "incidentExportCsv": '$("#incidentExportCsv"',
        "incidentExportJson": '$("#incidentExportJson"', "markReadBtn": '$("#markReadBtn"',
        "outboxRetryBtn": '$("#outboxRetryBtn"', "pageRetryBtn": '$("#pageRetryBtn"',
        "pmCopyBtn": '$("#pmCopyBtn"', "pmDownloadBtn": '$("#pmDownloadBtn"',
        "postmortemBtn": '$("#postmortemBtn"', "runbookRecBtn": '$("#runbookRecBtn"',
        "serverSearchBtn": '$("#serverSearchBtn"',
        "selfHealRecheckBtn": '$("#selfHealRecheckBtn"',
        "selfHealRecoverBtn": '$("#selfHealRecoverBtn"',
        "selfHealRetryOutboxBtn": '$("#selfHealRetryOutboxBtn"',
        "demoStartBtn": '$("#demoStartBtn"',
    }
    assert button_ids == set(wired), button_ids ^ set(wired)  # new button => audit it
    for btn, evidence in wired.items():
        assert evidence in APP, btn
    for form in re.findall(r'<form id="([^"]+)"', APP):
        # direct $("#x").onsubmit or const v = $("#x"); ... v.onsubmit
        direct = bool(re.search(r'\$\("#' + form + r'"[^)]*\)\.onsubmit', APP))
        m = re.search(r'const (\w+) = \$\("#' + form + r'"', APP)
        indirect = bool(m and f"{m.group(1)}.onsubmit" in APP)
        helper = bool(re.search(
            r'(masterWireForm|entWireForm|trustWireForm)\(\$\("#'
            + form + r'"', APP))
        assert direct or indirect or helper, form
    for data in set(re.findall(r"data-([a-z-]+)=", APP)):
        assert f'[data-{data}]' in APP or 'dataset.' + ''.join(w.title() if i else w for i,w in enumerate(data.split('-'))) in APP, data
    assert '$("#retryBtn").onclick = () => location.reload();' in APP  # boot-failure retry, no inline handler (CSP)
    # Navigation: every nav route has a page, plus detail routes and not-found.
    for route in ('"": overviewPage', "new: newIncidentPage", "history: historyPage",
                  "memory: memoryPage", "analytics: analyticsPage", "tools: toolsPage",
                  "settings: settingsPage", "help: helpPage",
                  'route === "incident"', 'route === "memory-item"', "notFoundPage()"):
        assert route in APP, route


def test_forms_validate_and_states_exist():
    for text in ("reportValidity()", "is required", "Verified successful requires evidence",
                 "Only an engineer can confirm", "aria-invalid", "setBusy(",
                 'role="status"', 'class="empty"', "errorHtml(", "toast(",
                 "No relevant memory", "Partial result", "Degraded —",
                 "Duplicate submission recognised"):
        assert text in APP, text


def test_no_demo_credential_or_secret_in_dist():
    dist = "\n".join((DIST / n).read_text()
                     for n in ("app.js", "api.js", "index.html", "styles.css"))
    assert not re.search(r"demo@|recallops\.local|demo[_-]?password|password\s*[:=]\s*['\"]\w",
                         dist, re.I)
    assert "no shared demo login" in APP  # users sign up fresh
    assert not re.search(r'<input[^>]*name="(email|password)"[^>]*\bvalue=', APP)
    assert "Authorization" not in API  # HttpOnly cookie, no JS token
    assert not re.search(r"api_key\s*[:=]\s*['\"]\w", APP)  # field name only, shown once, never hardcoded/stored
    assert "X-CSRF-Token" in API


def test_no_polling_or_extra_calls_for_evidence():
    assert "setInterval" not in APP + API and "Promise.all" not in APP + API
    helpers = APP.split("on-screen evidence helpers")[1].split("function counts")[0]
    assert "PKApi" not in helpers  # evidence renders from payloads already loaded
    # Stable outcome idempotency id, cleared only on success.
    assert "state.outcomeRequestIds[id] = newRequestId()" in APP
    assert "client_request_id: state.outcomeRequestIds[id]" in APP
    assert "delete state.outcomeRequestIds[id]" in APP


def test_sqlite_and_mock_labelled_honestly():
    for text in ("Local SQLite data", "NOT Hindsight",
                 "configured, NOT verified",
                 "SQLite records survive a restart",
                 "SQLite is not a memory substitute",
                 "not been verified live",
                 "Possible lead, not proof", "no automatic remediation"):
        assert text in APP, text
    assert "xano" not in (APP + API).lower()
    assert "vanishes on restart" not in APP


# ------------------------------------------------------------ DOM stub ----

HARNESS = r"""
import fs from 'node:fs'; import vm from 'node:vm'; import assert from 'node:assert';
const els = new Map();
const make = () => ({innerHTML:'', textContent:'', dataset:{}, style:{}, hidden:false,
  classList:{toggle(){}, contains:()=>false, add(){}, remove(){}},
  addEventListener(){}, setAttribute(){}, removeAttribute(){}, focus(){},
  scrollIntoView(){}, close(){}, showModal(){}, appendChild(){}, remove(){},
  querySelector:()=>make(), querySelectorAll:()=>[], elements:{}});
const getEl = (s) => { if (!els.has(s)) els.set(s, make()); return els.get(s); };
const ctx = {console, setTimeout, crypto:{randomUUID:()=>'uuid-test-1234'},
  localStorage:{getItem:()=>null, setItem(){}},
  location:{hash:'#/'}, navigator:{},
  document:{body:make(), activeElement:null, querySelector:getEl,
    querySelectorAll:()=>[], getElementById:(id)=>getEl('#'+id), createElement:()=>make()},
  window:{addEventListener(){}, scrollY:0, scrollTo(){}},
  PKApi:{setUnauthorizedHandler(){}, hasToken:()=>false, config:()=>new Promise(()=>{})}};
vm.createContext(ctx);
let app = fs.readFileSync(process.argv[2], 'utf8');
app += `\n;globalThis.__t={state,errorHtml,errorMessage,llmHtml,retainEvidenceHtml,
  reflectHtml,persistenceHtml,serviceStatusHtml,memoryCard,analysisHtml,actorText,
  overviewPage,newIncidentPage,incidentPage,memoryPage,memoryItemPage,historyPage,
  analyticsPage,toolsPage,settingsPage,helpPage,authPage,notFoundPage};`;
vm.runInContext(app, ctx);
const T = ctx.__t, state = T.state;
let n = 0; const ok = (c, m) => { assert.ok(c, m); n++; };
const X = '<script>alert(1)</script>';
const noX = (h, m) => ok(!h.includes(X) && !h.includes('onerror='), m + ' escaped');

state.config = {title:'AI-Powered Self-Learning Incident Intelligence Agent',
  data_mode:'sqlite', memory_mode:'mock', is_hindsight:false, banner:'MOCK MEMORY',
  version:'1', codename:'RecallOps', baseline_label:'runbook',
  team:[{name:'Dasari Sumith',role:'Team Leader'},{name:'Mohammad Rehan Ali',role:'Team'},
        {name:'G. Sree Satvik Reddy',role:'Team'}],
  outcome_states:['suggested','attempted','verified_successful','failed','inconclusive']
    .map(id => ({id, label:id.replaceAll('_',' '), meaning:'m'})),
  environments:['production','simulated'], severities:['critical','high','medium','low','unspecified'],
  field_limits:{}, services:[], scenarios:[{id:'s1',name:'Sim',service:'Payments',title:'t'}],
  deploy_examples:[{service:'Payments',change:'deploy'}],
  service_status:{backend:{status:'up',verified:true,note:''},
    data:{mode:'sqlite',verified:true,note:'persistent local SQLite'},
    memory:{mode:'mock',verified:true,note:'NOT Hindsight'},
    llm:{mode:'groq',configured:true,verified:null,model:'model-x',note:'Key present, unprobed.',
         api_key:'DUMMY-KEY-MUST-NOT-RENDER'},
    version:'1', product:'ATHRIX', codename:'RecallOps'}};
const mem = (id, st, extra={}) => ({id, title:'Pool exhausted', service:'Payments',
  environment:'simulated', symptoms:'timeouts', fix_attempted:'close leaks', outcome:st,
  outcome_state:st, outcome_label:st, source:'live-outcome', simulated:false,
  source_incident_id:1, occurred_at:'2026-12-16T10:00:00Z', confirmed_by_name:'Rehan',
  confirmed_at:'2026-12-16T11:00:00Z', evidence:'flat 1h', ...extra});
state.boot = {user:{name:'Rehan',email:'r@example.test'}, organisation:{name:'Org'},
  incidents:[{id:1,title:'Checkout pool '+X,service:'Payments',environment:'simulated',
    severity:'critical',status:'resolved',description:'d',logs:['ERROR pool'],
    occurred_at:'2026-12-16T10:00:00Z',created_at_text:'2026-12-16T10:00:00Z',
    updated_at_text:'2026-12-16T12:00:00Z',created_by_name:'Rehan',scenario_id:'custom'},
   {id:2,title:'Session acquisition failures',service:'Payments',environment:'simulated',
    severity:'high',status:'open',description:'d2',logs:[],occurred_at:'2026-12-16T13:00:00Z',
    created_at_text:'2026-12-16T13:00:00Z',updated_at_text:'2026-12-16T13:00:00Z',scenario_id:'custom'}],
  memories:[mem('INC-LIVE1','verified_successful'), mem('INC-FAIL1','failed'),
    mem('INC-INCON1','inconclusive'),
    mem('INC-1001','verified_successful',{simulated:true,source:'seed',source_incident_id:null,
      confirmed_by_name:null,confirmed_at:null})],
  notes:[{id:1,incident_id:1,note:'checked pool',created_by_name:'Rehan',created_at_text:'2026-12-16T10:30:00Z'}],
  actions:['suggested','attempted','verified_successful','failed','inconclusive'].map((st,i)=>(
    {id:i+1,incident_id:1,action_text:'act '+st,state:st,state_label:st,source:'engineer',
     created_by_name:'Rehan',created_at_text:'2026-12-16T10:00:00Z',
     attempted_by_name:'Rehan',attempted_at:'2026-12-16T10:20:00Z'})),
  timeline:[{id:1,incident_id:1,kind:'memory_retained',title:'Retained',detail:'INC-LIVE1',
    event_at:'2026-12-16T11:00:00Z',actor_name:'Rehan'},
   {id:2,incident_id:1,kind:'note',title:'Note',detail:'n',event_at:'2026-12-16T10:30:00Z',user_id:7}],
  memory_activity:{note:'process-local',persistent_retains:[],session:[],session_counts:{}},
  observations:{label:'local',observations:[]}};

// --- retain evidence: mock unmistakable, real-only document/bank, duplicate
let h = T.retainEvidenceHtml({retained:true,reference:'INC-LIVE1',retained_at:'2026-12-16T11:00:00Z',
  provider:'mock (no Hindsight retain)',is_hindsight:false,document_id:'DOC-FAKE',bank_id:'BANK-FAKE'},
  state.boot.memories[0], false);
ok(h.includes('mock, NOT Hindsight') && h.includes('INC-LIVE1') && h.includes('16 Dec 2026'), 'mock retain evidence');
ok(!h.includes('DOC-FAKE') && !h.includes('BANK-FAKE'), 'no document/bank for mock');
ok(h.includes('#/incident/1') && h.includes('verified_successful'), 'retain source + outcome');
h = T.retainEvidenceHtml({retained:true,reference:'INC-LIVE1',retained_at:'2026-12-16T11:00:00Z',
  provider:'hindsight',is_hindsight:true,document_id:'doc-1',bank_id:'bank-1'}, state.boot.memories[0], true);
ok(h.includes('Retain evidence — Hindsight') && h.includes('doc-1') && h.includes('bank-1'), 'real retain refs');
ok(h.includes('Duplicate submission recognised') && h.includes('no second memory'), 'duplicate honest');
ok(T.retainEvidenceHtml({}, {}, false).includes('not reported'), 'old retain payload safe');
ok(T.retainEvidenceHtml({retained:false}, {}, false).includes('Not retained'), 'not retained said plainly');
noX(T.retainEvidenceHtml({reference:X,provider:X,is_hindsight:false}, {}, false), 'retain');

// --- LLM: every state, core usable, never a key
for (const [st, want] of [['disabled','LLM disabled'],['unavailable','LLM unavailable'],
    ['invalid_output','rejected as invalid']]) {
  h = T.llmHtml({status:st, provider:'groq', model:'m', note:'n', api_key:'DUMMY-KEY'});
  ok(h.includes(want) && h.includes('core workflow still works') && !h.includes('DUMMY-KEY'), st);
}
ok(T.llmHtml(undefined).includes('not reported'), 'absent llm safe');
h = T.llmHtml({status:'ok', provider:'groq', model:'model-x', summary:'Pool leak likely '+X,
  leads:['Check idle sessions'], missing_evidence:['pool metrics'],
  cited_incident_ids:['INC-LIVE1', 1, 'INC-UNKNOWN'], note:'reasoning only', api_key:'DUMMY-KEY'});
ok(h.includes('not facts') && h.includes('Check idle sessions') && h.includes('pool metrics'), 'llm ok');
ok(h.includes('#/memory-item/INC-LIVE1') && h.includes('#/incident/1') && h.includes('INC-UNKNOWN'), 'cited links');
ok(!h.includes('DUMMY-KEY'), 'llm key never rendered'); noX(h, 'llm');

// --- errors: request id, Hindsight unavailable, no fake fallback
h = T.errorHtml({message:'boom '+X, requestId:'req-abc-1', errorType:'memory_unavailable', operation:'recall'});
ok(h.includes('req-abc-1') && h.includes('mock — NOT Hindsight') && h.includes('No fake fallback'), 'mock memory down');
noX(h, 'error');
state.config.is_hindsight = true;
ok(T.errorHtml({message:'down', request_id:'req-2', errorType:'memory_unavailable'})
  .includes('Hindsight unavailable'), 'hindsight unavailable explicit');
ok(T.errorMessage({message:'x', requestId:'req-3'}).includes('Request ID: req-3'), 'toast request id');
h = T.persistenceHtml();
ok(h.includes('SQLite records survive a restart') && h.includes('designed to survive')
  && h.includes('not live verification'), 'sqlite survives, hindsight unverified');
state.config.is_hindsight = false;
h = T.persistenceHtml();
ok(h.includes('SQLite records survive a restart') && h.includes('recomputes from those stored records')
  && h.includes('proves nothing about Hindsight') && !h.includes('vanishes'),
  'mock persistence honest');

// --- service status LLM configured vs verified
h = T.serviceStatusHtml(state.config.service_status);
ok(h.includes('LLM') && h.includes('configured') && h.includes('NOT verified by this request')
  && h.includes('model-x') && !h.includes('DUMMY-KEY'), 'llm status, no key');
ok(T.serviceStatusHtml({backend:{},data:{},memory:{}}).includes('status not reported'), 'old status safe');

// --- recall card + reflect traceability
h = T.memoryCard({...state.boot.memories[0], score:0.57, rank:1,
  score_components:{tfidf:0.5, service:0.07}, relevance:{note:'ranked'}});
ok(h.includes('0.57') && h.includes('tfidf: 0.5') && h.includes('Possible lead, not proof')
  && h.includes('#/incident/1') && h.includes('Provenance') && h.includes('Verification'), 'recall evidence');
h = T.reflectHtml({provider:'mock', is_hindsight:false, memories_in_bank:4, simulated_memories:1,
  observed_patterns:{source:'local counts',
    recurring_arcs:[{arc:'pool '+X, memories:3, source_memory_ids:['INC-LIVE1','INC-FAIL1'], incident_ids:[1]}],
    non_repeated_arcs:[{arc:'dns', memories:1, memory_ids:['INC-INCON1']}],
    by_service:{Payments:4}, by_outcome_state:{failed:1}, by_raw_outcome:{failed:1}},
  interpretation:{text:'pool repeats', based_on:['INC-LIVE1', 2], label:'mock', note:''}});
ok(h.includes('NOT Hindsight') && h.includes('#/memory-item/INC-LIVE1') && h.includes('#/incident/1')
  && h.includes('Non-repeated') && h.includes('dns') && h.includes('traceable'), 'reflect traceable');
noX(h, 'reflect');
h = T.reflectHtml({observed_patterns:{recurring_arcs:[{arc:'a',memories:2}]}, interpretation:{}});
ok(h.includes('Source ids not returned') && h.includes('did not return a separate non-repeated'), 'reflect gaps honest');
ok(T.actorText({actor_name:'Rehan'}).includes('Rehan') && T.actorText({user_id:7}).includes('#7'), 'audit actor');

// --- analysis: leads, partial reflect, old payload
const analysis = {summary:'s', summary_source:'local', observed_facts:[], extracted_signals:{},
  has_relevant_history:true, confidence:'medium', confidence_reasons:[],
  hypotheses:[{possible_cause:'leak '+X, arc:'pool', evidence_score:0.4, top_score:0.57,
    meets_evidence_threshold:true, has_worked_fix:true, status:'hypothesis',
    supporting_incidents:['INC-LIVE1'], why_relevant:'same pool signals',
    missing_evidence:['idle session count']}],
  suggestions:[{action_text:'Check pool', state_label:'Suggested', first_check:'idle sessions',
    why_relevant:'recalled fix worked', missing_evidence:'current pool metrics', note:'lead'}],
  do_not_do:[{fix:'restart', outcome_state:'failed', outcome:'temporary', incident:'INC-FAIL1', why:'recurred'}],
  recalled_memories:[{...state.boot.memories[0], score:0.57, score_components:{tfidf:0.57}}],
  retrieval:{provider:'mock', is_hindsight:false}, reflect_error:{detail:'reflect down', request_id:'req-9'},
  llm:{status:'unavailable', note:'no key'}};
h = T.analysisHtml({analysis, diagnosis:{}, compare:{memory_off:{}}});
ok(h.includes('Why this may be relevant') && h.includes('Missing evidence')
  && h.includes('idle session count') && h.includes('current pool metrics'), 'leads why/missing');
ok(h.includes('Partial result') && h.includes('req-9') && h.includes('LLM unavailable')
  && h.includes('no automatic remediation'), 'partial + degraded');
noX(h, 'analysis');
ok(T.analysisHtml({analysis:{has_relevant_history:false}, diagnosis:{}, compare:{}})
  .includes('No relevant memory'), 'old/partial analysis safe');

// --- every page renders in the stub, lifecycle states visible
state.analysisCache.set('1', {analysis, diagnosis:{}, compare:{memory_off:{}}});
state.retainEvidence.set('1', {retain:{retained:true, reference:'INC-LIVE1',
  retained_at:'2026-12-16T11:00:00Z', provider:'mock', is_hindsight:false},
  memory:state.boot.memories[0], duplicate:false});
const page = (fn, ...a) => { els.clear(); fn(...a); return getEl('#app').innerHTML; };
ok(page(T.overviewPage).includes('Incident Command Centre'), 'overview');
ok(page(T.newIncidentPage).includes('New incident'), 'new incident');
h = page(T.incidentPage, '1');
for (const st of ['suggested','attempted','verified_successful','failed','inconclusive'])
  ok(h.includes('outcome-' + st), 'lifecycle state ' + st);
ok(h.includes('Last retain result') && h.includes('NOT Hindsight') && h.includes('audit history')
  && h.includes('by Rehan') && h.includes('by user #7') && h.includes('checked pool'), 'detail evidence+audit');
noX(h, 'incident page');
ok(page(T.incidentPage, '999').includes('Incident not found'), 'missing incident');
h = page(T.memoryPage);
ok(h.includes('Memory Centre') && h.includes('Persistence check') && h.includes('INC-FAIL1')
  && h.includes('INC-INCON1') && h.includes('LLM'), 'memory centre');
ok(page(T.memoryItemPage, 'INC-LIVE1').includes('Provenance'), 'memory item');
page(T.historyPage); ok(getEl('#historyResults').innerHTML.includes('Checkout pool'), 'history rows');
ok(page(T.analyticsPage).includes('Analytics'), 'analytics');
ok(page(T.toolsPage).includes('benchmark'), 'tools');
h = page(T.settingsPage);
ok(h.includes('Service status') && h.includes('model-x') && !h.includes('DUMMY-KEY'), 'settings llm');
ok(page(T.helpPage).includes('Persistence check'), 'help');
ok(page(T.authPage, 'login').includes('no shared demo login'), 'login');
ok(page(T.authPage, 'signup').includes('Create your organisation'), 'signup');
ok(page(T.notFoundPage).includes('Page not found'), 'not found');
// empty states
state.boot = {...state.boot, incidents:[], memories:[], actions:[], notes:[], timeline:[]};
ok(page(T.overviewPage).includes('No incidents yet'), 'empty overview');
ok(page(T.memoryPage).includes('No live outcome retained yet'), 'empty memory');
console.log('PDF-FRONTEND-CHECKS', n);
"""


def _node(tmp_path, name, source, *args):
    node = shutil.which("node")
    if not node:
        pytest.skip("node unavailable")
    script = tmp_path / name
    script.write_text(source)
    out = subprocess.run([node, str(script), *map(str, args)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return out.stdout


def test_evidence_llm_errors_and_all_pages_in_dom_stub(tmp_path):
    out = _node(tmp_path, "pdf.mjs", HARNESS, DIST / "app.js")
    assert "PDF-FRONTEND-CHECKS" in out
    assert int(out.rsplit(" ", 1)[1]) >= 55


API_HARNESS = r"""
import fs from 'node:fs'; import assert from 'node:assert';
globalThis.window = globalThis;
let store = {projectk_token: 't'}, mode = 'json-id', seen = null;
globalThis.document = {cookie: 'projectk_csrf=csrf-test'};
globalThis.fetch = async (path, opts) => {
  seen = {path, body: opts.body ? JSON.parse(opts.body) : null};
  const head = (id) => ({get:(h)=> h === 'X-Request-ID' ? id : null});
  if (mode === 'json-id') return {ok:false, status:502, headers:head('hdr-1'),
    json:async()=>({detail:'Hindsight down', error_type:'memory_unavailable',
      operation:'recall', request_id:'req-json-1'})};
  if (mode === 'header-id') return {ok:false, status:500, headers:head('req-hdr-2'),
    json:async()=>({detail:'x'})};
  if (mode === 'no-headers') return {ok:false, status:404, json:async()=>({detail:'gone'})};
  if (mode === 'malformed') return {ok:true, status:200, headers:head('req-3'),
    json:async()=>{ throw new Error('bad'); }};
  return {ok:true, status:200, headers:head('req-4'), json:async()=>({duplicate:true})};
};
eval(fs.readFileSync(process.argv[2], 'utf8'));
let n = 0; const ok = (c,m)=>{ assert.ok(c,m); n++; };
const grab = async () => { try { await window.PKApi.bootstrap(); } catch (e) { return e; } };
let e = await grab();
ok(e.requestId === 'req-json-1' && e.errorType === 'memory_unavailable' && e.operation === 'recall', 'json request id');
mode = 'header-id'; e = await grab(); ok(e.requestId === 'req-hdr-2', 'header request id');
mode = 'no-headers'; e = await grab(); ok(e.requestId === null && e.status === 404, 'old backend safe');
mode = 'malformed'; e = await grab(); ok(e.errorType === 'malformed' && e.requestId === 'req-3', 'malformed id');
mode = 'ok';
const r = await window.PKApi.outcome(1, {client_request_id:'stable-1234', engineer_confirmed:true});
ok(r.duplicate === true && seen.path === '/api/incidents/1/outcome'
  && seen.body.client_request_id === 'stable-1234', 'outcome idempotency sent');
console.log('API-CHECKS', n);
"""


def test_api_client_request_ids_and_outcome_idempotency(tmp_path):
    assert "API-CHECKS 5" in _node(tmp_path, "api.mjs", API_HARNESS, DIST / "api.js")
