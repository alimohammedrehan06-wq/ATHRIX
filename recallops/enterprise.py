"""ATHRIX Enterprise Expansion logic: Trust, Disaster Shield, Game Day,
Business Impact, Drift Watch, Governance, Intelligent Router, Connect,
Incident Time Machine, Learning Score, Shadow Mode.

Deterministic, evidence-labelled. Estimates are never confirmed
losses; simulated never production; no invented citations/metrics.
"""
from __future__ import annotations

from collections import Counter


def trust_evidence(recommendation, service, memories):
    related = [m for m in memories
               if service and (m.get("service") or "").lower() == service.lower()]
    supporting = [m for m in related if m.get("outcome") in ("confirmed","worked") or m.get("outcome_state") == "verified_successful"]
    contradicting = [m for m in related
                     if m.get("outcome") in ("failed", "temporary")
                     or m.get("outcome_state") in ("failed", "temporary")]
    missing = []
    if not related:
        missing.append("No stored incident history for this service.")
    if not supporting:
        missing.append("No confirmed successful fix on record.")
    confidence = ("high" if len(supporting) >= 2 and not contradicting
                  else "medium" if supporting else "low")
    return {
        "recommendation": recommendation, "service": service,
        "why": ("Based on %d confirmed fix(es) and %d failed/temporary "
                "fix(es) for %s." % (len(supporting), len(contradicting),
                                     service or "the service")),
        # Stored memories carry their incident key as "id" (INC-...) and,
        # for live outcomes, the numeric source_incident_id. There is no
        # "incident_id" field on a memory; citing it produced [null, ...]
        # while verification claimed citations exist (final-demo bug fix).
        "supporting_incident_ids": [
            m.get("source_incident_id") or m.get("id") for m in supporting
            if m.get("source_incident_id") or m.get("id")],
        "contradicting_incident_ids": [
            m.get("source_incident_id") or m.get("id")
            for m in contradicting
            if m.get("source_incident_id") or m.get("id")],
        "missing_information": missing,
        "confidence": confidence,
        "uncertainty": ("Confidence reflects stored evidence volume only; "
                        "it is not a probability of success."),
        "risks": (["A previously failed/temporary fix pattern exists for "
                   "this service."] if contradicting else []),
        "verification": {
            "cited_incidents_exist": bool(supporting or contradicting),
            "contradicts_failed_fix": bool(contradicting),
            "independently_verifiable": True,
            "note": "Citations are stored incident IDs; none are invented.",
        },
    }


def gameday_scenario(kind, service, memories):
    related = [m for m in memories
               if service and (m.get("service") or "").lower() == service.lower()]
    failed = [m for m in related if m.get("outcome") in ("failed","temporary") or m.get("outcome_state") in ("failed","temporary")]
    return {
        "simulated": True,
        "scenario": "%s failure affecting %s (training simulation)"
                    % (kind.replace("_", " "), service or "a service"),
        "kind": kind, "service": service,
        "based_on_historical_incidents": len(related),
        "known_failed_fixes_to_avoid": [m.get("fix_applied") for m in failed][:5],
        "evaluation_criteria": [
            "time to identify", "diagnosis correctness", "evidence quality",
            "recovery quality", "avoided known failed fixes",
            "safety checks", "escalation decision"],
        "note": "Isolated training simulation; no production system is touched.",
    }


def evaluate_gameday(answers):
    criteria = ["identified_quickly", "diagnosis_correct", "evidence_cited",
                "recovery_safe", "avoided_failed_fix", "safety_checks",
                "escalated_appropriately"]
    met = [c for c in criteria if answers.get(c)]
    return {"criteria_met": met,
            "criteria_missed": [c for c in criteria if c not in met],
            "score": round(len(met) / len(criteria), 3) if criteria else 0}


def business_impact(incidents, profiles, dependencies):
    by_service = {p["service"]: p for p in profiles}
    rows = []
    for inc in incidents:
        if inc.get("status") in ("resolved", "closed"):
            continue
        profile = by_service.get(inc.get("service") or "", {})
        dependents = [d["service"] for d in dependencies
                      if d.get("depends_on") == inc.get("service")]
        rows.append({
            "incident_id": inc.get("id"), "service": inc.get("service"),
            "severity": inc.get("severity"),
            "business_function": profile.get("business_function")
            or "Not mapped — add a business profile",
            "estimated_hourly_impact": profile.get("hourly_value_estimate"),
            "currency": profile.get("currency", "USD"),
            "impact_type": "estimate" if profile else "unmeasured",
            "dependent_services": dependents,
            "priority": inc.get("priority") or inc.get("severity"),
            "note": "Estimated impact only; never a confirmed loss.",
        })
    return {"open_incident_impacts": rows, "profiles": profiles,
            "note": "Manager view: technical severity beside business "
                    "function. Estimates stay estimates until measured; never a confirmed loss."}


def drift_assessment(observation, memories):
    drifted = (observation.get("expected") or "") != (observation.get("observed") or "")
    related = [m for m in memories
               if observation.get("component", "").lower()
               in ((m.get("service") or "").lower()
                   + " " + (m.get("recent_change") or "").lower())]
    return {
        **observation, "drifted": drifted,
        "risk_level": "High" if drifted and related else
                      "Medium" if drifted else "Low",
        "related_historical_incidents": len(related),
        "proposed_correction": ("Review the change, then approve a "
                                "corrective change with validation and "
                                "rollback steps." if drifted else
                                "No drift; no correction proposed."),
        "note": "Production configuration is never overwritten without "
                "human approval.",
    }


TASK_ROUTES = {
    "summarise": ("local", "deterministic summary is sufficient"),
    "log_classification": ("local-ml", "pattern ML classifier"),
    "root_cause": ("llm", "reasoning-heavy; LLM if configured"),
    "prediction": ("local", "evidence-based FutureGuard rules"),
    "postmortem": ("llm", "drafting; LLM if configured, human approves"),
    "diagnosis": ("llm", "reasoning-heavy; LLM if configured"),
    "assist": ("llm", "general assistance; LLM if configured"),
}


def route_task(task_type, sensitivity, llm_configured, provider="groq"):
    preferred, reason = TASK_ROUTES.get(task_type, ("local", "default local"))
    if sensitivity in ("restricted", "secret"):
        return {"provider": "local", "model": "athrix-local",
                "reason": "Restricted sensitivity: never leaves ATHRIX.",
                "fallback_used": preferred != "local",
                "fallback_chain": ["local"]}
    if preferred == "llm" and not llm_configured:
        return {"provider": "local", "model": "athrix-local",
                "reason": "No LLM provider configured; bounded local "
                          "fallback preserves context. " + reason,
                "fallback_used": True, "fallback_chain": ["llm", "local"]}
    if preferred == "llm":
        return {"provider": provider, "model": "configured-model",
                "reason": reason, "fallback_used": False,
                "fallback_chain": [provider, "local"]}
    return {"provider": preferred, "model": "athrix-local",
            "reason": reason, "fallback_used": False,
            "fallback_chain": [preferred, "local"]}


def learning_score(incidents, predictions, gameday_scores, shadow):
    resolved = [i for i in incidents if i.get("status") in ("resolved", "closed")]
    failed_fixes = sum(1 for i in incidents
                       if i.get("outcome") in ("failed", "temporary")
                       or i.get("outcome_state") in ("failed", "temporary"))
    decided = [p for p in predictions
               if p.get("status") in ("confirmed", "disproved")]
    precision = (sum(1 for p in decided if p["status"] == "confirmed")
                 / len(decided)) if decided else None
    evaluated_shadow = [s for s in shadow if s.get("evaluation") != "pending"]
    shadow_accuracy = (sum(1 for s in evaluated_shadow
                           if s["evaluation"] == "correct")
                       / len(evaluated_shadow)) if evaluated_shadow else None
    services = Counter(i.get("service") for i in incidents if i.get("service"))
    recurring = {s: c for s, c in services.items() if c >= 3}
    return {
        "sample_sizes": {"incidents": len(incidents),
                         "resolved": len(resolved),
                         "decided_predictions": len(decided),
                         "gameday_sessions_scored": len(gameday_scores),
                         "shadow_evaluated": len(evaluated_shadow)},
        "repeated_failed_or_temporary_fixes": failed_fixes,
        "prediction_precision_on_decided": precision,
        "shadow_accuracy_on_evaluated": shadow_accuracy,
        "gameday_average_score": (round(sum(gameday_scores)
                                        / len(gameday_scores), 3)
                                  if gameday_scores else None),
        "recurring_services": recurring,
        "limitations": [
            "Metrics use stored records only, with sample sizes shown.",
            "No improvement is attributed to ATHRIX without a controlled "
            "Memory On vs Off comparison.",
            "Recall/false-negative rate needs labelled missed incidents."],
        "note": "No fabricated metrics: absent data shows as null.",
    }
