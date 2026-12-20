"""Persistence for Enterprise Expansion modules (schema v7)."""
from __future__ import annotations

import json

from .safety import redact
from .stores import now_iso


class EnterpriseStore:
    def __init__(self, store):
        self.store = store

    def _user(self, token):
        with self.store._connect() as conn:
            return self.store._user(conn, token)

    def _org(self, token):
        return self._user(token)["organisation_id"]

    def _rows(self, sql, params):
        with self.store._connect() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    @staticmethod
    def _clean(value):
        """SEC-04: redact secrets from every stored string, recursively
        (evidence/evaluation JSON included), before persistence."""
        if isinstance(value, str):
            return redact(value)
        if isinstance(value, dict):
            return {k: EnterpriseStore._clean(v)
                    for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [EnterpriseStore._clean(v) for v in value]
        return value

    def _insert(self, sql, params):
        params = tuple(self._clean(v) for v in params)
        with self.store._connect() as conn:
            cur = conn.execute(sql, params)
            conn.commit()
            return cur.lastrowid

    # Trust
    def create_decision(self, user_id, recommendation, service, evidence):
        org, now = self._org(user_id), now_iso()
        recommendation, service = redact(recommendation or ''), redact(service or ''); evidence = self._clean(evidence)
        uid = self._user(user_id)["id"]
        did = self._insert(
            "INSERT INTO trust_decisions (organisation_id, recommendation,"
            " service, evidence_json, created_by, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (org, recommendation, service, json.dumps(evidence), uid,
             now, now))
        return self.get_decision(user_id, did)

    def get_decision(self, user_id, decision_id):
        rows = self._rows(
            "SELECT * FROM trust_decisions WHERE id=? AND organisation_id=?",
            (decision_id, self._org(user_id)))
        if not rows:
            raise LookupError("decision not found")
        row = rows[0]
        row["evidence"] = json.loads(row.pop("evidence_json") or "{}")
        return row

    def list_decisions(self, user_id):
        rows = self._rows(
            "SELECT * FROM trust_decisions WHERE organisation_id=?"
            " ORDER BY id DESC LIMIT 100", (self._org(user_id),))
        for row in rows:
            row["evidence"] = json.loads(row.pop("evidence_json") or "{}")
        return rows

    def challenge_decision(self, user_id, decision_id, note, revised):
        note, revised = redact(note or ''), redact(revised or '')
        self.get_decision(user_id, decision_id)
        status = "revised" if revised else "challenged"
        with self.store._connect() as conn:
            conn.execute(
                "UPDATE trust_decisions SET status=?, challenge_note=?,"
                " revised_recommendation=?, updated_at=? WHERE id=?",
                (status, note, revised, now_iso(), decision_id))
            conn.commit()
        return self.get_decision(user_id, decision_id)

    def decide_outcome(self, user_id, decision_id, outcome):
        outcome = redact(outcome or '')
        self.get_decision(user_id, decision_id)
        with self.store._connect() as conn:
            conn.execute(
                "UPDATE trust_decisions SET status='verified', outcome=?,"
                " updated_at=? WHERE id=?",
                (outcome, now_iso(), decision_id))
            conn.commit()
        return self.get_decision(user_id, decision_id)

    # Disaster Shield
    def record_backup(self, user_id, location, size, integrity, encrypted):
        location, integrity = redact(location or ''), redact(integrity or '')
        bid = self._insert(
            "INSERT INTO backup_records (organisation_id, location,"
            " size_bytes, integrity, encrypted, created_at)"
            " VALUES (?,?,?,?,?,?)",
            (self._org(user_id), location, size, integrity,
             1 if encrypted else 0, now_iso()))
        return {"id": bid}

    def list_backups(self, user_id):
        return self._rows(
            "SELECT * FROM backup_records WHERE organisation_id=?"
            " ORDER BY id DESC LIMIT 50", (self._org(user_id),))

    def record_restore_test(self, user_id, result, integrity, duration_ms,
                            detail):
        detail = redact(detail or '')
        rid = self._insert(
            "INSERT INTO restore_tests (organisation_id, result, integrity,"
            " duration_ms, detail, created_at) VALUES (?,?,?,?,?,?)",
            (self._org(user_id), result, integrity, duration_ms, detail,
             now_iso()))
        return {"id": rid, "result": result, "integrity": integrity,
                "duration_ms": duration_ms}

    def list_restore_tests(self, user_id):
        return self._rows(
            "SELECT * FROM restore_tests WHERE organisation_id=?"
            " ORDER BY id DESC LIMIT 50", (self._org(user_id),))

    # Game Day
    def create_gameday(self, user_id, scenario, service):
        now = now_iso()
        scenario, service = redact(scenario or ''), redact(service or '')
        gid = self._insert(
            "INSERT INTO gameday_sessions (organisation_id, scenario,"
            " service, created_by, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?)",
            (self._org(user_id), scenario, service, self._user(user_id)["id"], now, now))
        return {"id": gid, "scenario": scenario, "service": service,
                "status": "active"}

    def complete_gameday(self, user_id, session_id, evaluation):
        evaluation = self._clean(evaluation)
        rows = self._rows(
            "SELECT id FROM gameday_sessions WHERE id=? AND organisation_id=?",
            (session_id, self._org(user_id)))
        if not rows:
            raise LookupError("session not found")
        with self.store._connect() as conn:
            conn.execute(
                "UPDATE gameday_sessions SET status='completed',"
                " evaluation_json=?, score=?, updated_at=? WHERE id=?",
                (json.dumps(evaluation), evaluation.get("score"),
                 now_iso(), session_id))
            conn.commit()
        return {"id": session_id, "status": "completed",
                "evaluation": evaluation}

    def list_gameday(self, user_id):
        rows = self._rows(
            "SELECT * FROM gameday_sessions WHERE organisation_id=?"
            " ORDER BY id DESC LIMIT 50", (self._org(user_id),))
        for row in rows:
            row["evaluation"] = json.loads(row.pop("evaluation_json") or "{}")
        return rows

    # Business / Drift / Governance / Router / Connect / Shadow
    def upsert_business_profile(self, user_id, service, function, hourly,
                                currency):
        service, function, currency = (redact(service or ''),
                                       redact(function or ''),
                                       redact(currency or ''))
        with self.store._connect() as conn:
            conn.execute(
                "INSERT INTO business_profiles (organisation_id, service,"
                " business_function, hourly_value_estimate, currency)"
                " VALUES (?,?,?,?,?) ON CONFLICT(organisation_id, service)"
                " DO UPDATE SET business_function=excluded.business_function,"
                " hourly_value_estimate=excluded.hourly_value_estimate,"
                " currency=excluded.currency",
                (self._org(user_id), service, function, hourly, currency))
            conn.commit()
        return {"service": service, "business_function": function,
                "hourly_value_estimate": hourly, "currency": currency}

    def list_business_profiles(self, user_id):
        return self._rows(
            "SELECT * FROM business_profiles WHERE organisation_id=?",
            (self._org(user_id),))

    def record_drift(self, user_id, component, expected, observed):
        component, expected, observed = redact(component or ''), redact(expected or ''), redact(observed or '')
        did = self._insert(
            "INSERT INTO drift_observations (organisation_id, component,"
            " expected, observed, created_at) VALUES (?,?,?,?,?)",
            (self._org(user_id), component, expected, observed, now_iso()))
        return {"id": did, "component": component, "expected": expected,
                "observed": observed}

    def list_drift(self, user_id):
        return self._rows(
            "SELECT * FROM drift_observations WHERE organisation_id=?"
            " ORDER BY id DESC LIMIT 100", (self._org(user_id),))

    def upsert_policy(self, user_id, action, required_role, approvals):
        action, required_role = redact(action or ''), redact(required_role or '')
        self.store._require_role(self._user(user_id), ("owner", "admin"))
        with self.store._connect() as conn:
            conn.execute(
                "INSERT INTO governance_policies (organisation_id, action,"
                " required_role, approvals_required) VALUES (?,?,?,?)"
                " ON CONFLICT(organisation_id, action) DO UPDATE SET"
                " required_role=excluded.required_role,"
                " approvals_required=excluded.approvals_required",
                (self._org(user_id), action, required_role, approvals))
            conn.commit()
        return {"action": action, "required_role": required_role,
                "approvals_required": approvals}

    def list_policies(self, user_id):
        return self._rows(
            "SELECT * FROM governance_policies WHERE organisation_id=?",
            (self._org(user_id),))

    def record_router_decision(self, user_id, task_type, decision,
                               sensitivity):
        task_type, sensitivity = redact(task_type or ''), redact(sensitivity or ''); decision = self._clean(decision)
        rid = self._insert(
            "INSERT INTO router_decisions (organisation_id, task_type,"
            " provider, model, reason, fallback_used, sensitivity,"
            " created_at) VALUES (?,?,?,?,?,?,?,?)",
            (self._org(user_id), task_type, decision["provider"],
             decision["model"], decision["reason"],
             1 if decision["fallback_used"] else 0, sensitivity, now_iso()))
        return {"id": rid, **decision}

    def list_router_decisions(self, user_id):
        return self._rows(
            "SELECT * FROM router_decisions WHERE organisation_id=?"
            " ORDER BY id DESC LIMIT 50", (self._org(user_id),))

    def register_integration(self, user_id, provider, kind):
        now = now_iso()
        provider, kind = redact(provider or ''), redact(kind or '')
        iid = self._insert(
            "INSERT INTO integrations (organisation_id, provider, kind,"
            " status, detail, created_at, updated_at) VALUES (?,?,?,"
            " 'not_connected', ?, ?, ?)",
            (self._org(user_id), provider, kind,
             "Registered adapter only. No connection is claimed until a "
             "real authorised test succeeds.", now, now))
        return {"id": iid, "provider": provider, "kind": kind,
                "status": "not_connected"}

    def list_integrations(self, user_id):
        return self._rows(
            "SELECT * FROM integrations WHERE organisation_id=?"
            " ORDER BY id DESC LIMIT 50", (self._org(user_id),))

    def disconnect_integration(self, user_id, integration_id):
        rows = self._rows(
            "SELECT id FROM integrations WHERE id=? AND organisation_id=?",
            (integration_id, self._org(user_id)))
        if not rows:
            raise LookupError("integration not found")
        with self.store._connect() as conn:
            conn.execute(
                "UPDATE integrations SET status='disconnected',"
                " updated_at=? WHERE id=?", (now_iso(), integration_id))
            conn.commit()
        return {"id": integration_id, "status": "disconnected"}

    def create_shadow(self, user_id, service, recommendation, risk):
        now = now_iso()
        service, recommendation, risk = redact(service or ''), redact(recommendation or ''), redact(risk or '')
        sid = self._insert(
            "INSERT INTO shadow_observations (organisation_id, service,"
            " recommendation, risk_level, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?)",
            (self._org(user_id), service, recommendation, risk, now, now))
        return {"id": sid, "service": service,
                "recommendation": recommendation, "evaluation": "pending",
                "production_execution": "disabled in Shadow Mode"}

    def evaluate_shadow(self, user_id, shadow_id, evaluation, note):
        note = redact(note or '')
        rows = self._rows(
            "SELECT id FROM shadow_observations WHERE id=?"
            " AND organisation_id=?", (shadow_id, self._org(user_id)))
        if not rows:
            raise LookupError("observation not found")
        with self.store._connect() as conn:
            conn.execute(
                "UPDATE shadow_observations SET evaluation=?,"
                " outcome_note=?, updated_at=? WHERE id=?",
                (evaluation, note, now_iso(), shadow_id))
            conn.commit()
        return {"id": shadow_id, "evaluation": evaluation}

    def list_shadow(self, user_id):
        return self._rows(
            "SELECT * FROM shadow_observations WHERE organisation_id=?"
            " ORDER BY id DESC LIMIT 100", (self._org(user_id),))
