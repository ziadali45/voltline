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
    as_int,
    insert,
    load,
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
        raise ValidationError(f"unknown severity {severity!r}",
                              code="bad_severity")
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
                      status="pending",
                      scheduled_on=scheduled_on.isoformat())

