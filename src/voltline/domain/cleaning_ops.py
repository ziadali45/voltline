"""Cleaning operations: contracts, visits, quality."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    checked_period,
    insert,
    permille_of,
    require_choice,
    require_score,
    require_text,
    require_window,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, load_in_status, period_trend
from voltline.money import round_ratio
from voltline.specs_cleaning import FREQUENCIES
from voltline.store import Record, transaction

QUALITY_FLOOR = 70


def start_contract(conn: sqlite3.Connection, *, actor: str, site_id: int, provider: str,
                   frequency: str, monthly_cents: int, starts_on: date,
                   ends_on: date) -> Record:
    """Start a site cleaning contract."""
    require_choice(frequency, FREQUENCIES, "frequency", code="bad_cleaning_frequency")
    require_window(starts_on, ends_on, "contract ends before it starts",
                   code="bad_contract_window")
    return create_child(conn, actor, "cleaning_contract", "site", site_id, "site_id",
                        provider=require_text(provider, "a contract names its provider",
                                              code="blank_provider"),
                        frequency=frequency, status="active", monthly_cents=monthly_cents,
                        starts_on=starts_on.isoformat(), ends_on=ends_on.isoformat())


def log_visit(conn: sqlite3.Connection, contract_id: int, *, actor: str, visit_on: date,
              quality_score: int) -> Record:
    """Log a completed cleaning visit with quality score."""
    require_score(quality_score, "quality score must be 0 to 100", code="bad_quality_score")
    with transaction(conn):
        load_in_status(conn, "cleaning_contract", contract_id, ("active",),
                       verb="log visits on")
        return insert(conn, "cleaning_visit", actor, cleaning_contract_id=contract_id,
                      status="done", visit_on=visit_on.isoformat(),
                      quality_score=quality_score)


def cleaning_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Visits and quality in a period."""
    visit_period = checked_period(start, end)
    visits = conn.execute(
        "SELECT status, COUNT(*) AS n, COALESCE(SUM(quality_score), 0) AS score,"
        " SUM(CASE WHEN quality_score >= ? THEN 1 ELSE 0 END) AS passing"
        " FROM cleaning_visits WHERE visit_on >= ? AND visit_on <= ? GROUP BY status",
        (QUALITY_FLOOR, visit_period[0], visit_period[1])).fetchall()
    done = [row for row in visits if row["status"] == "done"]
    done_count = rows_share(visits, "status", "done")
    return {"period": visit_period, "visit_count": rows_total(visits),
            "mean_quality": round_ratio(rows_sum(done, "score"), done_count)
            if done_count else 0,
            "passing_permille": permille_of(rows_sum(done, "passing"), done_count)}


def cleaning_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Cleaning trend against the previous equal period.

    The cleaning metrics for ``start``..``end`` beside the equal
    window before it, one delta per cleaning metric.
    """
    return period_trend(conn, start, end, cleaning_report)
