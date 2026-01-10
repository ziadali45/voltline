"""Energy audit operations: audits, measures, payback."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.store import Record, transaction


def schedule_audit(conn: sqlite3.Connection, *, actor: str,
                   site_id: int, auditor: str,
                   audit_on: date) -> Record:
    """Schedule a site energy audit."""
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "energy_audit", actor,
                      site_id=as_int(site, "id"),
                      auditor=require_text(
                          auditor, "an audit names its auditor",
                          code="blank_auditor"),
                      status="scheduled",
                      audit_on=audit_on.isoformat(),
                      baseline_kwh=0)


def complete_audit(conn: sqlite3.Connection, audit_id: int, *,
                   actor: str, baseline_kwh: int) -> Record:
    """Complete an audit with its baseline consumption."""
    with transaction(conn):
        audit = load(conn, "energy_audit", audit_id)
        require_status(audit, "energy_audit",
                       ("scheduled",), "complete")
        return apply(conn, "energy_audit", audit_id, actor,
                     status="done", baseline_kwh=baseline_kwh)


def propose_measure(conn: sqlite3.Connection, audit_id: int, *,
                    actor: str, measure: str, cost_cents: int,
                    annual_saving_cents: int) -> Record:
    """Propose a saving measure from an audit."""
    if cost_cents < 0 or annual_saving_cents < 0:
        raise ValidationError("measure amounts must not be negative",
                              code="bad_measure_amount")
    with transaction(conn):
        load(conn, "energy_audit", audit_id)
        return insert(conn, "audit_recommendation", actor,
                      energy_audit_id=audit_id,
                      measure=require_text(
                          measure, "a recommendation names its measure",
                          code="blank_measure"),
                      status="proposed", cost_cents=cost_cents,
                      annual_saving_cents=annual_saving_cents)


def implement_measure(conn: sqlite3.Connection,
                      recommendation_id: int, *,
                      actor: str) -> Record:
    """Mark a recommendation implemented."""
    with transaction(conn):
        recommendation = load(conn, "audit_recommendation",
                              recommendation_id)
        require_status(recommendation, "audit_recommendation",
                       ("proposed", "accepted"), "implement")
        return apply(conn, "audit_recommendation",
                     recommendation_id, actor, status="implemented")


def energyaudit_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Audits, measures and payback in a period."""
    audit_period = checked_period(start, end)
    audits = conn.execute(
        "SELECT status, COUNT(*) AS n FROM energy_audits"
        " WHERE audit_on >= ? AND audit_on <= ? GROUP BY status",
        (audit_period[0], audit_period[1])).fetchall()
    measures = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(cost_cents) AS cost,"
        " SUM(annual_saving_cents) AS saving"
        " FROM audit_recommendations GROUP BY status").fetchall()
    implemented = [row for row in measures
                   if row["status"] == "implemented"]
    saving = sum(int(row["saving"]) for row in implemented)
    return {"period": audit_period,
            "audit_count": sum(int(row["n"]) for row in audits),
            "measure_count": sum(int(row["n"]) for row in measures),
            "implemented_saving_cents": saving,
            "payback_months": round_ratio(
                12 * sum(int(row["cost"]) for row in implemented),
                saving) if saving else 0}
