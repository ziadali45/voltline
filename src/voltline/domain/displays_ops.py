"""Display operations: status displays and updates."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    checked_period,
    load,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_total,
)
from voltline.domain.family import create_child, period_trend, refuse_invalid
from voltline.queries import grouped_rows
from voltline.specs_displays import DISPLAY_KINDS, DISPLAY_STATUSES
from voltline.store import Record, transaction


def _require_brightness(brightness_pct: int) -> None:
    refuse_invalid(not 0 <= brightness_pct <= 100, "brightness is a percent",
                code="bad_brightness")


def register_display(conn: sqlite3.Connection, *, actor: str, site_id: int, kind: str,
                     location: str, installed_on: date, brightness_pct: int) -> Record:
    """Register a status display."""
    require_choice(kind, DISPLAY_KINDS, "display kind", code="bad_display_kind")
    _require_brightness(brightness_pct)
    return create_child(conn, actor, "info_display", "site", site_id, "site_id", kind=kind,
                        status="live",
                        location=require_text(location, "a display names its spot",
                                              code="blank_location"),
                        installed_on=installed_on.isoformat(), brightness_pct=brightness_pct)


def set_display_status(conn: sqlite3.Connection, display_id: int, *, actor: str,
                       new_status: str) -> Record:
    """Set a display live, blank, fault or off."""
    require_choice(new_status, DISPLAY_STATUSES, "display status", code="bad_display_status")
    with transaction(conn):
        load(conn, "info_display", display_id)
        return apply(conn, "info_display", display_id, actor, status=new_status)


def update_display(conn: sqlite3.Connection, display_id: int, *, actor: str, outcome: str,
                   updated_on: date) -> Record:
    """Push content to a display."""
    require_choice(outcome, ("shown", "failed"), "update outcome", code="bad_update_outcome")
    return create_child(conn, actor, "display_update", "info_display", display_id,
                        "info_display_id", outcome=outcome,
                        updated_on=updated_on.isoformat())


def displays_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Displays live and update success in a period."""
    period = checked_period(start, end)
    displays = grouped_rows(conn, "info_display", "status")
    updates = grouped_rows(conn, "display_update", "outcome", date_field="updated_on",
                           period=period)
    total = rows_total(displays)
    updates_total = rows_total(updates)
    return {"period": period, "display_count": total,
            "live_permille": permille_of(rows_share(displays, "status", "live"), total),
            "update_count": updates_total,
            "shown_permille": permille_of(rows_share(updates, "outcome", "shown"),
                                          updates_total)}


def set_brightness(conn: sqlite3.Connection, display_id: int, *, actor: str,
                   brightness_pct: int) -> Record:
    """Set display brightness for daylight conditions."""
    _require_brightness(brightness_pct)
    with transaction(conn):
        load(conn, "info_display", display_id)
        return apply(conn, "info_display", display_id, actor, brightness_pct=brightness_pct)


def displays_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Displays trend against the previous equal period.

    The displays metrics for ``start``..``end`` beside the equal
    window before it, one delta per displays metric.
    """
    return period_trend(conn, start, end, displays_report)
