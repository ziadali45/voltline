"""Roadside operations: cases, dispatch, resolution, SLA."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    load,
    permille_of,
    require_choice,
    require_text,
    rows_total,
)
from voltline.domain.family import create_child, grouped_sum, load_in_status, refuse_when
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.specs_roadside import ISSUE_KINDS
from voltline.store import Record, transaction

SLA_MINUTES = 60


def open_case(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    issue: str,
    opened_on: date,
    site_id: int | None = None,
) -> Record:
    """Open a roadside assistance case."""
    require_choice(issue, ISSUE_KINDS, "issue", code="bad_issue_kind")
    with transaction(conn):
        load(conn, "customer", customer_id)
        live = conn.execute(
            "SELECT id FROM assistance_cases WHERE customer_id = ?"
            " AND status IN ('open', 'dispatched')",
            (customer_id,),
        ).fetchone()
        refuse_when(live is not None, "driver already has a live case", code="case_already_open")
        linked_site_id = as_int(load(conn, "site", site_id), "id") if site_id is not None else None
        return create_child(
            conn,
            actor,
            "assistance_case",
            "customer",
            customer_id,
            "customer_id",
            site_id=linked_site_id,
            status="open",
            issue=issue,
            opened_on=opened_on.isoformat(),
        )


def dispatch_provider(
    conn: sqlite3.Connection, case_id: int, *, actor: str, provider: str, dispatched_on: date
) -> Record:
    """Dispatch a provider to an open case."""
    named_provider = require_text(provider, "a dispatch names its provider", code="blank_provider")
    with transaction(conn):
        load_in_status(
            conn,
            "assistance_case",
            case_id,
            ("open",),
            f"cannot dispatch to assistance_case {case_id} while it is {{status}} (allowed: open)",
            code="invalid_state",
        )
        return create_child(
            conn,
            actor,
            "assistance_dispatch",
            "assistance_case",
            case_id,
            "assistance_case_id",
            {"status": "dispatched"},
            provider=named_provider,
            dispatched_on=dispatched_on.isoformat(),
        )


def resolve_case(
    conn: sqlite3.Connection,
    case_id: int,
    *,
    actor: str,
    resolved_on: date,
    response_minutes: int,
    cost_cents: int = 0,
) -> Record:
    """Resolve a case, recording response time and cost."""
    refuse_when(
        response_minutes < 0,
        "response must not be negative",
        code="bad_response_minutes",
        error=ValidationError,
    )
    refuse_when(
        cost_cents < 0, "cost must not be negative", code="bad_case_cost", error=ValidationError
    )
    with transaction(conn):
        load_in_status(
            conn,
            "assistance_case",
            case_id,
            ("open", "dispatched"),
            f"cannot resolve assistance_case {case_id} while it is"
            " {status} (allowed: open, dispatched)",
            code="invalid_state",
        )
        if cost_cents:
            conn.execute(
                "UPDATE assistance_dispatches SET cost_cents = ? WHERE assistance_case_id = ?",
                (cost_cents, case_id),
            )
        return apply(
            conn,
            "assistance_case",
            case_id,
            actor,
            status="resolved",
            resolved_on=resolved_on.isoformat(),
            response_minutes=response_minutes,
        )


def roadside_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Cases, response times and SLA attainment in a period."""
    period = checked_period(start, end)
    cases = conn.execute(
        "SELECT issue, status, COUNT(*) AS n,"
        " COALESCE(SUM(response_minutes), 0) AS minutes,"
        " SUM(CASE WHEN response_minutes <= ? THEN 1 ELSE 0 END) AS within_sla"
        " FROM assistance_cases WHERE opened_on >= ? AND opened_on <= ?"
        " GROUP BY issue, status",
        (SLA_MINUTES, period[0], period[1]),
    ).fetchall()
    resolved_count = sum(int(row["n"]) for row in cases if row["status"] == "resolved")
    return {
        "period": period,
        "case_count": rows_total(cases),
        "resolved_count": resolved_count,
        "mean_response_minutes": round_ratio(
            grouped_sum(cases, "status", "resolved", "minutes"), resolved_count
        )
        if resolved_count
        else 0,
        "sla_permille": permille_of(
            grouped_sum(cases, "status", "resolved", "within_sla"), resolved_count
        ),
    }
