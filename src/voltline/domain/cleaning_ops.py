"""Cleaning operations: contracts, visits, quality."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.specs_cleaning import FREQUENCIES
from voltline.store import Record, transaction

QUALITY_FLOOR = 70


def start_contract(conn: sqlite3.Connection, *, actor: str,
                   site_id: int, provider: str, frequency: str,
                   monthly_cents: int, starts_on: date,
                   ends_on: date) -> Record:
    """Start a site cleaning contract."""
    if frequency not in FREQUENCIES:
        raise ValidationError(f"unknown frequency {frequency!r}",
                              code="bad_cleaning_frequency")
    if ends_on < starts_on:
        raise ValidationError("contract ends before it starts",
                              code="bad_contract_window")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "cleaning_contract", actor,
                      site_id=as_int(site, "id"),
                      provider=require_text(
                          provider, "a contract names its provider",
                          code="blank_provider"),
                      frequency=frequency, status="active",
                      monthly_cents=monthly_cents,
                      starts_on=starts_on.isoformat(),
                      ends_on=ends_on.isoformat())


def log_visit(conn: sqlite3.Connection, contract_id: int, *,
              actor: str, visit_on: date,
              quality_score: int) -> Record:
    """Log a completed cleaning visit with quality score."""
    if not 0 <= quality_score <= 100:
        raise ValidationError("quality score must be 0 to 100",
                              code="bad_quality_score")
    with transaction(conn):
        contract = load(conn, "cleaning_contract", contract_id)
        require_status(contract, "cleaning_contract",
                       ("active",), "log visits on")
        return insert(conn, "cleaning_visit", actor,
                      cleaning_contract_id=contract_id,
                      status="done", visit_on=visit_on.isoformat(),
                      quality_score=quality_score)


def cleaning_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Visits and quality in a period."""
    visit_period = checked_period(start, end)
    visits = conn.execute(
        "SELECT status, COUNT(*) AS n,"
        " COALESCE(SUM(quality_score), 0) AS score,"
        " SUM(CASE WHEN quality_score >= ? THEN 1 ELSE 0 END)"
        " AS passing FROM cleaning_visits"
        " WHERE visit_on >= ? AND visit_on <= ? GROUP BY status",
        (QUALITY_FLOOR, visit_period[0],
         visit_period[1])).fetchall()
    done = [row for row in visits if row["status"] == "done"]
    done_count = sum(int(row["n"]) for row in done)
    return {"period": visit_period,
            "visit_count": sum(int(row["n"]) for row in visits),
            "mean_quality": round_ratio(
                sum(int(row["score"]) for row in done),
                done_count) if done_count else 0,
            "passing_permille": permille_of(
                sum(int(row["passing"] or 0) for row in done),
                done_count)}
