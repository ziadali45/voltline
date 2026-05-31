"""Display operations: status displays and updates."""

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
from voltline.specs_displays import DISPLAY_KINDS, DISPLAY_STATUSES
from voltline.store import Record, transaction


def register_display(conn: sqlite3.Connection, *, actor: str,
                     site_id: int, kind: str, location: str,
                     installed_on: date,
                     brightness_pct: int) -> Record:
    """Register a status display."""
    if kind not in DISPLAY_KINDS:
        raise ValidationError(f"unknown display kind {kind!r}",
                              code="bad_display_kind")
    if not 0 <= brightness_pct <= 100:
        raise ValidationError("brightness is a percent",
                              code="bad_brightness")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "info_display", actor,
                      site_id=as_int(site, "id"), kind=kind, status="live",
                      location=require_text(
                          location, "a display names its spot",
                          code="blank_location"), installed_on=installed_on.isoformat(),
                      brightness_pct=brightness_pct)


def set_display_status(conn: sqlite3.Connection, display_id: int, *,
                       actor: str, new_status: str) -> Record:
    """Set a display live, blank, fault or off."""
    if new_status not in DISPLAY_STATUSES:
        raise ValidationError(
            f"unknown display status {new_status!r}",
            code="bad_display_status")
    with transaction(conn):
        load(conn, "info_display", display_id)
        return apply(conn, "info_display", display_id, actor,
                     status=new_status)


def update_display(conn: sqlite3.Connection, display_id: int, *,
                   actor: str, outcome: str,
                   updated_on: date) -> Record:
    """Push content to a display."""
    if outcome not in ("shown", "failed"):
        raise ValidationError(f"unknown update outcome {outcome!r}",
                              code="bad_update_outcome")
    with transaction(conn):
        load(conn, "info_display", display_id)
        return insert(conn, "display_update", actor,
                      info_display_id=display_id, outcome=outcome,
                      updated_on=updated_on.isoformat())


def displays_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Displays live and update success in a period."""
    displays_period = checked_period(start, end)
    displays = conn.execute(
        "SELECT status, COUNT(*) AS n FROM info_displays"
        " GROUP BY status").fetchall()
    updates = conn.execute(
        "SELECT outcome, COUNT(*) AS n FROM display_updates"
        " WHERE updated_on >= ? AND updated_on <= ?" " GROUP BY outcome",
        (displays_period[0], displays_period[1])).fetchall()
    total = sum(int(row["n"]) for row in displays)
    shown = sum(int(row["n"]) for row in updates
                if row["outcome"] == "shown")
    updates_total = sum(int(row["n"]) for row in updates)
    return {"period": displays_period, "display_count": total,
            "live_permille": permille_of(
                sum(int(row["n"]) for row in displays
                    if row["status"] == "live"), total),
            "update_count": updates_total,
            "shown_permille": permille_of(shown, updates_total)}


def set_brightness(conn: sqlite3.Connection, display_id: int, *,
                   actor: str, brightness_pct: int) -> Record:
    """Set display brightness for daylight conditions."""
    if not 0 <= brightness_pct <= 100:
        raise ValidationError("brightness is a percent",
                              code="bad_brightness")
    with transaction(conn):
        load(conn, "info_display", display_id)
        return apply(conn, "info_display", display_id, actor,
                     brightness_pct=brightness_pct)
