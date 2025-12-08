"""Patrol operations: rounds, checkpoints, incidents."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_patrol import INCIDENT_KINDS, INCIDENT_SEVERITIES
from voltline.store import Record, transaction


def schedule_patrol(conn: sqlite3.Connection, *, actor: str,
                    site_id: int, guard_name: str,
                    patrol_on: date,
                    checkpoints_total: int) -> Record:
    """Schedule a security patrol round."""
    if checkpoints_total < 1:
        raise ValidationError("a patrol needs checkpoints",
                              code="bad_checkpoint_count")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "security_patrol", actor,
                      site_id=as_int(site, "id"),
                      guard_name=require_text(
                          guard_name, "a patrol names its guard",
                          code="blank_guard_name"),
                      status="scheduled",
                      patrol_on=patrol_on.isoformat(),
                      checkpoints_total=checkpoints_total,
                      checkpoints_hit=0)


def complete_patrol(conn: sqlite3.Connection, patrol_id: int, *,
                    actor: str, checkpoints_hit: int) -> Record:
    """Complete a patrol with checkpoints hit."""
    with transaction(conn):
        patrol = load(conn, "security_patrol", patrol_id)
        require_status(patrol, "security_patrol",
                       ("scheduled",), "complete")
        if checkpoints_hit > as_int(patrol, "checkpoints_total"):
            raise ValidationError(
                "checkpoints hit exceed the round total",
                code="bad_checkpoint_count")
        return apply(conn, "security_patrol", patrol_id, actor,
                     status="completed",
                     checkpoints_hit=checkpoints_hit)


def log_incident(conn: sqlite3.Connection, *, actor: str,
                 site_id: int, kind: str, severity: str,
                 occurred_on: date) -> Record:
    """Log a security incident."""
    if kind not in INCIDENT_KINDS:
        raise ValidationError(f"unknown incident kind {kind!r}",
                              code="bad_incident_kind")
    if severity not in INCIDENT_SEVERITIES:
        raise ValidationError(f"unknown severity {severity!r}",
                              code="bad_incident_severity")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "security_incident", actor,
                      site_id=as_int(site, "id"), kind=kind,
                      severity=severity, status="open",
                      occurred_on=occurred_on.isoformat())


def patrol_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Patrol completion and incidents in a period."""
    patrol_period = checked_period(start, end)
    patrols = conn.execute(
        "SELECT status, COUNT(*) AS n,"
        " SUM(checkpoints_total) AS total,"
        " SUM(checkpoints_hit) AS hit FROM security_patrols"
        " WHERE patrol_on >= ? AND patrol_on <= ? GROUP BY status",
        (patrol_period[0], patrol_period[1])).fetchall()
    incidents = conn.execute(
        "SELECT severity, COUNT(*) AS n FROM security_incidents"
        " WHERE occurred_on >= ? AND occurred_on <= ?"
        " GROUP BY severity",
        (patrol_period[0], patrol_period[1])).fetchall()
    completed = [row for row in patrols
                 if row["status"] == "completed"]
    return {"period": patrol_period,
            "patrol_count": sum(int(row["n"]) for row in patrols),
            "checkpoint_permille": permille_of(
                sum(int(row["hit"]) for row in completed),
                sum(int(row["total"]) for row in completed)),
            "incident_count": sum(int(row["n"])
                                  for row in incidents),
            "incidents_by_severity": {row["severity"]: int(row["n"])
                                      for row in incidents}}
