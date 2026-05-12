"""Totem operations: price totems and display updates."""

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
from voltline.specs_totem import DISPLAY_KINDS, UPDATE_REASONS
from voltline.store import Record, transaction


def register_totem(conn: sqlite3.Connection, *, actor: str,
                   site_id: int, location: str, display: str,
                   displayed_cents_per_kwh: int,
                   installed_on: date) -> Record:
    """Register a price totem."""
    if display not in DISPLAY_KINDS:
        raise ValidationError(f"unknown display kind {display!r}",
                              code="bad_display_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "price_totem", actor,
                      site_id=as_int(site, "id"),
                      location=require_text(
                          location, "a totem names its location",
                          code="blank_totem_location"),
                      display=display, status="working",
                      displayed_cents_per_kwh=(
                          displayed_cents_per_kwh),
                      installed_on=installed_on.isoformat())


def update_totem(conn: sqlite3.Connection, totem_id: int, *,
                 actor: str, reason: str,
                 new_cents_per_kwh: int,
                 updated_on: date) -> Record:
    """Update a totem display price."""
    if reason not in UPDATE_REASONS:
        raise ValidationError(f"unknown update reason {reason!r}",
                              code="bad_update_reason")
    with transaction(conn):
        load(conn, "price_totem", totem_id)
        update = insert(conn, "totem_update", actor,
                        price_totem_id=totem_id, reason=reason,
                        new_cents_per_kwh=new_cents_per_kwh,
                        updated_on=updated_on.isoformat())
        apply(conn, "price_totem", totem_id, actor,
              displayed_cents_per_kwh=new_cents_per_kwh,
              status="working")
        return update


def totem_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Totems working and updates in a period."""
    totem_period = checked_period(start, end)
    totems = conn.execute(
        "SELECT status, COUNT(*) AS n FROM price_totems"
        " GROUP BY status").fetchall()
    updates = conn.execute(
        "SELECT reason, COUNT(*) AS n FROM totem_updates"
        " WHERE updated_on >= ? AND updated_on <= ?"
        " GROUP BY reason",
        (totem_period[0], totem_period[1])).fetchall()
    total = sum(int(row["n"]) for row in totems)
    return {"period": totem_period, "totem_count": total,
            "working_permille": permille_of(
                sum(int(row["n"]) for row in totems
                    if row["status"] == "working"), total),
            "update_count": sum(int(row["n"]) for row in updates)}
