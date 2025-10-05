"""Roadside operations: cases, dispatch, resolution, SLA."""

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
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
from voltline.specs_roadside import ISSUE_KINDS
from voltline.store import Record, transaction

SLA_MINUTES = 60


def open_case(conn: sqlite3.Connection, *, actor: str,
              customer_id: int, issue: str, opened_on: date,
              site_id: int | None = None) -> Record:
    """Open a roadside assistance case."""
    if issue not in ISSUE_KINDS:
        raise ValidationError(f"unknown issue {issue!r}",
                              code="bad_issue_kind")
    with transaction(conn):
        driver = load(conn, "customer", customer_id)
        live = conn.execute(
            "SELECT id FROM assistance_cases WHERE customer_id = ?"
            " AND status IN ('open', 'dispatched')",
            (customer_id,)).fetchone()
        if live is not None:
            raise StateError("driver already has a live case",
                             code="case_already_open")
        linked_site_id = None
        if site_id is not None:
            linked = load(conn, "site", site_id)
            linked_site_id = as_int(linked, "id")
        return insert(conn, "assistance_case", actor,
                      customer_id=as_int(driver, "id"),
                      site_id=linked_site_id, status="open",
                      issue=issue, opened_on=opened_on.isoformat())


def dispatch_provider(conn: sqlite3.Connection, case_id: int, *,
                      actor: str, provider: str,
                      dispatched_on: date) -> Record:
    """Dispatch a provider to an open case."""
    named_provider = require_text(provider,
                                  "a dispatch names its provider",
                                  code="blank_provider")
    with transaction(conn):
        case = load(conn, "assistance_case", case_id)
        require_status(case, "assistance_case", ("open",),
                       "dispatch to")
        dispatch = insert(conn, "assistance_dispatch", actor,
                          assistance_case_id=case_id,
                          provider=named_provider,
                          dispatched_on=dispatched_on.isoformat())
        apply(conn, "assistance_case", case_id, actor,
              status="dispatched")
        return dispatch


def resolve_case(conn: sqlite3.Connection, case_id: int, *,
                 actor: str, resolved_on: date,
                 response_minutes: int, cost_cents: int = 0) -> Record:
    """Resolve a case, recording response time and cost."""
    if response_minutes < 0:
        raise ValidationError("response must not be negative",
                              code="bad_response_minutes")
    if cost_cents < 0:
        raise ValidationError("cost must not be negative",
                              code="bad_case_cost")
    with transaction(conn):
        case = load(conn, "assistance_case", case_id)
        require_status(case, "assistance_case",
                       ("open", "dispatched"), "resolve")
        if cost_cents:
            conn.execute(
                "UPDATE assistance_dispatches SET cost_cents = ?"
                " WHERE assistance_case_id = ?",
                (cost_cents, case_id))
        return apply(conn, "assistance_case", case_id, actor,
                     status="resolved",
                     resolved_on=resolved_on.isoformat(),
                     response_minutes=response_minutes)


def roadside_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Cases, response times and SLA attainment in a period."""
    case_period = checked_period(start, end)
    cases = conn.execute(
        "SELECT issue, status, COUNT(*) AS n,"
        " COALESCE(SUM(response_minutes), 0) AS minutes,"
        " SUM(CASE WHEN response_minutes <= ? THEN 1 ELSE 0 END)"
        " AS within_sla FROM assistance_cases"
        " WHERE opened_on >= ? AND opened_on <= ?"
        " GROUP BY issue, status",
        (SLA_MINUTES, case_period[0], case_period[1])).fetchall()
    resolved = [row for row in cases if row["status"] == "resolved"]
    resolved_count = sum(int(row["n"]) for row in resolved)
    return {"period": case_period,
            "case_count": sum(int(row["n"]) for row in cases),
            "resolved_count": resolved_count,
            "mean_response_minutes": round_ratio(
                sum(int(row["minutes"]) for row in resolved),
                resolved_count) if resolved_count else 0,
            "sla_permille": permille_of(
                sum(int(row["within_sla"] or 0) for row in resolved),
                resolved_count)}
