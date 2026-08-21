"""Pest operations: visits, findings, clearance."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    checked_period,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, move_record
from voltline.queries import grouped_rows
from voltline.specs_pest import PEST_KINDS
from voltline.store import Record


def schedule_visit(conn: sqlite3.Connection, *, actor: str, site_id: int, provider: str,
                   visit_on: date) -> Record:
    """Schedule a pest control visit."""
    return create_child(conn, actor, "pest_visit", "site", site_id, "site_id",
                        provider=require_text(provider, "a visit names its provider",
                                              code="blank_provider"),
                        status="scheduled", visit_on=visit_on.isoformat(),
                        stations_checked=0)


def complete_visit(conn: sqlite3.Connection, visit_id: int, *, actor: str,
                   stations_checked: int) -> Record:
    """Complete a pest visit with stations checked."""
    return move_record(conn, "pest_visit", visit_id, actor, ("scheduled",), "done",
                       f"cannot complete pest_visit {visit_id} while it is"
                       " {status} (allowed: scheduled)", code="invalid_state",
                       stations_checked=stations_checked)


def log_finding(conn: sqlite3.Connection, *, actor: str, site_id: int, kind: str,
                found_on: date) -> Record:
    """Log a pest finding at a site."""
    require_choice(kind, PEST_KINDS, "pest kind", code="bad_pest_kind")
    return create_child(conn, actor, "pest_finding", "site", site_id, "site_id",
                        kind=kind, status="open", found_on=found_on.isoformat())


def clear_finding(conn: sqlite3.Connection, finding_id: int, *, actor: str,
                  cleared_on: date) -> Record:
    """Clear a pest finding after treatment."""
    return move_record(conn, "pest_finding", finding_id, actor, ("open", "treated"),
                       "cleared",
                       f"cannot clear pest_finding {finding_id} while it is"
                       " {status} (allowed: open, treated)", code="invalid_state",
                       cleared_on=cleared_on.isoformat())


def pest_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Visits and finding clearance in a period."""
    pest_period = checked_period(start, end)
    visits = grouped_rows(conn, "pest_visit", "status", date_field="visit_on",
                          period=pest_period, sums=("stations_checked",))
    findings = grouped_rows(conn, "pest_finding", "status", date_field="found_on",
                            period=pest_period)
    done = [row for row in visits if row["status"] == "done"]
    return {"period": pest_period, "visit_count": rows_total(visits),
            "stations_checked": rows_sum(done, "stations_checked"),
            "finding_count": rows_total(findings),
            "cleared_permille": permille_of(rows_share(findings, "status", "cleared"),
                                            rows_total(findings))}
