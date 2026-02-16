"""Plumbing operations: jobs and meter readings."""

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
from voltline.specs_plumbing import JOB_KINDS, JOB_PRIORITIES
from voltline.store import Record, transaction


def raise_job(conn: sqlite3.Connection, *, actor: str,
              site_id: int, kind: str, priority: str,
              raised_on: date) -> Record:
    """Raise a plumbing job."""
    if kind not in JOB_KINDS:
        raise ValidationError(f"unknown job kind {kind!r}",
                              code="bad_job_kind")
    if priority not in JOB_PRIORITIES:
        raise ValidationError(f"unknown priority {priority!r}",
                              code="bad_priority")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "plumbing_job", actor,
                      site_id=as_int(site, "id"), kind=kind,
                      priority=priority, status="raised",
                      raised_on=raised_on.isoformat(),
                      cost_cents=0)


def complete_job(conn: sqlite3.Connection, job_id: int, *,
                 actor: str, cost_cents: int) -> Record:
    """Complete a plumbing job with its cost."""
    with transaction(conn):
        job = load(conn, "plumbing_job", job_id)
        require_status(job, "plumbing_job",
                       ("raised", "in_progress"), "complete")
        return apply(conn, "plumbing_job", job_id, actor,
                     status="done", cost_cents=cost_cents)


def register_meter(conn: sqlite3.Connection, *, actor: str,
                   site_id: int, serial: str) -> Record:
    """Register a water meter."""
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "water_meter", actor,
                      site_id=as_int(site, "id"),
                      serial=require_text(
                          serial, "a meter carries a serial",
                          code="blank_meter_serial"),
                      last_reading_litres=0)


def read_meter(conn: sqlite3.Connection, meter_id: int, *,
               actor: str, reading_litres: int,
               read_on: date) -> Record:
    """Record a meter reading; readings never go backwards."""
    with transaction(conn):
        meter = load(conn, "water_meter", meter_id)
        if reading_litres < as_int(meter,
                                   "last_reading_litres"):
            raise ValidationError(
                "a meter reading cannot go backwards",
                code="reading_backwards")
        used = reading_litres - as_int(meter,
                                       "last_reading_litres")
        updated = apply(conn, "water_meter", meter_id, actor,
                        last_reading_litres=reading_litres,
                        last_read_on=read_on.isoformat())
        return {**updated, "used_litres": used}


def plumbing_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Jobs, emergencies and cost in a period."""
    plumbing_period = checked_period(start, end)
    jobs = conn.execute(
        "SELECT status, priority, COUNT(*) AS n,"
        " SUM(cost_cents) AS cost FROM plumbing_jobs"
        " WHERE raised_on >= ? AND raised_on <= ?"
        " GROUP BY status, priority",
        (plumbing_period[0], plumbing_period[1])).fetchall()
    total = sum(int(row["n"]) for row in jobs)
    return {"period": plumbing_period, "job_count": total,
            "done_permille": permille_of(
                sum(int(row["n"]) for row in jobs
                    if row["status"] == "done"), total),
            "emergency_count": sum(
                int(row["n"]) for row in jobs
                if row["priority"] == "emergency"),
            "cost_cents": sum(int(row["cost"]) for row in jobs)}
