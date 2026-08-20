"""Furniture operations: outdoor items and repairs."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report, move_record, period_trend
from voltline.specs_furniture import ITEM_KINDS, REPAIR_KINDS
from voltline.store import Record


def register_item(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    location: str,
    kind: str,
    installed_on: date,
) -> Record:
    """Register an outdoor furniture item."""
    require_choice(kind, ITEM_KINDS, "item kind", code="bad_item_kind")
    return create_child(
        conn,
        actor,
        "outdoor_item",
        "site",
        site_id,
        "site_id",
        location=require_text(location, "an item names its location", code="blank_item_location"),
        kind=kind,
        status="sound",
        installed_on=installed_on.isoformat(),
    )


def report_damage(conn: sqlite3.Connection, item_id: int, *, actor: str) -> Record:
    """Mark an outdoor item damaged."""
    return move_record(
        conn, "outdoor_item", item_id, actor, ("sound",), "damaged", verb="report damage on"
    )


def repair_item(
    conn: sqlite3.Connection,
    item_id: int,
    *,
    actor: str,
    kind: str,
    repaired_on: date,
    cost_cents: int,
) -> Record:
    """Repair an outdoor item."""
    require_choice(kind, REPAIR_KINDS, "repair kind", code="bad_repair_kind")
    return create_child(
        conn,
        actor,
        "item_repair",
        "outdoor_item",
        item_id,
        "outdoor_item_id",
        {"status": "sound"},
        kind=kind,
        repaired_on=repaired_on.isoformat(),
        cost_cents=cost_cents,
    )


def furniture_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Items sound and repair cost in a period."""
    return family_report(
        conn,
        start,
        end,
        "outdoor_item",
        "item_repair",
        child_group="kind",
        child_date="repaired_on",
        count_key="item_count",
        good_status="sound",
        permille_key="sound_permille",
        child_count_key="repair_count",
        child_sums=(("repair_cost_cents", "cost_cents"),),
    )


def furniture_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Furniture trend against the previous equal period.

    The furniture metrics for ``start``..``end`` beside the equal
    window before it, one delta per furniture metric.
    """
    return period_trend(conn, start, end, furniture_report)
