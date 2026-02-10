"""Lighting operations: fittings, failures, replacements."""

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
from voltline.specs_lighting import LAMP_KINDS, REPLACEMENT_REASONS
from voltline.store import Record, transaction


def register_luminaire(conn: sqlite3.Connection, *, actor: str,
                       site_id: int, label: str, lamp: str,
                       watts: int, installed_on: date) -> Record:
    """Register a light fitting."""
    if lamp not in LAMP_KINDS:
        raise ValidationError(f"unknown lamp kind {lamp!r}",
                              code="bad_lamp_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "luminaire", actor,
                      site_id=as_int(site, "id"),
                      label=require_text(
                          label, "a fitting carries a label",
                          code="blank_fitting_label"),
                      lamp=lamp, status="working", watts=watts,
                      installed_on=installed_on.isoformat())


def report_failure(conn: sqlite3.Connection, luminaire_id: int, *,
                   actor: str) -> Record:
    """Mark a fitting failed."""
    with transaction(conn):
        fitting = load(conn, "luminaire", luminaire_id)
        require_status(fitting, "luminaire", ("working",),
                       "report a failure on")
        return apply(conn, "luminaire", luminaire_id, actor,
                     status="failed")


def replace_lamp(conn: sqlite3.Connection, luminaire_id: int, *,
                 actor: str, reason: str, new_lamp: str,
                 replaced_on: date) -> Record:
    """Replace a lamp and return the fitting to working."""
    if reason not in REPLACEMENT_REASONS:
        raise ValidationError(f"unknown reason {reason!r}",
                              code="bad_replacement_reason")
    if new_lamp not in LAMP_KINDS:
        raise ValidationError(f"unknown lamp kind {new_lamp!r}",
                              code="bad_lamp_kind")
    with transaction(conn):
        load(conn, "luminaire", luminaire_id)
        replacement = insert(conn, "lamp_replacement", actor,
                             luminaire_id=luminaire_id,
                             reason=reason, new_lamp=new_lamp,
                             replaced_on=replaced_on.isoformat())
        apply(conn, "luminaire", luminaire_id, actor,
              status="working", lamp=new_lamp)
        return replacement


def lighting_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fittings working, load and replacements in a period."""
    lighting_period = checked_period(start, end)
    fittings = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(watts) AS watts"
        " FROM luminaires GROUP BY status").fetchall()
    replacements = conn.execute(
        "SELECT reason, COUNT(*) AS n FROM lamp_replacements"
        " WHERE replaced_on >= ? AND replaced_on <= ?"
        " GROUP BY reason",
        (lighting_period[0], lighting_period[1])).fetchall()
    total = sum(int(row["n"]) for row in fittings)
    return {"period": lighting_period, "fitting_count": total,
            "working_permille": permille_of(
                sum(int(row["n"]) for row in fittings
                    if row["status"] == "working"), total),
            "connected_watts": sum(int(row["watts"])
                                   for row in fittings),
            "replacement_count": sum(int(row["n"])
                                     for row in replacements)}
