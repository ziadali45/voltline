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

from voltline.domain.common import (
    apply,
    apply_many,
    as_int,
    as_opt_int,
    insert,
    load,
    require_status,
)
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, now_utc, parse_ts, resolve_moment

BLOCKING_SEVERITIES = ("high", "critical")
OPEN_STATUSES = ("open", "acknowledged", "in_progress")


def open_blocking_faults(
    conn: sqlite3.Connection, charge_point_id: int, *, exclude_fault: int | None = None
) -> int:
    """Open high/critical faults keeping a charge point out of service."""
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
        faulted_point = load(conn, "charge_point", charge_point_id)
        if connector_id is not None:
            faulted_connector = load(conn, "connector", connector_id)
            if as_int(faulted_connector, "charge_point_id") != charge_point_id:
                raise ConflictError(
                    f"connector {connector_id} is not on charge point {charge_point_id}",
                    code="connector_mismatch",
                )
        fault = insert(
            conn,
            "fault",
            actor,
            charge_point_id=charge_point_id,
            connector_id=connector_id,
            code=code,
            severity=severity,
            status="open",
            source=source,
            reported_at=format_ts(moment),
            description=description,
        )
        if severity in BLOCKING_SEVERITIES and faulted_point["status"] == "online":
            apply(conn, "charge_point", charge_point_id, actor, status="faulted")
        if connector_id is not None:
            active = conn.execute(
                "SELECT id FROM sessions WHERE connector_id = ? AND status = 'active'",
                (connector_id,),
            ).fetchall()
            apply_many(
                conn,
                "session",
                [int(row["id"]) for row in active],
                actor,
                status="faulted",
                ended_at=format_ts(moment),
            )
            apply(conn, "connector", connector_id, actor, status="faulted")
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
        fault_values: dict[str, object] = {"status": target}
        if target in {"resolved", "closed"} and fault.get("resolved_at") is None:
            fault_values["resolved_at"] = format_ts(resolve_moment(moment))
        fault_after_transition = apply(conn, "fault", fault_id, actor, **fault_values)
        if target in {"resolved", "closed"}:
            _restore_equipment(conn, fault, actor=actor)
    return fault_after_transition


def _restore_equipment(conn: sqlite3.Connection, fault: Record, *, actor: str) -> None:
    charge_point_id = as_int(fault, "charge_point_id")
    if open_blocking_faults(conn, charge_point_id) == 0:
        restored_point = load(conn, "charge_point", charge_point_id)
        if restored_point["status"] == "faulted":
            apply(conn, "charge_point", charge_point_id, actor, status="online")
    connector_id = as_opt_int(fault, "connector_id")
    if connector_id is not None:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM faults WHERE connector_id = ?"
            " AND status IN ('open', 'acknowledged', 'in_progress')",
            (connector_id,),
        ).fetchone()
        if int(row["n"]) == 0:
            restored_connector = load(conn, "connector", connector_id)
            if restored_connector["status"] == "faulted":
                apply(conn, "connector", connector_id, actor, status="available")


def acknowledge_fault(conn: sqlite3.Connection, fault_id: int, *, actor: str) -> Record:
    return _set_fault_status(conn, fault_id, "acknowledged", ("open",), actor=actor)


def start_fault_work(conn: sqlite3.Connection, fault_id: int, *, actor: str) -> Record:
    return _set_fault_status(conn, fault_id, "in_progress", ("open", "acknowledged"), actor=actor)


def resolve_fault(
    conn: sqlite3.Connection, fault_id: int, *, actor: str, moment: datetime | None = None
) -> Record:
    return _set_fault_status(conn, fault_id, "resolved", OPEN_STATUSES, actor=actor, moment=moment)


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
        return insert(
            conn,
            "maintenance_job",
            actor,
            charge_point_id=charge_point_id,
            fault_id=fault_id,
            title=title,
            status="scheduled",
            scheduled_for=scheduled_for.isoformat(),
            technician=technician,
            estimated_cost_cents=estimated_cost_cents,
        )


def start_maintenance(conn: sqlite3.Connection, job_id: int, *, actor: str) -> Record:
    with transaction(conn):
        job = load(conn, "maintenance_job", job_id)
        require_status(job, "maintenance_job", ("scheduled",), "start")
        charge_point_id = as_int(job, "charge_point_id")
        maintenance_point = load(conn, "charge_point", charge_point_id)
        if maintenance_point["status"] in {"online", "faulted"}:
            apply(conn, "charge_point", charge_point_id, actor, status="maintenance")
        return apply(conn, "maintenance_job", job_id, actor, status="in_progress")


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
        completed_job = apply(
            conn,
            "maintenance_job",
            job_id,
            actor,
            status="completed",
            actual_cost_cents=actual_cost_cents,
            completed_at=format_ts(resolve_moment(moment)),
        )
        charge_point_id = as_int(job, "charge_point_id")
        completed_point = load(conn, "charge_point", charge_point_id)
        if completed_point["status"] == "maintenance":
            restored = "faulted" if open_blocking_faults(conn, charge_point_id) else "online"
            apply(conn, "charge_point", charge_point_id, actor, status=restored)
    return completed_job


def cancel_maintenance(conn: sqlite3.Connection, job_id: int, *, actor: str) -> Record:
    with transaction(conn):
        job = load(conn, "maintenance_job", job_id)
        require_status(job, "maintenance_job", ("scheduled",), "cancel")
        return apply(conn, "maintenance_job", job_id, actor, status="cancelled")


def fault_age_minutes(fault: Record, moment: datetime) -> int:
    reported = parse_ts(str(fault["reported_at"]))
    resolved = fault.get("resolved_at")
    end = parse_ts(str(resolved)) if resolved else moment
    return max(0, int((end - reported).total_seconds()) // 60)
