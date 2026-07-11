"""Energy audit operations: audits, measures, payback."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    checked_period,
    require_non_negative,
    require_text,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, move_record, period_trend
from voltline.money import round_ratio
from voltline.queries import grouped_rows
from voltline.store import Record


def schedule_audit(conn: sqlite3.Connection, *, actor: str, site_id: int, auditor: str,
                   audit_on: date) -> Record:
    """Schedule a site energy audit."""
    return create_child(conn, actor, "energy_audit", "site", site_id, "site_id",
                        auditor=require_text(auditor, "an audit names its auditor",
                                             code="blank_auditor"),
                        status="scheduled", audit_on=audit_on.isoformat(), baseline_kwh=0)


def complete_audit(conn: sqlite3.Connection, audit_id: int, *, actor: str,
                   baseline_kwh: int) -> Record:
    """Complete an audit with its baseline consumption."""
    return move_record(conn, "energy_audit", audit_id, actor, ("scheduled",), "done",
                       verb="complete",
                       baseline_kwh=baseline_kwh)


def propose_measure(conn: sqlite3.Connection, audit_id: int, *, actor: str, measure: str,
                    cost_cents: int, annual_saving_cents: int) -> Record:
    """Propose a saving measure from an audit."""
    require_non_negative(cost_cents, "measure amounts must not be negative",
                         code="bad_measure_amount")
    require_non_negative(annual_saving_cents, "measure amounts must not be negative",
                         code="bad_measure_amount")
    return create_child(conn, actor, "audit_recommendation", "energy_audit", audit_id,
                        "energy_audit_id",
                        measure=require_text(measure, "a recommendation names its measure",
                                             code="blank_measure"),
                        status="proposed", cost_cents=cost_cents,
                        annual_saving_cents=annual_saving_cents)


def implement_measure(conn: sqlite3.Connection, recommendation_id: int, *,
                      actor: str) -> Record:
    """Mark a recommendation implemented."""
    return move_record(conn, "audit_recommendation", recommendation_id, actor,
                       ("proposed", "accepted"), "implemented",
                       verb="implement")


def energyaudit_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Audits, measures and payback in a period."""
    audit_period = checked_period(start, end)
    audits = grouped_rows(conn, "energy_audit", "status", date_field="audit_on",
                          period=audit_period)
    measures = grouped_rows(conn, "audit_recommendation", "status",
                            sums=("cost_cents", "annual_saving_cents"))
    implemented = [row for row in measures if row["status"] == "implemented"]
    saving = rows_sum(implemented, "annual_saving_cents")
    return {"period": audit_period, "audit_count": rows_total(audits),
            "measure_count": rows_total(measures),
            "implemented_saving_cents": saving,
            "payback_months": round_ratio(12 * rows_sum(implemented, "cost_cents"),
                                          saving) if saving else 0}


def energyaudit_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Energyaudit trend against the previous equal period.

    The energyaudit metrics for ``start``..``end`` beside the equal
    window before it, one delta per energyaudit metric.
    """
    return period_trend(conn, start, end, energyaudit_report)
