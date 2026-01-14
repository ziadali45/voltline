"""Asbestos operations: register, surveys, removal."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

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
from voltline.specs_asbestos import RISK_RATINGS, SURVEY_KINDS
from voltline.store import Record, transaction

REINSPECT_DAYS = {"low": 365, "medium": 182, "high": 90}


def register_entry(conn: sqlite3.Connection, *, actor: str,
                   site_id: int, location: str, material: str,
                   risk: str, identified_on: date) -> Record:
    """Register an asbestos material."""
    if risk not in RISK_RATINGS:
        raise ValidationError(f"unknown risk rating {risk!r}",
                              code="bad_risk_rating")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "asbestos_entry", actor,
                      site_id=as_int(site, "id"),
                      location=require_text(
                          location, "an entry names its location",
                          code="blank_location"),
                      material=require_text(
                          material, "an entry names its material",
                          code="blank_material"),
                      risk=risk, status="present",
                      identified_on=identified_on.isoformat(),
                      reinspect_on=(identified_on + timedelta(
                          days=REINSPECT_DAYS[risk])).isoformat())


def remove_entry(conn: sqlite3.Connection, entry_id: int, *,
                 actor: str) -> Record:
    """Mark a registered material removed."""
    with transaction(conn):
        entry = load(conn, "asbestos_entry", entry_id)
        require_status(entry, "asbestos_entry",
                       ("present", "encapsulated"), "remove")
        return apply(conn, "asbestos_entry", entry_id, actor,
                     status="removed")


def record_survey(conn: sqlite3.Connection, *, actor: str,
                  site_id: int, kind: str, surveyor: str,
                  surveyed_on: date, samples: int) -> Record:
    """Record an asbestos survey."""
    if kind not in SURVEY_KINDS:
        raise ValidationError(f"unknown survey kind {kind!r}",
                              code="bad_survey_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "asbestos_survey", actor,
                      site_id=as_int(site, "id"), kind=kind,
                      surveyor=require_text(
                          surveyor, "a survey names its surveyor",
                          code="blank_surveyor"),
                      surveyed_on=surveyed_on.isoformat(),
                      samples=samples)


def asbestos_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Register entries by risk and surveys in a period."""
    register_period = checked_period(start, end)
    entries = conn.execute(
        "SELECT risk, status, COUNT(*) AS n FROM asbestos_entries"
        " WHERE identified_on >= ? AND identified_on <= ?"
        " GROUP BY risk, status",
        (register_period[0], register_period[1])).fetchall()
    surveys = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(samples), 0) AS samples"
        " FROM asbestos_surveys WHERE surveyed_on >= ?"
        " AND surveyed_on <= ?",
        (register_period[0], register_period[1])).fetchone()
    total = sum(int(row["n"]) for row in entries)
    return {"period": register_period, "entry_count": total,
            "high_risk_permille": permille_of(
                sum(int(row["n"]) for row in entries
                    if row["risk"] == "high"
                    and row["status"] == "present"), total),
            "survey_count": int(surveys["n"]),
            "samples": int(surveys["samples"])}
