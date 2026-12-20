"""Persistence for Master Mission modules (schema v6 tables).

Wraps SQLiteStore, reusing its session/tenant checks. Every query is
organisation-scoped; another organisation's row is simply absent.
"""
import json

from .safety import redact
from .stores import StoreError, now_iso


class PlatformStore:
    def __init__(self, store):
        self.store = store

    def _user(self, conn, token):
        return self.store._user(conn, token)

    # generic helpers -------------------------------------------------
    def _rows(self, token, table, limit=200):
        with self.store._connect() as conn:
            user = self._user(conn, token)
            rows = conn.execute(
                f"SELECT * FROM {table} WHERE organisation_id=? "
                "ORDER BY id DESC LIMIT ?",
                (user["organisation_id"], limit)).fetchall()
            return user, [dict(r) for r in rows]

    def _insert(self, token, table, fields):
        with self.store._connect(write=True) as conn:
            user = self._user(conn, token)
            cols = ["organisation_id"] + list(fields)
            vals = [user["organisation_id"]] + list(fields.values())
            cur = conn.execute(
                f"INSERT INTO {table} ({','.join(cols)}) "
                f"VALUES ({','.join('?' * len(cols))})", vals)
            row = dict(conn.execute(
                f"SELECT * FROM {table} WHERE id=?",
                (cur.lastrowid,)).fetchone())
            return user, row

    # SENTINEL --------------------------------------------------------
    def record_security_event(self, token, kind, severity, title, detail):
        _, row = self._insert(token, "security_events", {
            "kind": kind, "severity": severity, "title": title,
            "detail": detail, "created_at": now_iso()})
        return row

    def list_security_events(self, token):
        return self._rows(token, "security_events")[1]

    def ack_security_event(self, token, event_id):
        with self.store._connect(write=True) as conn:
            user = self._user(conn, token)
            cur = conn.execute(
                "UPDATE security_events SET status='acknowledged' "
                "WHERE id=? AND organisation_id=?",
                (event_id, user["organisation_id"]))
            if not cur.rowcount:
                raise StoreError("Security event not found.", status=404)
            return {"id": event_id, "status": "acknowledged"}

    # FUTUREGUARD predictions -----------------------------------------
    def upsert_prediction(self, token, service, risk_level, signals,
                          preventive_action):
        now = now_iso()
        with self.store._connect(write=True) as conn:
            user = self._user(conn, token)
            conn.execute(
                "INSERT INTO predictions (organisation_id, service, "
                "risk_level, status, signals_json, preventive_action, "
                "created_at, updated_at) VALUES (?,?,?,'open',?,?,?,?) "
                "ON CONFLICT(organisation_id, service) DO UPDATE SET "
                "risk_level=excluded.risk_level, "
                "signals_json=excluded.signals_json, "
                "preventive_action=excluded.preventive_action, "
                "updated_at=excluded.updated_at",
                (user["organisation_id"], service, risk_level,
                 json.dumps(signals), preventive_action, now, now))
            return dict(conn.execute(
                "SELECT * FROM predictions WHERE organisation_id=? "
                "AND service=?",
                (user["organisation_id"], service)).fetchone())

    def set_prediction_status(self, token, service, status, note=""):
        with self.store._connect(write=True) as conn:
            user = self._user(conn, token)
            cur = conn.execute(
                "UPDATE predictions SET status=?, outcome_note=?, "
                "updated_at=? WHERE organisation_id=? AND service=?",
                (status, note, now_iso(), user["organisation_id"],
                 service))
            if not cur.rowcount:
                raise StoreError("Prediction not found for service.",
                                 status=404)
            return dict(conn.execute(
                "SELECT * FROM predictions WHERE organisation_id=? "
                "AND service=?",
                (user["organisation_id"], service)).fetchone())

    def list_predictions(self, token):
        rows = self._rows(token, "predictions")[1]
        for r in rows:
            r["signals"] = json.loads(r.pop("signals_json") or "[]")
        return rows

    def prediction_metrics(self, token):
        rows = self.list_predictions(token)
        confirmed = sum(1 for r in rows if r["status"] == "confirmed")
        disproved = sum(1 for r in rows if r["status"] == "disproved")
        decided = confirmed + disproved
        return {"total": len(rows), "confirmed": confirmed,
                "disproved": disproved,
                "precision_on_decided": (round(confirmed / decided, 4)
                                         if decided else None),
                "note": "Precision over engineer-decided predictions "
                        "only; recall/FN need labelled incident "
                        "outcomes and are not fabricated."}

    # DIGITAL TWIN / DEPLOYMENT GUARD ---------------------------------
    def save_twin_scenario(self, token, service, failure_type, result):
        with self.store._connect(write=True) as conn:
            user = self._user(conn, token)
            cur = conn.execute(
                "INSERT INTO twin_scenarios (organisation_id, service, "
                "failure_type, result_json, created_by, created_at) "
                "VALUES (?,?,?,?,?,?)",
                (user["organisation_id"], service, failure_type,
                 json.dumps(result), user["id"], now_iso()))
            return {"id": cur.lastrowid, "service": service,
                    "failure_type": failure_type, "simulated": True}

    def list_twin_scenarios(self, token):
        rows = self._rows(token, "twin_scenarios")[1]
        for r in rows:
            r["result"] = json.loads(r.pop("result_json") or "{}")
        return rows

    def save_deployment_assessment(self, token, service, risk_level,
                                   warnings, excerpt):
        with self.store._connect(write=True) as conn:
            user = self._user(conn, token)
            cur = conn.execute(
                "INSERT INTO deployment_assessments (organisation_id, "
                "service, risk_level, warnings_json, diff_excerpt, "
                "created_by, created_at) VALUES (?,?,?,?,?,?,?)",
                (user["organisation_id"], service, risk_level,
                 json.dumps(warnings), excerpt[:2000], user["id"],
                 now_iso()))
            return {"id": cur.lastrowid, "risk_level": risk_level}

    def list_deployment_assessments(self, token):
        rows = self._rows(token, "deployment_assessments")[1]
        for r in rows:
            r["warnings"] = json.loads(r.pop("warnings_json") or "[]")
        return rows

    # QUALITY / COST ----------------------------------------------------
    def record_quality_check(self, token, name, status, detail, service):
        _, row = self._insert(token, "quality_checks", {
            "name": name, "status": status, "detail": detail,
            "service": service, "created_at": now_iso()})
        return row

    def list_quality_checks(self, token):
        return self._rows(token, "quality_checks", 500)[1]

    def record_cost(self, token, service, amount, currency="USD",
                    source="manual", simulated=False):
        _, row = self._insert(token, "cost_observations", {
            "service": service, "amount": amount, "currency": currency,
            "source": source, "simulated": 1 if simulated else 0,
            "created_at": now_iso()})
        row["simulated"] = bool(row["simulated"])
        return row

    def list_costs(self, token):
        rows = self._rows(token, "cost_observations", 1000)[1]
        for r in rows:
            r["simulated"] = bool(r["simulated"])
        return rows

    # TEAM BRAIN / COMMANDER --------------------------------------------
    def create_task(self, token, title, incident_id, assignee_email):
        now = now_iso()
        with self.store._connect(write=True) as conn:
            user = self._user(conn, token)
            if incident_id is not None:
                self.store._incident(conn, user["organisation_id"],
                                     incident_id)
            cur = conn.execute(
                "INSERT INTO team_tasks (organisation_id, title, "
                "incident_id, assignee_email, created_by, created_at, "
                "updated_at) VALUES (?,?,?,?,?,?,?)",
                (user["organisation_id"], title, incident_id,
                 assignee_email, user["id"], now, now))
            return dict(conn.execute(
                "SELECT * FROM team_tasks WHERE id=?",
                (cur.lastrowid,)).fetchone())

    def list_tasks(self, token):
        return self._rows(token, "team_tasks")[1]

    def update_task(self, token, task_id, status):
        with self.store._connect(write=True) as conn:
            user = self._user(conn, token)
            cur = conn.execute(
                "UPDATE team_tasks SET status=?, updated_at=? "
                "WHERE id=? AND organisation_id=?",
                (status, now_iso(), task_id, user["organisation_id"]))
            if not cur.rowcount:
                raise StoreError("Task not found.", status=404)
            return dict(conn.execute(
                "SELECT * FROM team_tasks WHERE id=?",
                (task_id,)).fetchone())

    def create_note(self, token, kind, title, body, service):
        with self.store._connect(write=True) as conn:
            user = self._user(conn, token)
            cur = conn.execute(
                "INSERT INTO team_notes (organisation_id, kind, title, "
                "body, service, created_by, created_by_name, "
                "created_at) VALUES (?,?,?,?,?,?,?,?)",
                (user["organisation_id"], kind, title, body, service,
                 user["id"], user.get("name"), now_iso()))
            return dict(conn.execute(
                "SELECT * FROM team_notes WHERE id=?",
                (cur.lastrowid,)).fetchone())

    def list_notes(self, token):
        return self._rows(token, "team_notes")[1]

    # AUTOPILOT ----------------------------------------------------------
    def create_autopilot_run(self, token, level, service, steps):
        now = now_iso()
        with self.store._connect(write=True) as conn:
            user = self._user(conn, token)
            cur = conn.execute(
                "INSERT INTO autopilot_runs (organisation_id, level, "
                "service, actor_email, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?)",
                (user["organisation_id"], level, service,
                 user.get("email"), now, now))
            run_id = cur.lastrowid
            for step in steps:
                conn.execute(
                    "INSERT INTO autopilot_steps (run_id, "
                    "organisation_id, module, phase, action, evidence, "
                    "rollback, created_at) VALUES (?,?,?,?,?,?,?,?)",
                    (run_id, user["organisation_id"], step["module"],
                     step["phase"], step["action"],
                     step.get("evidence", ""),
                     "No production change made by this step; "
                     "allowlisted recovery is reversible via "
                     "SELF-HEAL controls.", now))
            return self._run(conn, user, run_id)

    def _run(self, conn, user, run_id):
        run = conn.execute(
            "SELECT * FROM autopilot_runs WHERE id=? AND "
            "organisation_id=?", (run_id, user["organisation_id"])
        ).fetchone()
        if not run:
            raise StoreError("Autopilot run not found.", status=404)
        steps = [dict(r) for r in conn.execute(
            "SELECT * FROM autopilot_steps WHERE run_id=? ORDER BY id",
            (run_id,)).fetchall()]
        return {**dict(run), "steps": steps}

    def get_autopilot_run(self, token, run_id):
        with self.store._connect() as conn:
            return self._run(conn, self._user(conn, token), run_id)

    def list_autopilot_runs(self, token):
        return self._rows(token, "autopilot_runs", 50)[1]

    def approve_autopilot_run(self, token, run_id, approved):
        with self.store._connect(write=True) as conn:
            user = self._user(conn, token)
            self.store._require_role(user, ("owner", "admin", "lead",
                                            "engineering_lead"))
            run = self._run(conn, user, run_id)
            status = "approved" if approved else "rejected"
            conn.execute(
                "UPDATE autopilot_runs SET status=?, updated_at=? "
                "WHERE id=?", (status, now_iso(), run_id))
            conn.execute(
                "UPDATE autopilot_steps SET status=? WHERE run_id=? "
                "AND module='commander'",
                ("verified" if approved else "rejected", run_id))
            return self._run(conn, user, run_id)

    def complete_autopilot_step(self, token, run_id, module, evidence,
                                verification):
        with self.store._connect(write=True) as conn:
            user = self._user(conn, token)
            run = self._run(conn, user, run_id)
            if run["status"] == "rejected":
                raise StoreError("Run was rejected; steps cannot "
                                 "complete.", status=409)
            if run["status"] != "approved":
                # SEC-03: no step (analysis or execution) may be marked
                # complete before owner/admin/lead approval, so a
                # completed run always implies an approved run.
                raise StoreError(
                    "Autopilot run must be approved before steps can "
                    "complete.", status=409)
            cur = conn.execute(
                "UPDATE autopilot_steps SET status='verified', "
                "evidence=?, verification=? WHERE run_id=? AND "
                "module=? AND organisation_id=?",
                (redact(evidence or ""), redact(verification or ""), run_id, module,
                 user["organisation_id"]))
            if not cur.rowcount:
                raise StoreError("Step not found.", status=404)
            remaining = conn.execute(
                "SELECT COUNT(*) FROM autopilot_steps WHERE run_id=? "
                "AND status!='verified'", (run_id,)).fetchone()[0]
            if not remaining:
                conn.execute(
                    "UPDATE autopilot_runs SET status='completed', "
                    "updated_at=? WHERE id=?", (now_iso(), run_id))
            return self._run(conn, user, run_id)

    def fail_autopilot_step(self, token, run_id, module, error):
        """A stage that fails is recorded failed, never silently
        completed; the run is marked failed until re-approved."""
        with self.store._connect(write=True) as conn:
            user = self._user(conn, token)
            run = self._run(conn, user, run_id)
            conn.execute(
                "UPDATE autopilot_steps SET status='failed', "
                "evidence=?, verification=? WHERE run_id=? AND "
                "module=? AND organisation_id=?",
                (redact(str(error))[:2000],
                 "Stage execution failed; not verified.", run_id,
                 module, user["organisation_id"]))
            conn.execute(
                "UPDATE autopilot_runs SET status='failed', "
                "updated_at=? WHERE id=?", (now_iso(), run_id))
            return self._run(conn, user, run_id)
