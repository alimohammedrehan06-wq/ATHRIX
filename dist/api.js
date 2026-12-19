"use strict";
/* ATHRIX central API client — the ONLY place network requests are made.
   Callers load /api/config + one consolidated /api/bootstrap and reuse it;
   no polling, no parallel data calls. The session token lives ONLY in
   an HttpOnly cookie set by the backend — JavaScript can never read it,
   so XSS cannot exfiltrate it. Mutations send the CSRF double-submit
   header. No Hindsight or LLM secret ever reaches the browser.
   Nothing here is logged. */
(function () {
  const CSRF_COOKIE = "projectk_csrf";
  let authenticated = false;
  const TIMEOUT_MS = 25000;
  let onUnauthorized = null;

  class ApiError extends Error {
    constructor(message, opts) {
      super(message);
      opts = opts || {};
      this.status = opts.status || 0;
      this.errorType = opts.errorType || "network";
      this.retryable = !!opts.retryable;
      this.fieldErrors = opts.fieldErrors || [];
      this.detail = opts.detail || message;
      this.requestId = opts.requestId || null;
      this.operation = opts.operation || null;
    }
  }

  const HINTS = {
    400: "The request was rejected. If this involves a dangerous action, explicit human approval is required.",
    401: "Your session is missing or has expired. Sign in again.",
    403: "You are signed in, but this is not allowed for your account.",
    404: "Not found in your organisation.",
    409: "That change conflicts with the current state (for example, an outcome transition that is not allowed). Refresh the data and check the current state.",
    422: "Some fields need fixing — see the messages below.",
    429: "Rate limit reached by an upstream memory or LLM service. Wait a little, then deliberately retry once.",
    503: "The local SQLite database is busy, unavailable or corrupt. Nothing was invented; read the message before retrying.",
    502: "A backend service is unreachable or failed. Nothing was invented in its place; check the message before retrying, especially for writes.",
  };

  async function request(path, opts) {
    opts = opts || {};
    const headers = { "Content-Type": "application/json" };
    const csrf = document.cookie.split("; ").find(
      (c) => c.startsWith(CSRF_COOKIE + "="));
    if (csrf) headers["X-CSRF-Token"] = decodeURIComponent(
      csrf.slice(CSRF_COOKIE.length + 1));
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), TIMEOUT_MS);
    let res;
    try {
      res = await fetch(path, {
        method: opts.method || "GET",
        headers,
        body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
        signal: ctrl.signal,
      });
    } catch (e) {
      clearTimeout(timer);
      if (e && e.name === "AbortError") {
        throw new ApiError(
          "Request timed out after 25 seconds. The backend may still have processed a write — refresh the data before resubmitting.",
          { errorType: "timeout", retryable: true });
      }
      throw new ApiError(
        "Could not reach the ATHRIX backend (offline or server down). Your entered data is still on this page.",
        { errorType: "offline", retryable: true });
    }
    clearTimeout(timer);
    let data = null;
    try { data = await res.json(); } catch (e) { /* malformed body handled below */ }
    /* Every response carries X-Request-ID; error JSON repeats it as
       request_id. Headers are read defensively so an older backend (or a
       test stub without headers) still works. */
    const headerId = res.headers && typeof res.headers.get === "function"
      ? res.headers.get("X-Request-ID") : null;
    const requestId = (data && data.request_id) || headerId || null;
    if (res.ok) {
      if (data === null || typeof data !== "object") {
        throw new ApiError("The backend returned a malformed response. No result is shown rather than a guessed one.",
          { status: res.status, errorType: "malformed", retryable: true, requestId });
      }
      return data;
    }
    const detail = (data && (data.detail || data.hint)) || ("Request failed (" + res.status + ").");
    const hint = HINTS[res.status] || (res.status >= 500
      ? "Server error. Nothing was invented in its place." : "");
    const err = new ApiError(hint && hint !== detail ? detail + " " + hint : detail, {
      status: res.status,
      errorType: (data && data.error_type) || "http",
      retryable: !!(data && data.retryable),
      fieldErrors: (data && Array.isArray(data.errors)) ? data.errors : [],
      detail,
      requestId,
      operation: (data && data.operation) || null,
    });
    if (res.status === 401 && authenticated && onUnauthorized) onUnauthorized(err);
    throw err;
  }

  const get = (p) => request(p);
  const post = (p, body) => request(p, { method: "POST", body: body || {} });
  const del = (p) => request(p, { method: "DELETE" });
  const enc = encodeURIComponent;
  /* Query string from defined, non-empty values only, so optional
     filters never send "undefined" or blank parameters. */
  const qs = (params) => {
    const parts = Object.entries(params || {})
      .filter(([, v]) => v !== undefined && v !== null && v !== "")
      .map(([k, v]) => enc(k) + "=" + enc(v));
    return parts.length ? "?" + parts.join("&") : "";
  };

  window.PKApi = {
    ApiError,
    setUnauthorizedHandler(fn) { onUnauthorized = fn; },
    // Session hint only: presence of the (non-secret) CSRF cookie.
    // The real session token is HttpOnly and unreadable here.
    hasToken: () => authenticated || document.cookie.split("; ").some(
      (c) => c.startsWith(CSRF_COOKIE + "=")),
    setToken() { authenticated = true; },
    clearToken() {
      authenticated = false;
      document.cookie = CSRF_COOKIE + "=; Max-Age=0; Path=/; SameSite=Strict";
    },
    config: () => get("/api/config"),
    serviceStatus: () => get("/api/service-status"),
    login: (b) => post("/api/auth/login", b),
    mfaVerify: (b) => post("/api/auth/mfa/verify", b),
    mfaStatus: () => get("/api/auth/mfa/status"),
    mfaEnroll: (b) => post("/api/auth/mfa/enroll", b),
    mfaConfirm: (b) => post("/api/auth/mfa/confirm", b),
    mfaDisable: (b) => post("/api/auth/mfa/disable", b),
    mfaRecoveryCodes: (b) => post("/api/auth/mfa/recovery-codes", b),
    changePassword: (b) => post("/api/auth/change-password", b),
    revokeSessions: () => post("/api/auth/revoke-sessions"),
    logout: () => post("/api/auth/logout"),
    signup: (b) => post("/api/auth/signup", b),
    bootstrap: () => get("/api/bootstrap"),
    createIncident: (b) => post("/api/incidents", b),
    inject: (b) => post("/api/incidents/inject", b),
    analysis: (id) => post("/api/incidents/" + encodeURIComponent(id) + "/analysis"),
    addNote: (id, b) => post("/api/incidents/" + encodeURIComponent(id) + "/notes", b),
    addAction: (id, b) => post("/api/incidents/" + encodeURIComponent(id) + "/actions", b),
    attemptAction: (id, aid, b) => post(
      "/api/incidents/" + encodeURIComponent(id) + "/actions/" + encodeURIComponent(aid) + "/attempted", b),
    outcome: (id, b) => post("/api/incidents/" + encodeURIComponent(id) + "/outcome", b),
    recall: (b) => post("/api/memory/recall", b),
    reflect: (b) => post("/api/memory/reflect", b),
    deployRisk: (b) => post("/api/deploys/risk-check", b),
    benchmark: () => get("/api/benchmark"),
    seedDemo: () => post("/api/seed-demo"),
    mlModel: () => get("/api/ml/model"),
    mlPredict: (b) => post("/api/ml/predict", b),

    /* ---- advanced operations (human-in-the-loop throughout) ---- */
    // Server-side paginated/filtered incident search:
    // {items,total,page,...}; params q,service,severity,status,
    // workflow_stage,page,page_size.
    listIncidents: (params) => get("/api/incidents" + qs(params)),
    assignIncident: (id, b) => post("/api/incidents/" + enc(id) + "/assign", b),
    setWorkflow: (id, b) => post("/api/incidents/" + enc(id) + "/workflow", b),
    getPostmortem: (id) => get("/api/incidents/" + enc(id) + "/postmortem"),
    savePostmortem: (id, b) => post("/api/incidents/" + enc(id) + "/postmortem", b),

    listRunbooks: () => get("/api/runbooks"),
    createRunbook: (b) => post("/api/runbooks", b),
    runbookEffectiveness: () => get("/api/runbooks/effectiveness"),
    recordRunbookRun: (id, b) => post("/api/runbooks/" + enc(id) + "/runs", b),

    intelligenceOverview: () => get("/api/intelligence/overview"),

    listDependencies: () => get("/api/dependencies"),
    createDependency: (b) => post("/api/dependencies", b),
    deleteDependency: (id) => del("/api/dependencies/" + enc(id)),

    listApiKeys: () => get("/api/api-keys"),
    createApiKey: (b) => post("/api/api-keys", b),
    deleteApiKey: (id) => del("/api/api-keys/" + enc(id)),
    rotateApiKey: (id) => post("/api/api-keys/" + enc(id) + "/rotate"),

    logPreview: (b) => post("/api/tools/log-preview", b),

    listNotifications: () => get("/api/notifications"),
    markNotificationsRead: (b) => post("/api/notifications/read", b),

    listSavedViews: () => get("/api/saved-views"),
    createSavedView: (b) => post("/api/saved-views", b),
    deleteSavedView: (id) => del("/api/saved-views/" + enc(id)),

    // Export payloads are {filename,content} or {items}; the caller
    // turns either into a Blob download. No direct file URL is opened,
    // so the session cookie and CSRF rules stay in this client.
    exportIncidents: (format) => get("/api/export/incidents" + qs({ format })),
    exportAudit: (format) => get("/api/export/audit" + qs({ format: format || "csv" })),

    listAudit: () => get("/api/audit"),
    listSessions: () => get("/api/sessions"),
    deleteSession: (id) => del("/api/sessions/" + enc(id)),
    getOrgSettings: () => get("/api/org/settings"),
    saveOrgSettings: (b) => post("/api/org/settings", b),
    getOutbox: () => get("/api/outbox"),
    retryOutbox: () => post("/api/outbox/retry"),

    /* ---- ATHRIX SHIELD / SELF-HEAL / FUTUREGUARD naming layer ----
       Read-only status first; every write below is an explicit,
       human-approved action from a labelled button. No secret, key
       value or session token is ever requested or returned here. */
    shieldStatus: () => get("/api/shield/status"),
    selfHealStatus: () => get("/api/selfheal/status"),
    selfHealRecover: (b) => post("/api/selfheal/recover", b),
    futureGuard: () => get("/api/futureguard"),
    futureGuardAck: (b) => post("/api/futureguard/ack", b),
    futureGuardOutcome: (b) => post("/api/futureguard/outcome", b),
    commandCentre: () => get("/api/command-centre"),
    dependencyRiskMap: () => get("/api/dependencies/risk-map"),

    /* ---- ATHRIX Master Mission modules ----
       Same rules: explicit user action only, no polling, human
       approval for Autopilot, and simulated/predicted results are
       labelled by the caller. No secret is ever requested here. */
    sentinel: () => get("/api/sentinel"),
    sentinelCreateEvent: (b) => post("/api/sentinel/events", b),
    sentinelAck: (id) => post("/api/sentinel/events/" + enc(id) + "/ack"),
    digitalTwin: () => get("/api/digital-twin"),
    digitalTwinSimulate: (b) => post("/api/digital-twin/simulate", b),
    chaosPredictor: () => get("/api/chaos-predictor"),
    deploymentGuard: () => get("/api/deployment-guard"),
    deploymentGuardAssess: (b) => post("/api/deployment-guard/assess", b),
    teamBrain: (query) => get("/api/team-brain" + qs({ query })),
    teamBrainCreateNote: (b) => post("/api/team-brain/notes", b),
    rootcauseDna: () => get("/api/rootcause-dna"),
    costGuard: () => get("/api/cost-guard"),
    costGuardCreateObservation: (b) =>
      post("/api/cost-guard/observations", b),
    commander: () => get("/api/commander"),
    commanderCreateTask: (b) => post("/api/commander/tasks", b),
    commanderUpdateTask: (id, b) =>
      post("/api/commander/tasks/" + enc(id), b),
    knowledgeGraph: (query) => get("/api/knowledge-graph" + qs({ query })),
    qualityWatch: () => get("/api/quality-watch"),
    qualityWatchCreateCheck: (b) => post("/api/quality-watch/checks", b),
    autopilot: () => get("/api/autopilot"),
    autopilotCreateRun: (b) => post("/api/autopilot/runs", b),
    autopilotApprove: (id, b) =>
      post("/api/autopilot/runs/" + enc(id) + "/approve", b),
    autopilotCompleteStep: (id, b) =>
      post("/api/autopilot/runs/" + enc(id) + "/steps/complete", b),

    /* ---- ATHRIX Enterprise Expansion modules ----
       Trust, Governance, Shadow Mode, Disaster Shield, Game Day,
       Business Impact, Drift Watch, Intelligent Router, Connect,
       Incident Time Machine and Learning Score. Same rules: explicit
       user action only, no polling, simulated / estimate /
       not-connected states labelled by the caller, and no secret,
       key value or credential is ever requested or returned here. */
    trust: () => get("/api/trust"),
    trustCreateDecision: (b) => post("/api/trust/decisions", b),
    trustChallenge: (id, b) =>
      post("/api/trust/decisions/" + enc(id) + "/challenge", b),
    trustOutcome: (id, b) =>
      post("/api/trust/decisions/" + enc(id) + "/outcome", b),
    governance: () => get("/api/governance"),
    governanceCreatePolicy: (b) => post("/api/governance/policies", b),
    shadow: () => get("/api/shadow"),
    shadowCreateObservation: (b) => post("/api/shadow/observations", b),
    shadowEvaluate: (id, b) =>
      post("/api/shadow/observations/" + enc(id) + "/evaluate", b),
    disasterShield: () => get("/api/disaster-shield"),
    disasterShieldCreateBackup: (b) =>
      post("/api/disaster-shield/backups", b),
    disasterShieldRestoreTest: () =>
      post("/api/disaster-shield/restore-tests"),
    gameDay: () => get("/api/game-day"),
    gameDayCreateSession: (b) => post("/api/game-day/sessions", b),
    gameDayCompleteSession: (id, b) =>
      post("/api/game-day/sessions/" + enc(id) + "/complete", b),
    businessImpact: () => get("/api/business-impact"),
    businessImpactCreateProfile: (b) =>
      post("/api/business-impact/profiles", b),
    driftWatch: () => get("/api/drift-watch"),
    driftWatchCreateObservation: (b) =>
      post("/api/drift-watch/observations", b),
    intelligentRouter: () => get("/api/router"),
    routerRoute: (b) => post("/api/router/route", b),
    connect: () => get("/api/connect"),
    connectCreateIntegration: (b) =>
      post("/api/connect/integrations", b),
    connectDisconnect: (id) =>
      post("/api/connect/integrations/" + enc(id) + "/disconnect"),
    timeMachine: (id) => get("/api/time-machine/" + enc(id)),
    learningScore: () => get("/api/learning-score"),

    /* ---- ATHRIX Final Trust Upgrade modules ----
       Orchestrator, Memory Governance, Zero Trust (admin only; the
       caller shows a graceful restricted state on 403), Uncertainty,
       Global Intelligence (cross-company sharing disabled), Offline
       Resilience, Customer Trust Report and the one-click Autopilot
       demonstration (simulated steps, explicit controls only, no
       polling or auto-play). The trust-report PDF is a plain link in
       the page: the HttpOnly cookie session authenticates it in the
       browser, so no token or key is ever put in a URL. */
    orchestrator: () => get("/api/orchestrator"),
    orchestratorDemoRun: (b) => post("/api/orchestrator/demo-run", b),
    memoryGovernance: () => get("/api/memory-governance"),
    memoryGovernanceCorrection: (b) =>
      post("/api/memory-governance/corrections", b),
    zeroTrust: () => get("/api/zero-trust"),
    uncertainty: () => get("/api/uncertainty"),
    globalIntelligence: () => get("/api/global-intelligence"),
    globalIntelligenceImport: (b) =>
      post("/api/global-intelligence/imports", b),
    offlineResilience: () => get("/api/offline-resilience"),
    customerTrustReport: () => get("/api/customer-trust-report"),
    demoStart: () => post("/api/demo/start"),
    demoGet: (id) => get("/api/demo/" + enc(id)),
    demoControl: (id, b) => post("/api/demo/" + enc(id) + "/control", b),
  };
})();
