"use strict";
/* PROJECT-K central API client — the ONLY place network requests are made.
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
        "Could not reach the PROJECT-K backend (offline or server down). Your entered data is still on this page.",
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
    // Paginated /api/incidents and /api/memories are API-only (documented
    // in docs/API_CONTRACT.md); the UI uses the consolidated bootstrap.
  };
})();
