"""Furniture operations: outdoor items and repairs."""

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
from voltline.specs_furniture import ITEM_KINDS, REPAIR_KINDS
from voltline.store import Record, transaction


def register_item(conn: sqlite3.Connection, *, actor: str,
                  site_id: int, location: str, kind: str,
                  installed_on: date) -> Record:
    """Register an outdoor furniture item."""
    if kind not in ITEM_KINDS:
        raise ValidationError(f"unknown item kind {kind!r}",
                              code="bad_item_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "outdoor_item", actor,
                      site_id=as_int(site, "id"),
                      location=require_text(
                          location, "an item names its location",
                          code="blank_item_location"),
                      kind=kind, status="sound",
                      installed_on=installed_on.isoformat())


def report_damage(conn: sqlite3.Connection, item_id: int, *,
                  actor: str) -> Record:
    """Mark an outdoor item damaged."""
    with transaction(conn):
        item = load(conn, "outdoor_item", item_id)
        require_status(item, "outdoor_item", ("sound",),
                       "report damage on")
        return apply(conn, "outdoor_item", item_id, actor,
                     status="damaged")


def repair_item(conn: sqlite3.Connection, item_id: int, *,
                actor: str, kind: str, repaired_on: date,
                cost_cents: int) -> Record:
    """Repair an outdoor item."""
    if kind not in REPAIR_KINDS:
        raise ValidationError(f"unknown repair kind {kind!r}",
                              code="bad_repair_kind")
    with transaction(conn):
        load(conn, "outdoor_item", item_id)
        repair = insert(conn, "item_repair", actor,
                        outdoor_item_id=item_id, kind=kind,
                        repaired_on=repaired_on.isoformat(),
                        cost_cents=cost_cents)
        apply(conn, "outdoor_item", item_id, actor,
              status="sound")
        return repair


def furniture_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Items sound and repair cost in a period."""
    furniture_period = checked_period(start, end)
    items = conn.execute(
        "SELECT status, COUNT(*) AS n FROM outdoor_items"
        " GROUP BY status").fetchall()
    repairs = conn.execute(
        "SELECT kind, COUNT(*) AS n, SUM(cost_cents) AS cost"
        " FROM item_repairs WHERE repaired_on >= ?"
        " AND repaired_on <= ? GROUP BY kind",
        (furniture_period[0], furniture_period[1])).fetchall()
    total = sum(int(row["n"]) for row in items)
    return {"period": furniture_period, "item_count": total,
            "sound_permille": permille_of(
                sum(int(row["n"]) for row in items
                    if row["status"] == "sound"), total),
            "repair_count": sum(int(row["n"]) for row in repairs),
            "repair_cost_cents": sum(int(row["cost"])
                                     for row in repairs)}
