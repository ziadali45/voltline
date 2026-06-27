"""Asbestos operations: register, surveys, removal."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    checked_period,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, move_record, period_trend
from voltline.queries import grouped_rows
from voltline.specs_asbestos import RISK_RATINGS, SURVEY_KINDS
from voltline.store import Record

REINSPECT_DAYS = {"low": 365, "medium": 182, "high": 90}


def register_entry(conn: sqlite3.Connection, *, actor: str, site_id: int, location: str,
                   material: str, risk: str, identified_on: date) -> Record:
    """Register an asbestos material."""
    require_choice(risk, RISK_RATINGS, "risk rating", code="bad_risk_rating")
    return create_child(conn, actor, "asbestos_entry", "site", site_id, "site_id",
                        location=require_text(location, "an entry names its location",
                                              code="blank_location"),
                        material=require_text(material, "an entry names its material",
                                              code="blank_material"),
                        risk=risk, status="present", identified_on=identified_on.isoformat(),
                        reinspect_on=(identified_on + timedelta(
                            days=REINSPECT_DAYS[risk])).isoformat())


def remove_entry(conn: sqlite3.Connection, entry_id: int, *, actor: str) -> Record:
    """Mark a registered material removed."""
    return move_record(conn, "asbestos_entry", entry_id, actor, ("present", "encapsulated"),
                       "removed",
                       verb="remove")


def record_survey(conn: sqlite3.Connection, *, actor: str, site_id: int, kind: str,
                  surveyor: str, surveyed_on: date, samples: int) -> Record:
    """Record an asbestos survey."""
    require_choice(kind, SURVEY_KINDS, "survey kind", code="bad_survey_kind")
    return create_child(conn, actor, "asbestos_survey", "site", site_id, "site_id",
                        kind=kind,
                        surveyor=require_text(surveyor, "a survey names its surveyor",
                                              code="blank_surveyor"),
                        surveyed_on=surveyed_on.isoformat(), samples=samples)


def asbestos_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Register entries by risk and surveys in a period."""
    register_period = checked_period(start, end)
    entries = grouped_rows(conn, "asbestos_entry", "status", date_field="identified_on",
                           period=register_period)
    present = grouped_rows(conn, "asbestos_entry", "risk", date_field="identified_on",
                           period=register_period, filters={"status": "present"})
    surveys = grouped_rows(conn, "asbestos_survey", "kind", date_field="surveyed_on",
                           period=register_period, sums=("samples",))
    total = rows_total(entries)
    return {"period": register_period, "entry_count": total,
            "high_risk_permille": permille_of(rows_share(present, "risk", "high"), total),
            "survey_count": rows_total(surveys), "samples": rows_sum(surveys, "samples")}


def asbestos_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Asbestos trend against the previous equal period.

    The asbestos metrics for ``start``..``end`` beside the equal
    window before it, one delta per asbestos metric.
    """
    return period_trend(conn, start, end, asbestos_report)
