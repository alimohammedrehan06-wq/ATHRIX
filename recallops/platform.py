"""ATHRIX Master Mission platform logic (pure, testable).

Modules: SENTINEL, DIGITAL TWIN, CHAOS PREDICTOR, DEPLOYMENT GUARD,
TEAM BRAIN, ROOTCAUSE DNA, COST GUARD, COMMANDER, KNOWLEDGE GRAPH,
QUALITY WATCH and the AUTOPILOT orchestration plan.

Every function here is deterministic over records the caller supplies
(incidents, confirmed memories, dependencies, audit rows). Nothing here
calls the network, executes a production action, or invents telemetry:
where data is absent the result says so, and simulated inputs must be
labelled by the caller. Correlation is never presented as causation,
predictions are never presented as facts, and savings are estimates
only until measured.
"""
import re
from collections import Counter, defaultdict

RISK_LEVELS = ["Low", "Medium", "High", "Critical"]


def _risk(score):
    return RISK_LEVELS[min(3, max(0, int(score)))]


def _tokens(text):
    return set(re.findall(r"[a-z0-9]{3,}", (text or "").lower()))


def _svc(value):
    return (value or "").strip()


# ---------------------------------------------------------------- graph
def dependency_adjacency(deps):
    """service -> set(services it depends on); reverse = dependents."""
    depends, dependents = defaultdict(set), defaultdict(set)
    for d in deps or []:
        a, b = _svc(d.get("service")), _svc(d.get("depends_on"))
        if a and b and a != b:
            depends[a].add(b)
            dependents[b].add(a)
    return depends, dependents


def cascade(deps, service, max_depth=4):
    """Services potentially affected if `service` fails (BFS over
    dependents). Predicted from the map, not confirmed failures."""
    _, dependents = dependency_adjacency(deps)
    seen, frontier, levels = {}, [service], 0
    while frontier and levels < max_depth:
        nxt = []
        for node in frontier:
            for dep in sorted(dependents.get(node, ())):
                if dep not in seen and dep != service:
                    seen[dep] = levels + 1
                    nxt.append(dep)
        frontier, levels = nxt, levels + 1
    return [{"service": s, "depth": d} for s, d in
            sorted(seen.items(), key=lambda kv: (kv[1], kv[0]))]


def all_services(deps, incidents, memories):
    names = set()
    for d in deps or []:
        names.add(_svc(d.get("service")))
        names.add(_svc(d.get("depends_on")))
    for row in list(incidents or []) + list(memories or []):
        names.add(_svc(row.get("service")))
    return sorted(n for n in names if n)


# ------------------------------------------------------------- SENTINEL
_SECURITY_ACTIONS = {
    "login_failed": ("Repeated authentication failure", "Medium"),
    "suspicious_login": ("Suspicious login behaviour", "High"),
    "mfa_failed": ("MFA verification failure", "High"),
    "api_key_created": ("API key created", "Low"),
    "api_key_revoked": ("API key revoked", "Low"),
    "api_key_rotated": ("API key rotated", "Low"),
    "org_settings_changed": ("Security-sensitive setting changed", "High"),
    "session_revoked": ("Session revoked", "Low"),
    "password_changed": ("Password changed", "Medium"),
    "shield_flag": ("Possible credential exposure in content", "High"),
    "futureguard_outcome_false_alarm": ("Prediction outcome recorded", "Low"),
}


def sentinel_overview(audit_rows, sessions, shield_alerts=None):
    """Derive security events/alerts from the audit trail + sessions.
    Suspicious is never upgraded to confirmed breach without evidence."""
    events, counts = [], Counter()
    for row in audit_rows or []:
        action = row.get("action") or ""
        counts[action] += 1
        label, severity = _SECURITY_ACTIONS.get(
            action, (None, None))
        if label:
            events.append({
                "kind": action, "title": label, "severity": severity,
                "classification": "suspicious"
                if severity in ("High", "Medium") else "informational",
                "actor": row.get("actor_email") or row.get("actor_name"),
                "detail": row.get("detail") or "",
                "at": row.get("created_at"),
                "evidence": f"audit action '{action}'",
                "recommended_containment":
                    "Review the account, revoke suspicious sessions if "
                    "unrecognised, and confirm with the user before "
                    "treating this as a breach."})
    alerts = []
    failed = counts.get("login_failed", 0)
    if failed >= 3:
        alerts.append({
            "kind": "auth_failure_burst", "severity": "High",
            "classification": "suspicious",
            "title": f"{failed} failed login attempts recorded",
            "evidence": "audit login_failed count",
            "recommended_containment":
                "Check source IPs, enforce MFA, revoke unknown sessions."})
    for alert in shield_alerts or []:
        alerts.append({**alert, "source": "shield"})
    active = [s for s in sessions or [] if not s.get("revoked")]
    return {
        "module": "ATHRIX SENTINEL",
        "events": events[:100],
        "alerts": alerts,
        "summary": {"security_events": len(events),
                    "alerts": len(alerts),
                    "failed_logins": failed,
                    "active_sessions": len(active),
                    "confirmed_breaches": 0},
        "note": "Suspicious activity is labelled suspicious; ATHRIX "
                "does not claim a confirmed breach without evidence."}


# ---------------------------------------------------------- DIGITAL TWIN
FAILURE_TYPES = {
    "db_connection_exhaustion": "Database connection exhaustion",
    "service_down": "Service unavailable",
    "queue_backlog": "Queue backlog growth",
    "dependency_timeout": "Dependency timeout",
    "bad_deploy": "Bad deployment",
    "resource_exhaustion": "CPU/memory exhaustion",
}


def twin_model(deps, incidents, memories):
    depends, dependents = dependency_adjacency(deps)
    open_by = Counter(_svc(i.get("service")) for i in incidents or []
                      if i.get("status") != "resolved")
    hist_by = Counter(_svc(m.get("service")) for m in memories or [])
    nodes = []
    for name in all_services(deps, incidents, memories):
        nodes.append({
            "service": name,
            "depends_on": sorted(depends.get(name, ())),
            "dependents": sorted(dependents.get(name, ())),
            "open_incidents": open_by.get(name, 0),
            "historical_incidents": hist_by.get(name, 0),
            "health": "degraded" if open_by.get(name) else "healthy",
            "health_basis": "open incident records (telemetry is not "
                            "connected; this is record-derived)"})
    return {"module": "ATHRIX DIGITAL TWIN", "nodes": nodes,
            "edges": [{"from": _svc(d.get("service")),
                       "to": _svc(d.get("depends_on")),
                       "criticality": d.get("criticality") or "medium"}
                      for d in deps or []],
            "failure_types": FAILURE_TYPES,
            "isolation": "Simulation runs on this virtual model only; "
                         "it cannot modify production systems."}


def twin_simulate(deps, incidents, memories, service, failure_type):
    if failure_type not in FAILURE_TYPES:
        raise ValueError("unknown failure_type")
    affected = cascade(deps, service)
    history = [m for m in memories or []
               if _svc(m.get("service")) == service
               or _svc(m.get("service")) in {a["service"] for a in affected}]
    strategies = [
        {"strategy": "Fail over / restart the affected component",
         "risk": "May mask the root cause; temporary if the cause "
                 "is a leak (check failed-fix history first)."},
        {"strategy": "Shed load / enable queue backpressure",
         "risk": "Delays customer work; protects downstream services."},
        {"strategy": "Roll back the most recent change",
         "risk": "Only valid if a recent change correlates; verify "
                 "with Deployment Guard evidence."},
        {"strategy": "Scale the constrained resource",
         "risk": "Cost increase; does not fix leaks or bad queries."}]
    worked = [m for m in history
              if (m.get("outcome_state") == "verified_successful"
                  or m.get("outcome") == "worked")]
    failed = [m for m in history
              if (m.get("outcome_state") == "failed"
                  or m.get("outcome") in ("failed", "temporary"))]
    return {
        "module": "ATHRIX DIGITAL TWIN", "simulated": True,
        "service": service, "failure_type": failure_type,
        "failure_label": FAILURE_TYPES[failure_type],
        "before": {"service_health": "as recorded",
                   "affected": []},
        "after": {"service_health": "simulated failure",
                  "potentially_affected": affected},
        "cascade_depth": max([a["depth"] for a in affected], default=0),
        "historical_incidents": [
            {"memory_key": m.get("memory_key") or m.get("id"),
             "service": m.get("service"), "title": m.get("title"),
             "outcome": m.get("outcome_state") or m.get("outcome"),
             "simulated": bool(m.get("simulated"))}
            for m in history[:10]],
        "fixes_that_worked": [m.get("recommended_fix") or
                              m.get("fix_attempted") for m in worked[:5]],
        "fixes_that_failed_or_temporary": [
            m.get("fix_attempted") for m in failed[:5]],
        "recovery_strategies": strategies,
        "note": "Simulated on the virtual model; predicted cascade, "
                "not a confirmed production impact."}


# --------------------------------------------------------- CHAOS PREDICTOR
def chaos_scenarios(deps, incidents, memories, futureguard=None):
    scenarios = []
    hist = Counter(_svc(m.get("service")) for m in memories or [])
    failed_fix = Counter(_svc(m.get("service")) for m in memories or []
                          if m.get("outcome") in ("failed", "temporary"))
    for service in all_services(deps, incidents, memories):
        affected = cascade(deps, service)
        score = (1 if hist.get(service) else 0) \
            + (1 if failed_fix.get(service) else 0) \
            + (1 if len(affected) >= 2 else 0) \
            + (1 if hist.get(service, 0) >= 3 else 0)
        if score == 0 and not affected:
            continue
        scenarios.append({
            "scenario": f"{service} failure cascades to "
                        f"{len(affected)} dependent service(s)",
            "triggering_conditions": [
                f"{hist.get(service, 0)} historical incident(s) on "
                f"{service}",
                f"{failed_fix.get(service, 0)} failed/temporary fix(es) "
                "recorded"] if hist.get(service) else
                ["Dependency fan-out with no recorded history yet"],
            "affected_components": [a["service"] for a in affected],
            "risk_level": _risk(score),
            "historical_evidence": [
                {"memory_key": m.get("memory_key") or m.get("id"),
                 "title": m.get("title")}
                for m in (memories or [])
                if _svc(m.get("service")) == service][:5],
            "potential_business_impact":
                "Customer-facing degradation on dependent services "
                "(predicted, not measured).",
            "preventive_measures": [
                "Add timeouts/backpressure on dependency calls",
                "Verify the previously successful fix is still in place",
                "Prepare the runbook and on-call owner"],
            "suggested_simulation": {
                "service": service,
                "failure_type": "service_down",
                "where": "Digital Twin (isolated)"}})
    scenarios.sort(key=lambda s: -RISK_LEVELS.index(s["risk_level"]))
    return {"module": "ATHRIX CHAOS PREDICTOR",
            "scenarios": scenarios[:20],
            "note": "Scenarios are predictions from recorded history "
                    "and dependencies. No production chaos experiment "
                    "is executed; test in Digital Twin."}


# ------------------------------------------------------- DEPLOYMENT GUARD
_RISKY_PATTERNS = [
    (r"drop\s+table|alter\s+table|migration", "Database migration", 2),
    (r"password|secret|api[_-]?key|token", "Secret/credential change", 2),
    (r"auth|permission|role|session", "Auth/permission change", 2),
    (r"timeout|retry|pool|connection", "Timeout/pool change", 1),
    (r"config|\.env|settings", "Configuration change", 1),
    (r"delete|remove|deprecat", "Removal/deprecation", 1),
    (r"dependency|requirements|package\.json|upgrade",
     "Dependency change", 1),
]


def deployment_guard(diff_text, service, memories, deps):
    text = diff_text or ""
    warnings, score = [], 0
    for pattern, label, weight in _RISKY_PATTERNS:
        if re.search(pattern, text, re.I):
            warnings.append(label)
            score += weight
    lines = text.count("\n") + 1 if text else 0
    if lines > 500:
        warnings.append("Large change (>500 lines)")
        score += 1
    similar = []
    diff_tokens = _tokens(text)
    for m in memories or []:
        change = m.get("recent_change") or ""
        if change and _tokens(change) & diff_tokens:
            similar.append(m)
        elif service and _svc(m.get("service")) == service and change:
            similar.append(m)
    bad = [m for m in similar
           if m.get("outcome") in ("failed", "temporary")]
    if bad:
        score += 1
    affected = cascade(deps, service) if service else []
    return {
        "module": "ATHRIX DEPLOYMENT GUARD",
        "service": service or None,
        "risk_level": _risk(min(3, score)),
        "risk_score_basis": "transparent rule weights over the "
                            "submitted diff + recorded history; not a "
                            "probability",
        "warnings": warnings or ["No risky pattern matched the "
                                  "submitted text"],
        "dependency_impact": affected,
        "historical_similar_changes": [
            {"memory_key": m.get("memory_key") or m.get("id"),
             "change": m.get("recent_change"),
             "outcome": m.get("outcome_state") or m.get("outcome")}
            for m in similar[:8]],
        "pre_deployment_checks": [
            "Run the full test suite and record the result",
            "Verify database migration rollback on a copy",
            "Confirm secrets come from environment, never the diff",
            "Check dependency timeouts/backpressure",
            "Name the rollback owner and trigger"],
        "rollback_recommendation":
            "Keep the previous release deployable; roll back on "
            "error-rate or latency regression versus the pre-deploy "
            "baseline, then retain the verified outcome in Hindsight.",
        "integration": "Manual diff/paste workflow. Git/CI connectors "
                       "require authorised credentials and are not "
                       "connected; no connection is claimed."}


# ------------------------------------------------------------- TEAM BRAIN
def team_brain(incidents, memories, runbooks, notes, query=""):
    q = _tokens(query)
    def matches(text):
        return not q or bool(q & _tokens(text))
    knowledge = []
    for m in memories or []:
        blob = " ".join(str(m.get(k) or "") for k in
                        ("title", "service", "root_cause",
                         "recommended_fix"))
        if matches(blob):
            knowledge.append({
                "kind": "confirmed_outcome",
                "title": m.get("title"), "service": m.get("service"),
                "lesson": m.get("recommended_fix") or
                          m.get("fix_attempted"),
                "outcome": m.get("outcome_state") or m.get("outcome"),
                "memory_key": m.get("memory_key") or m.get("id"),
                "simulated": bool(m.get("simulated"))})
    for n in notes or []:
        if matches((n.get("title") or "") + " " + (n.get("body") or "")):
            knowledge.append({"kind": n.get("kind") or "decision",
                              "title": n.get("title"),
                              "lesson": n.get("body"),
                              "service": n.get("service")})
    open_inc = [i for i in incidents or [] if i.get("status") != "resolved"]
    owners = Counter(i.get("assignee_email") or "unassigned"
                     for i in open_inc)
    return {
        "module": "ATHRIX TEAM BRAIN",
        "knowledge": knowledge[:50],
        "runbooks": [{"id": r.get("id"), "title": r.get("title"),
                      "service": r.get("service")}
                     for r in runbooks or []],
        "ownership": [{"owner": o, "open_incidents": c}
                      for o, c in owners.most_common()],
        "handover_summary": {
            "open_incidents": len(open_inc),
            "unassigned": owners.get("unassigned", 0),
            "top_services": Counter(_svc(i.get("service"))
                                    for i in open_inc).most_common(5),
            "recent_lessons": [k["lesson"] for k in knowledge[:5]
                               if k.get("lesson")]},
        "prep_checklist": [
            "Read open incidents for your services",
            "Check FUTUREGUARD preparation items",
            "Confirm runbook owners are reachable",
            "Review the latest confirmed lessons above"],
        "privacy": "Organisation-scoped operational knowledge only; "
                   "no private employee details are exposed."}


# ---------------------------------------------------------- ROOTCAUSE DNA
def rootcause_dna(incidents, memories, deps):
    depends, _ = dependency_adjacency(deps)
    groups = defaultdict(list)
    for m in memories or []:
        cause = (m.get("root_cause") or "").strip().lower()
        if cause:
            groups[cause].append(m)
    # shared-dependency clusters across services with incidents
    svc_with = {_svc(i.get("service")) for i in incidents or []} | \
               {_svc(m.get("service")) for m in memories or []}
    shared = []
    dep_users = defaultdict(set)
    for svc, ds in depends.items():
        for d in ds:
            dep_users[d].add(svc)
    for dep, users in dep_users.items():
        hit = sorted(users & svc_with)
        if len(hit) >= 2:
            shared.append({"shared_dependency": dep, "services": hit})
    clusters = []
    for cause, rows in sorted(groups.items(),
                              key=lambda kv: -len(kv[1])):
        services = sorted({_svc(r.get("service")) for r in rows})
        clusters.append({
            "hypothesis": cause,
            "services": services,
            "related_incidents": [
                {"memory_key": r.get("memory_key") or r.get("id"),
                 "service": r.get("service"), "title": r.get("title"),
                 "outcome": r.get("outcome_state") or r.get("outcome")}
                for r in rows[:10]],
            "supporting_evidence": len(rows),
            "contradicting_evidence": [
                r.get("title") for r in rows
                if r.get("outcome") == "failed"][:5],
            "fixes_that_worked": [r.get("recommended_fix") for r in rows
                                  if r.get("outcome") == "worked"][:5],
            "fixes_that_failed": [r.get("fix_attempted") for r in rows
                                  if r.get("outcome") in
                                  ("failed", "temporary")][:5],
            "investigation_steps": [
                "Verify the shared dependency's health and recent changes",
                "Compare timestamps across services before concluding",
                "Test the hypothesis in Digital Twin"]})
    return {"module": "ATHRIX ROOTCAUSE DNA", "clusters": clusters[:20],
            "shared_dependency_clusters": shared,
            "note": "Correlation across incidents is a hypothesis, "
                    "not proven causation. Confirm with evidence and "
                    "Hindsight Reflect before acting."}


# -------------------------------------------------------------- COST GUARD
def simulated_cost_observations(services):
    """Deterministic, clearly-labelled simulation when no billing
    integration is authorised. Never presented as real spend."""
    out = []
    for i, svc in enumerate(services or ["core"]):
        base = 40 + (i * 17) % 90
        for day in range(7):
            out.append({"service": svc, "amount": round(
                base * (1 + 0.04 * day) + (18 if day == 5 else 0), 2),
                "currency": "USD", "source": "simulation",
                "simulated": True, "day_offset": day})
    return out


def cost_analysis(observations):
    rows = observations or []
    by_service = defaultdict(list)
    for r in rows:
        by_service[_svc(r.get("service")) or "unknown"].append(
            float(r.get("amount") or 0))
    services, alerts = [], []
    for svc, amounts in sorted(by_service.items()):
        total, avg = sum(amounts), sum(amounts) / len(amounts)
        latest = amounts[-1]
        trend = ("rising" if len(amounts) > 1 and latest > avg * 1.15
                 else "falling" if latest < avg * 0.85 else "stable")
        if trend == "rising":
            alerts.append({"service": svc, "kind": "cost_spike",
                           "detail": "Latest observation is >15% above "
                                     "the recorded average."})
        services.append({
            "service": svc, "total": round(total, 2),
            "average": round(avg, 2), "latest": latest,
            "trend": trend, "observations": len(amounts),
            "forecast_next_period": {
                "estimate": round(avg * len(amounts), 2),
                "uncertainty": "±25% band; forecast from recorded "
                               "observations only, not a guarantee"}})
    simulated = bool(rows) and all(r.get("simulated") for r in rows)
    return {"module": "ATHRIX COST GUARD", "services": services,
            "alerts": alerts, "simulated": simulated,
            "recommendations": [
                "Review idle/over-provisioned resources on rising "
                "services", "Tag incident-driven usage separately"],
            "note": ("SIMULATED billing data — no provider billing "
                     "integration is authorised/connected. Savings "
                     "are estimates until measured."
                     if simulated else
                     "Recorded observations; savings are estimates "
                     "until measured.")}


# -------------------------------------------------------------- COMMANDER
def commander_overview(incidents, tasks, futureguard=None,
                       security_alerts=None):
    open_inc = [i for i in incidents or [] if i.get("status") != "resolved"]
    by_sev = Counter((i.get("severity") or "unspecified").lower()
                     for i in open_inc)
    report_lines = [
        f"{len(open_inc)} open incident(s); "
        f"{by_sev.get('critical', 0)} critical, "
        f"{by_sev.get('high', 0)} high.",
        f"{len(tasks or [])} commander task(s) tracked; "
        f"{sum(1 for t in tasks or [] if t.get('status') != 'done')} "
        "still open."]
    if futureguard:
        report_lines.append(
            f"Top predicted risk: {futureguard[0].get('service')} "
            f"({futureguard[0].get('risk_level')}) — predicted, not "
            "confirmed.")
    return {"module": "ATHRIX COMMANDER",
            "open_incidents": len(open_inc),
            "by_severity": dict(by_sev),
            "incidents": [{"id": i.get("id"), "service": i.get("service"),
                           "title": i.get("title"),
                           "severity": i.get("severity"),
                           "owner": i.get("assignee_email"),
                           "workflow_stage": i.get("workflow_stage"),
                           "status": i.get("status")}
                          for i in open_inc[:25]],
            "tasks": tasks or [],
            "security_warnings": len(security_alerts or []),
            "management_summary": " ".join(report_lines),
            "status_report": "\n".join(report_lines)}


# --------------------------------------------------------- KNOWLEDGE GRAPH
def knowledge_graph(incidents, memories, deps, audit_rows=None,
                    predictions=None, query=""):
    nodes, edges, seen = [], [], set()
    def node(nid, kind, label):
        if nid not in seen:
            seen.add(nid)
            nodes.append({"id": nid, "kind": kind, "label": label})
    def edge(a, b, rel):
        edges.append({"from": a, "to": b, "relation": rel})
    for svc in all_services(deps, incidents, memories):
        node(f"service:{svc}", "service", svc)
    for d in deps or []:
        edge(f"service:{_svc(d.get('service'))}",
             f"service:{_svc(d.get('depends_on'))}", "depends_on")
    for i in incidents or []:
        nid = f"incident:{i.get('id')}"
        node(nid, "incident", i.get("title") or nid)
        if i.get("service"):
            edge(nid, f"service:{_svc(i.get('service'))}", "affected")
        if i.get("recent_change"):
            did = f"deployment:{i['recent_change'][:60]}"
            node(did, "deployment", i["recent_change"][:60])
            edge(did, nid, "preceded")
    for m in memories or []:
        mid = f"memory:{m.get('memory_key') or m.get('id')}"
        node(mid, "confirmed_outcome", m.get("title") or mid)
        if m.get("service"):
            edge(mid, f"service:{_svc(m.get('service'))}", "about")
        if m.get("root_cause"):
            cid = f"cause:{m['root_cause'][:60].lower()}"
            node(cid, "root_cause", m["root_cause"][:60])
            edge(mid, cid, "caused_by")
        fix = m.get("recommended_fix") or m.get("fix_attempted")
        if fix:
            fid = f"fix:{fix[:60].lower()}"
            node(fid, "fix", fix[:60])
            edge(mid, fid, "fix_" + (m.get("outcome") or "recorded"))
    for p in predictions or []:
        pid = f"prediction:{p.get('service')}"
        node(pid, "prediction", f"Predicted risk: {p.get('service')}")
        edge(pid, f"service:{_svc(p.get('service'))}", "predicts_risk_on")
    q = query.lower()
    if q:
        keep = {n["id"] for n in nodes if q in n["label"].lower()}
        keep |= {e["from"] for e in edges if e["to"] in keep}
        keep |= {e["to"] for e in edges if e["from"] in keep}
        nodes = [n for n in nodes if n["id"] in keep]
        edges = [e for e in edges
                 if e["from"] in keep and e["to"] in keep]
    return {"module": "ATHRIX KNOWLEDGE GRAPH", "nodes": nodes[:300],
            "edges": edges[:600],
            "counts": dict(Counter(n["kind"] for n in nodes)),
            "note": "SQLite-derived relationship graph; Hindsight "
                    "remains the memory/reasoning layer."}


# ------------------------------------------------------------ QUALITY WATCH
def quality_analysis(checks, incidents, memories):
    rows = checks or []
    by_name = defaultdict(list)
    for c in rows:
        by_name[c.get("name") or "check"].append(c)
    alerts, summaries = [], []
    for name, items in sorted(by_name.items()):
        fails = [i for i in items if i.get("status") == "fail"]
        summaries.append({"name": name, "checks": len(items),
                          "failures": len(fails),
                          "latest_status": items[-1].get("status"),
                          "latest_at": items[-1].get("created_at")})
        if len(fails) >= 2:
            alerts.append({"kind": "repeated_failure", "name": name,
                           "detail": f"{len(fails)} recorded failures."})
    # fixed-bug recurrence: open incident matching a verified memory
    recurrences = []
    for i in incidents or []:
        if i.get("status") == "resolved":
            continue
        itoks = _tokens((i.get("title") or "") + " " +
                        (i.get("symptoms") or i.get("description") or ""))
        for m in memories or []:
            if _svc(m.get("service")) != _svc(i.get("service")):
                continue
            mtoks = _tokens((m.get("title") or "") + " " +
                            (m.get("symptoms") or ""))
            if itoks and mtoks and len(itoks & mtoks) >= 3:
                recurrences.append({
                    "incident_id": i.get("id"), "service": i.get("service"),
                    "previous_memory": m.get("memory_key") or m.get("id"),
                    "previous_fix": m.get("recommended_fix") or
                                    m.get("fix_attempted"),
                    "previous_outcome": m.get("outcome_state") or
                                        m.get("outcome")})
                break
    return {"module": "ATHRIX QUALITY WATCH", "checks": summaries,
            "alerts": alerts, "recurrences": recurrences[:20],
            "note": "Recorded checks only; no external monitoring "
                    "integration is claimed."}


# --------------------------------------------------------------- AUTOPILOT
AUTOPILOT_LEVELS = ["observe", "recommend", "simulate",
                    "approved_execution", "emergency"]
AUTOPILOT_STAGES = [
    ("sentinel", "DETECT", "Sentinel scans security/operational signals"),
    ("recall", "REMEMBER", "Hindsight Recall of relevant past incidents"),
    ("rootcause_dna", "INVESTIGATE", "Rootcause DNA recurring-cause check"),
    ("knowledge_graph", "INVESTIGATE", "Knowledge Graph dependency mapping"),
    ("futureguard", "PREDICT", "FutureGuard downstream risk"),
    ("chaos_predictor", "PREDICT", "Chaos Predictor failure scenarios"),
    ("digital_twin", "SIMULATE", "Digital Twin isolated simulation"),
    ("deployment_guard", "PREPARE", "Deployment Guard recent-change check"),
    ("quality_watch", "PREPARE", "Quality Watch current-state verification"),
    ("commander", "APPROVE", "Commander coordination + human approval gate"),
    ("self_heal", "RECOVER", "Self-Heal allowlisted recovery only"),
    ("cost_guard", "RECOVER", "Cost Guard operational cost estimate"),
    ("verify", "VERIFY", "Verify the actual result"),
    ("retain", "LEARN", "Hindsight Retain of the confirmed outcome"),
]


def autopilot_plan(level, service=None):
    if level not in AUTOPILOT_LEVELS:
        raise ValueError("unknown autopilot level")
    executable = level in ("approved_execution", "emergency")
    steps = []
    for module, phase, desc in AUTOPILOT_STAGES:
        action = "analyse"
        if module == "self_heal":
            action = ("execute_allowlisted" if executable
                      else "recommend_only")
        if module == "retain":
            action = "retain_after_human_confirmation"
        steps.append({"module": module, "phase": phase,
                      "description": desc, "action": action,
                      "requires_human_approval":
                          module in ("commander", "self_heal", "retain"),
                      "service": service})
    return {"module": "ATHRIX AUTOPILOT", "level": level,
            "levels": AUTOPILOT_LEVELS, "steps": steps,
            "cycle": "DETECT → REMEMBER → INVESTIGATE → PREDICT → "
                     "SIMULATE → PREPARE → APPROVE → RECOVER → "
                     "VERIFY → LEARN",
            "safety": "No unrestricted autonomous execution. "
                      "High-impact actions require human approval; "
                      "emergency level runs only predefined, tested, "
                      "authorised policies."}
