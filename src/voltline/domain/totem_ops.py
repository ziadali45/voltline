"""Totem operations: price totems and display updates."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report
from voltline.specs_totem import DISPLAY_KINDS, UPDATE_REASONS
from voltline.store import Record


def register_totem(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    location: str,
    display: str,
    displayed_cents_per_kwh: int,
    installed_on: date,
) -> Record:
    """Register a price totem."""
    require_choice(display, DISPLAY_KINDS, "display kind", code="bad_display_kind")
    return create_child(
        conn,
        actor,
        "price_totem",
        "site",
        site_id,
        "site_id",
        location=require_text(location, "a totem names its location", code="blank_totem_location"),
        display=display,
        status="working",
        displayed_cents_per_kwh=displayed_cents_per_kwh,
        installed_on=installed_on.isoformat(),
    )


def update_totem(
    conn: sqlite3.Connection,
    totem_id: int,
    *,
    actor: str,
    reason: str,
    new_cents_per_kwh: int,
    updated_on: date,
) -> Record:
    """Update a totem display price."""
    require_choice(reason, UPDATE_REASONS, "update reason", code="bad_update_reason")
    return create_child(
        conn,
        actor,
        "totem_update",
        "price_totem",
        totem_id,
        "price_totem_id",
        {"displayed_cents_per_kwh": new_cents_per_kwh, "status": "working"},
        reason=reason,
        new_cents_per_kwh=new_cents_per_kwh,
        updated_on=updated_on.isoformat(),
    )


def totem_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Totems working and updates in a period."""
    return family_report(
        conn,
        start,
        end,
        "price_totem",
        "totem_update",
        child_group="reason",
        child_date="updated_on",
        count_key="totem_count",
        good_status="working",
        permille_key="working_permille",
        child_count_key="update_count",
    )
