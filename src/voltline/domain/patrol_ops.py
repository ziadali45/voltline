"""Patrol operations: rounds, checkpoints, incidents."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    grouped_counts,
    permille_of,
    require_choice,
    require_text,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, load_in_status, refuse_when
from voltline.errors import ValidationError
from voltline.queries import grouped_rows
from voltline.specs_patrol import INCIDENT_KINDS, INCIDENT_SEVERITIES
from voltline.store import Record, transaction


def schedule_patrol(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    guard_name: str,
    patrol_on: date,
    checkpoints_total: int,
) -> Record:
    """Schedule a security patrol round."""
    refuse_when(
        checkpoints_total < 1,
        "a patrol needs checkpoints",
        code="bad_checkpoint_count",
        error=ValidationError,
    )
    return create_child(
        conn,
        actor,
        "security_patrol",
        "site",
        site_id,
        "site_id",
        guard_name=require_text(guard_name, "a patrol names its guard", code="blank_guard_name"),
        status="scheduled",
        patrol_on=patrol_on.isoformat(),
        checkpoints_total=checkpoints_total,
        checkpoints_hit=0,
    )


def complete_patrol(
    conn: sqlite3.Connection, patrol_id: int, *, actor: str, checkpoints_hit: int
) -> Record:
    """Complete a patrol with checkpoints hit."""
    with transaction(conn):
        patrol = load_in_status(
            conn,
            "security_patrol",
            patrol_id,
            ("scheduled",),
            f"cannot complete security_patrol {patrol_id} while it is"
            " {status} (allowed: scheduled)",
            code="invalid_state",
        )
        refuse_when(
            checkpoints_hit > as_int(patrol, "checkpoints_total"),
            "checkpoints hit exceed the round total",
            code="bad_checkpoint_count",
            error=ValidationError,
        )
        return apply(
            conn,
            "security_patrol",
            patrol_id,
            actor,
            status="completed",
            checkpoints_hit=checkpoints_hit,
        )


def log_incident(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    kind: str,
    severity: str,
    occurred_on: date,
) -> Record:
    """Log a security incident."""
    require_choice(kind, INCIDENT_KINDS, "incident kind", code="bad_incident_kind")
    require_choice(severity, INCIDENT_SEVERITIES, "severity", code="bad_incident_severity")
    return create_child(
        conn,
        actor,
        "security_incident",
        "site",
        site_id,
        "site_id",
        kind=kind,
        severity=severity,
        status="open",
        occurred_on=occurred_on.isoformat(),
    )


def patrol_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Patrol completion and incidents in a period."""
    patrol_period = checked_period(start, end)
    patrols = grouped_rows(
        conn,
        "security_patrol",
        "status",
        date_field="patrol_on",
        period=patrol_period,
        sums=("checkpoints_total", "checkpoints_hit"),
    )
    incidents = grouped_rows(
        conn, "security_incident", "severity", date_field="occurred_on", period=patrol_period
    )
    completed = [row for row in patrols if row["status"] == "completed"]
    return {
        "period": patrol_period,
        "patrol_count": rows_total(patrols),
        "checkpoint_permille": permille_of(
            rows_sum(completed, "checkpoints_hit"), rows_sum(completed, "checkpoints_total")
        ),
        "incident_count": rows_total(incidents),
        "incidents_by_severity": grouped_counts(incidents, "severity"),
    }
