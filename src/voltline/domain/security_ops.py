"""Security operations: vulnerability SLA and patch rollout.

Due dates derive from severity at disclosure, so the SLA is
fixed when the clock starts. A vulnerability is fixed only
when a released patch has a verified deployment; until then
it stays open or mitigated and keeps ageing against the SLA.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    count_by,
    horizon_after,
    horizon_window,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
    transition,
)
from voltline.errors import ValidationError
from voltline.store import Record, transaction

SLA_DAYS = {"critical": 14, "high": 30, "medium": 90, "low": 180}


def record_vulnerability(conn: sqlite3.Connection, *, actor: str,
                         cve_id: str, title: str, severity: str,
                         cvss_x10: int, affected_model: str,
                         disclosed_on: date) -> Record:
    """Record a disclosed vulnerability with its SLA due date."""
    if severity not in SLA_DAYS:
        raise ValidationError(f"unknown severity {severity!r}", code="bad_severity")
    if not 0 <= cvss_x10 <= 100:
        raise ValidationError("cvss_x10 must be 0..100",
                              code="bad_cvss")
    vuln_title = require_text(title, "a vulnerability carries a title",
                              code="blank_vuln_title")
    model = require_text(affected_model, "name the affected model",
                         code="blank_affected_model")
    due = disclosed_on + timedelta(days=SLA_DAYS[severity])
    with transaction(conn):
        return insert(conn, "vulnerability", actor, status="open",
                      cve_id=require_text(cve_id, "name the CVE",
                                          code="blank_cve"),
                      title=vuln_title, severity=severity,
                      cvss_x10=cvss_x10, affected_model=model,
                      disclosed_on=disclosed_on.isoformat(),
                      due_on=due.isoformat())


def set_vuln_status(conn: sqlite3.Connection, vuln_id: int, *,
                    actor: str, status: str,
                    reason: str | None = None) -> Record:
    """Mitigate or formally accept a vulnerability."""
    if status not in ("mitigated", "accepted"):
        raise ValidationError(f"cannot move a vulnerability to {status!r}",
                              code="bad_vuln_status")
    values: dict[str, object] = {}
    if status == "accepted":
        values["acceptance_reason"] = require_text(
            reason or "", "accepting a vulnerability states why",
            code="blank_acceptance_reason")
    return transition(conn, "vulnerability", vuln_id, actor=actor,
                      allowed=("open", "mitigated"), target=status,
                      verb="move", **values)


def release_patch(conn: sqlite3.Connection, vuln_id: int, *, actor: str,
                  version: str, released_on: date,
                  notes: str | None = None) -> Record:
    """Release a patch fixing a vulnerability."""
    patch_version = require_text(version, "a patch names its version",
                                 code="blank_patch_version")
    with transaction(conn):
        vuln = load(conn, "vulnerability", vuln_id)
        require_status(vuln, "vulnerability",
                       ("open", "mitigated", "accepted"), "patch")
        return insert(conn, "patch_release", actor,
                      vulnerability_id=vuln_id, status="released",
                      version=patch_version,
                      released_on=released_on.isoformat(), notes=notes)


def schedule_deployment(conn: sqlite3.Connection, patch_id: int, *,
                        actor: str, charge_point_id: int,
                        scheduled_on: date) -> Record:
    """Schedule a patch deployment to one charge point."""
    with transaction(conn):
        patch = load(conn, "patch_release", patch_id)
        require_status(patch, "patch_release", ("released",), "deploy")
        unit = load(conn, "charge_point", charge_point_id)
        return insert(conn, "patch_deployment", actor,
                      patch_release_id=patch_id,
                      charge_point_id=as_int(unit, "id"),
                      status="pending", scheduled_on=scheduled_on.isoformat())


def complete_deployment(conn: sqlite3.Connection, deployment_id: int, *,
                        actor: str, deployed_on: date,
                        success: bool = True,
                        failure_reason: str | None = None) -> Record:
    """Record a deployment outcome; failure keeps the reason."""
    if success:
        return transition(conn, "patch_deployment", deployment_id,
                          actor=actor, allowed=("pending", "failed"),
                          target="deployed", verb="deploy",
                          deployed_on=deployed_on.isoformat(),
                          failure_reason=None)
    grounds = require_text(failure_reason or "",
                           "a failed deployment states why",
                           code="blank_failure_reason")
    return transition(conn, "patch_deployment", deployment_id,
                      actor=actor, allowed=("pending", "failed"), target="failed", verb="deploy",
                      failure_reason=grounds)


def verify_deployment(conn: sqlite3.Connection, deployment_id: int, *, actor: str) -> Record:
    """Verify a deployment and mark its vulnerability fixed."""
    with transaction(conn):
        deployment = load(conn, "patch_deployment", deployment_id)
        require_status(deployment, "patch_deployment", ("deployed",),
                       "verify")
        patch = load(conn, "patch_release",
                     as_int(deployment, "patch_release_id"))
        verified = apply(conn, "patch_deployment", deployment_id, actor,
                         status="verified")
        apply(conn, "vulnerability", as_int(patch, "vulnerability_id"),
              actor, status="fixed")
        return verified


def vuln_summary(conn: sqlite3.Connection, vuln_id: int, today: date) -> Record:
    """One vulnerability: SLA position and rollout progress."""
    vuln = load(conn, "vulnerability", vuln_id)
    deployments = conn.execute(
        "SELECT d.status FROM patch_deployments d"
        " JOIN patch_releases p ON p.id = d.patch_release_id"
        " WHERE p.vulnerability_id = ?", (vuln_id,)).fetchall()
    verified = sum(1 for row in deployments
                   if row["status"] == "verified")
    return {"vuln_id": vuln_id, "cve_id": vuln["cve_id"],
            "severity": vuln["severity"], "status": vuln["status"],
            "due_on": vuln["due_on"],
            "overdue": vuln["status"] in ("open", "mitigated")
            and str(vuln["due_on"]) < today.isoformat(),
            "deployments": len(deployments), "deployments_by_status": count_by(row["status"]
                                              for row in deployments),
            "verified_permille": permille_of(verified, len(deployments))
            if deployments else None}


def vulns_due(conn: sqlite3.Connection, today: date, *, within_days: int = 14) -> Record:
    """Open vulnerabilities due inside the horizon, worst first."""
    vuln_horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT id, cve_id, severity, cvss_x10, due_on"
        " FROM vulnerabilities WHERE status IN ('open', 'mitigated')"
        " AND due_on <= ? ORDER BY cvss_x10 DESC, due_on, id",
        (vuln_horizon.isoformat(),)).fetchall()
    due = [{"vuln_id": int(row["id"]), "cve_id": str(row["cve_id"]),
            "severity": str(row["severity"]),
            "cvss_x10": int(row["cvss_x10"]),
            "due_on": str(row["due_on"]), "overdue": str(row["due_on"]) < today.isoformat()}
           for row in rows]
    return {**horizon_window(today, within_days), "due": due, "vuln_count": len(due)}


def security_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Vulnerabilities disclosed and deployments in a period."""
    security_period = checked_period(start, end)
    vulns = conn.execute(
        "SELECT severity, status, COUNT(*) AS n"
        " FROM vulnerabilities"
        " WHERE disclosed_on >= ? AND disclosed_on <= ?"
        " GROUP BY severity, status",
        (start.isoformat(), end.isoformat())).fetchall()
    deployments = conn.execute(
        "SELECT status, COUNT(*) AS n FROM patch_deployments"
        " WHERE scheduled_on >= ? AND scheduled_on <= ?"
        " GROUP BY status",
        (start.isoformat(), end.isoformat())).fetchall()
    fixed = sum(int(row["n"]) for row in vulns
                if row["status"] == "fixed")
    vuln_count = sum(int(row["n"]) for row in vulns)
    by_severity: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for row in vulns:
        by_severity[row["severity"]] = (by_severity.get(row["severity"], 0)
                                        + int(row["n"]))
        by_status[row["status"]] = (by_status.get(row["status"], 0)
                                    + int(row["n"]))
    return {"period": security_period, "vulnerabilities": vuln_count,
            "by_severity": by_severity, "by_status": by_status,
            "fixed_permille": permille_of(fixed, vuln_count)
            if vuln_count else None,
            "deployments": sum(int(row["n"]) for row in deployments),
            "deployments_by_status": {row["status"]: int(row["n"])
                                      for row in deployments}}
