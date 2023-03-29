"""Faults and maintenance: severity-driven status propagation.

A high or critical fault takes its charge point out of service; a fault
naming a connector takes that connector out. Resolving the last blocking
fault returns equipment to service — but only equipment the fault took
down: a charge point in maintenance stays in maintenance. Active
sessions on a newly faulted connector are faulted with it, so drivers
are not billed for a session the hardware ended.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import as_int, as_opt_int, load, require_status
from voltline.errors import ConflictError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, create_record, transaction, update_record
from voltline.timeutil import format_ts, now_utc, parse_ts

BLOCKING_SEVERITIES = ("high", "critical")
OPEN_STATUSES = ("open", "acknowledged", "in_progress")


def _open_blocking_count(
    conn: sqlite3.Connection, charge_point_id: int, *, exclude_fault: int | None = None
) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM faults WHERE charge_point_id = ?"
        " AND severity IN ('high', 'critical')"
        " AND status IN ('open', 'acknowledged', 'in_progress')"
        " AND (? IS NULL OR id != ?)",
        (charge_point_id, exclude_fault, exclude_fault),
    ).fetchone()
    return int(row["n"])


def open_fault(
    conn: sqlite3.Connection,
    *,
    actor: str,
    charge_point_id: int,
    code: str,
    severity: str,
    connector_id: int | None = None,
    source: str = "operator",
    description: str | None = None,
    reported_at: datetime | None = None,
) -> Record:
    moment = reported_at or now_utc()
    with transaction(conn):
        charge_point = load(conn, "charge_point", charge_point_id)
        if connector_id is not None:
            connector = load(conn, "connector", connector_id)
            if as_int(connector, "charge_point_id") != charge_point_id:
                raise ConflictError(
                    f"connector {connector_id} is not on charge point {charge_point_id}",
                    code="connector_mismatch",
                )
        fault = create_record(
            conn,
            get_entity("fault"),
            {
                "charge_point_id": charge_point_id,
                "connector_id": connector_id,
                "code": code,
                "severity": severity,
                "status": "open",
                "source": source,
                "reported_at": format_ts(moment),
                "description": description,
            },
            actor=actor,
        )
        if severity in BLOCKING_SEVERITIES and charge_point["status"] == "online":
            update_record(
                conn, get_entity("charge_point"), charge_point_id,
                {"status": "faulted"}, actor=actor,
            )
        if connector_id is not None:
            active = conn.execute(
                "SELECT id FROM sessions WHERE connector_id = ? AND status = 'active'",
                (connector_id,),
            ).fetchall()
            for row in active:
                update_record(
                    conn,
                    get_entity("session"),
                    int(row["id"]),
                    {"status": "faulted", "ended_at": format_ts(moment)},
                    actor=actor,
                    allow_protected=True,
                )
            update_record(
                conn, get_entity("connector"), connector_id,
                {"status": "faulted"}, actor=actor,
            )
    return fault


def _set_fault_status(
    conn: sqlite3.Connection,
    fault_id: int,
    target: str,
    allowed: tuple[str, ...],
    *,
    actor: str,
    moment: datetime | None = None,
) -> Record:
    with transaction(conn):
        fault = load(conn, "fault", fault_id)
        require_status(fault, "fault", allowed, f"mark {target}")
        values: dict[str, object] = {"status": target}
        if target in {"resolved", "closed"} and fault.get("resolved_at") is None:
            values["resolved_at"] = format_ts(moment or now_utc())
        updated = update_record(
            conn, get_entity("fault"), fault_id, values,
            actor=actor, allow_protected=True,
        )
        if target in {"resolved", "closed"}:
            _restore_equipment(conn, fault, actor=actor)
    return updated


def _restore_equipment(conn: sqlite3.Connection, fault: Record, *, actor: str) -> None:
    charge_point_id = as_int(fault, "charge_point_id")
    if _open_blocking_count(conn, charge_point_id) == 0:
        charge_point = load(conn, "charge_point", charge_point_id)
        if charge_point["status"] == "faulted":
            update_record(
                conn, get_entity("charge_point"), charge_point_id,
                {"status": "online"}, actor=actor,
            )
    connector_id = as_opt_int(fault, "connector_id")
    if connector_id is not None:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM faults WHERE connector_id = ?"
            " AND status IN ('open', 'acknowledged', 'in_progress')",
            (connector_id,),
        ).fetchone()
        if int(row["n"]) == 0:
            connector = load(conn, "connector", connector_id)
            if connector["status"] == "faulted":
                update_record(
                    conn, get_entity("connector"), connector_id,
                    {"status": "available"}, actor=actor,
                )


def acknowledge_fault(conn: sqlite3.Connection, fault_id: int, *, actor: str) -> Record:
    return _set_fault_status(conn, fault_id, "acknowledged", ("open",), actor=actor)


def start_fault_work(conn: sqlite3.Connection, fault_id: int, *, actor: str) -> Record:
    return _set_fault_status(
        conn, fault_id, "in_progress", ("open", "acknowledged"), actor=actor
    )


def resolve_fault(
    conn: sqlite3.Connection, fault_id: int, *, actor: str, moment: datetime | None = None
) -> Record:
    return _set_fault_status(
        conn, fault_id, "resolved", OPEN_STATUSES, actor=actor, moment=moment
    )


def close_fault(conn: sqlite3.Connection, fault_id: int, *, actor: str) -> Record:
    return _set_fault_status(conn, fault_id, "closed", ("resolved",), actor=actor)


def schedule_maintenance(
    conn: sqlite3.Connection,
    *,
    actor: str,
    charge_point_id: int,
    title: str,
    scheduled_for: date,
    fault_id: int | None = None,
    technician: str | None = None,
    estimated_cost_cents: int = 0,
) -> Record:
    if estimated_cost_cents < 0:
        raise ValidationError("estimate must not be negative", code="negative_cost")
    with transaction(conn):
        load(conn, "charge_point", charge_point_id)
        if fault_id is not None:
            fault = load(conn, "fault", fault_id)
            if as_int(fault, "charge_point_id") != charge_point_id:
                raise ConflictError(
                    f"fault {fault_id} is not on charge point {charge_point_id}",
                    code="fault_mismatch",
                )
        return create_record(
            conn,
            get_entity("maintenance_job"),
            {
                "charge_point_id": charge_point_id,
                "fault_id": fault_id,
                "title": title,
                "status": "scheduled",
                "scheduled_for": scheduled_for.isoformat(),
                "technician": technician,
                "estimated_cost_cents": estimated_cost_cents,
            },
            actor=actor,
        )


def start_maintenance(conn: sqlite3.Connection, job_id: int, *, actor: str) -> Record:
    with transaction(conn):
        job = load(conn, "maintenance_job", job_id)
        require_status(job, "maintenance_job", ("scheduled",), "start")
        charge_point_id = as_int(job, "charge_point_id")
        charge_point = load(conn, "charge_point", charge_point_id)
        if charge_point["status"] in {"online", "faulted"}:
            update_record(
                conn, get_entity("charge_point"), charge_point_id,
                {"status": "maintenance"}, actor=actor,
            )
        return update_record(
            conn, get_entity("maintenance_job"), job_id,
            {"status": "in_progress"}, actor=actor,
        )


def complete_maintenance(
    conn: sqlite3.Connection,
    job_id: int,
    *,
    actor: str,
    actual_cost_cents: int,
    moment: datetime | None = None,
) -> Record:
    """Complete a job; equipment returns online only with no blocking faults."""
    if actual_cost_cents < 0:
        raise ValidationError("actual cost must not be negative", code="negative_cost")
    with transaction(conn):
        job = load(conn, "maintenance_job", job_id)
        require_status(job, "maintenance_job", ("scheduled", "in_progress"), "complete")
        updated = update_record(
            conn,
            get_entity("maintenance_job"),
            job_id,
            {
                "status": "completed",
                "actual_cost_cents": actual_cost_cents,
                "completed_at": format_ts(moment or now_utc()),
            },
            actor=actor,
            allow_protected=True,
        )
        charge_point_id = as_int(job, "charge_point_id")
        charge_point = load(conn, "charge_point", charge_point_id)
        if charge_point["status"] == "maintenance":
            restored = (
                "faulted" if _open_blocking_count(conn, charge_point_id) else "online"
            )
            update_record(
                conn, get_entity("charge_point"), charge_point_id,
                {"status": restored}, actor=actor,
            )
    return updated


def cancel_maintenance(conn: sqlite3.Connection, job_id: int, *, actor: str) -> Record:
    with transaction(conn):
        job = load(conn, "maintenance_job", job_id)
        require_status(job, "maintenance_job", ("scheduled",), "cancel")
        return update_record(
            conn, get_entity("maintenance_job"), job_id,
            {"status": "cancelled"}, actor=actor,
        )


def fault_age_minutes(fault: Record, moment: datetime) -> int:
    reported = parse_ts(str(fault["reported_at"]))
    resolved = fault.get("resolved_at")
    end = parse_ts(str(resolved)) if resolved else moment
    return max(0, int((end - reported).total_seconds()) // 60)
