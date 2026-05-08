"""Flag operations: flagpoles and replacements."""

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
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_flags import FLAG_KINDS, REPLACEMENT_REASONS
from voltline.store import Record, transaction


def register_pole(conn: sqlite3.Connection, *, actor: str,
                  site_id: int, location: str, height_m: int,
                  current_flag: str) -> Record:
    """Register a flagpole."""
    if current_flag not in FLAG_KINDS:
        raise ValidationError(f"unknown flag kind {current_flag!r}",
                              code="bad_flag_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "flagpole", actor,
                      site_id=as_int(site, "id"),
                      location=require_text(
                          location, "a pole names its location",
                          code="blank_pole_location"),
                      status="sound", height_m=height_m,
                      current_flag=current_flag)


def replace_flag(conn: sqlite3.Connection, pole_id: int, *,
                 actor: str, reason: str, new_flag: str,
                 replaced_on: date, cost_cents: int) -> Record:
    """Replace the flag on a pole."""
    if reason not in REPLACEMENT_REASONS:
        raise ValidationError(f"unknown reason {reason!r}",
                              code="bad_replacement_reason")
    if new_flag not in FLAG_KINDS:
        raise ValidationError(f"unknown flag kind {new_flag!r}",
                              code="bad_flag_kind")
    with transaction(conn):
        load(conn, "flagpole", pole_id)
        replacement = insert(conn, "flag_replacement", actor,
                             flagpole_id=pole_id, reason=reason,
                             new_flag=new_flag,
                             replaced_on=replaced_on.isoformat(),
                             cost_cents=cost_cents)
        apply(conn, "flagpole", pole_id, actor,
              current_flag=new_flag, status="sound")
        return replacement


def flags_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Poles sound and replacements in a period."""
    flags_period = checked_period(start, end)
    poles = conn.execute(
        "SELECT status, COUNT(*) AS n FROM flagpoles"
        " GROUP BY status").fetchall()
    replacements = conn.execute(
        "SELECT reason, COUNT(*) AS n, SUM(cost_cents) AS cost"
        " FROM flag_replacements WHERE replaced_on >= ?"
        " AND replaced_on <= ? GROUP BY reason",
        (flags_period[0], flags_period[1])).fetchall()
    total = sum(int(row["n"]) for row in poles)
    return {"period": flags_period, "pole_count": total,
            "sound_permille": permille_of(
                sum(int(row["n"]) for row in poles
                    if row["status"] == "sound"), total),
            "replacement_count": sum(int(row["n"])
                                     for row in replacements),
            "cost_cents": sum(int(row["cost"])
                              for row in replacements)}
