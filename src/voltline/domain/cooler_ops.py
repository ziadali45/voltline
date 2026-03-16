"""Cooler operations: water coolers and deliveries."""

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
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_cooler import COOLER_KINDS
from voltline.store import Record, transaction

SANITISE_INTERVAL_DAYS = 91


def register_cooler(conn: sqlite3.Connection, *, actor: str,
                    site_id: int, location: str, kind: str,
                    next_sanitise_on: date) -> Record:
    """Register a water cooler."""
    if kind not in COOLER_KINDS:
        raise ValidationError(f"unknown cooler kind {kind!r}",
                              code="bad_cooler_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "water_cooler", actor,
                      site_id=as_int(site, "id"),
                      location=require_text(
                          location, "a cooler names its location",
                          code="blank_cooler_location"),
                      kind=kind, status="in_service",
                      next_sanitise_on=(
                          next_sanitise_on.isoformat()),
                      bottles_in_stock=0)


def deliver_bottles(conn: sqlite3.Connection, cooler_id: int, *,
                    actor: str, bottles: int,
                    delivered_on: date) -> Record:
    """Deliver bottles and top up cooler stock."""
    with transaction(conn):
        cooler = load(conn, "water_cooler", cooler_id)
        delivery = insert(conn, "bottle_delivery", actor,
                          water_cooler_id=cooler_id,
                          bottles=bottles,
                          delivered_on=delivered_on.isoformat())
        apply(conn, "water_cooler", cooler_id, actor,
              bottles_in_stock=as_int(cooler,
                                      "bottles_in_stock")
              + bottles)
        return delivery


def sanitise_cooler(conn: sqlite3.Connection, cooler_id: int, *,
                    actor: str, sanitised_on: date) -> Record:
    """Sanitise a cooler and schedule the next visit."""
    with transaction(conn):
        load(conn, "water_cooler", cooler_id)
        return apply(conn, "water_cooler", cooler_id, actor,
                     status="in_service",
                     next_sanitise_on=(sanitised_on + timedelta(
                         days=SANITISE_INTERVAL_DAYS)).isoformat())


def cooler_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Coolers in service and bottles delivered in a period."""
    cooler_period = checked_period(start, end)
    coolers = conn.execute(
        "SELECT status, COUNT(*) AS n,"
        " SUM(bottles_in_stock) AS stock FROM water_coolers"
        " GROUP BY status").fetchall()
    deliveries = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(bottles), 0) AS bottles"
        " FROM bottle_deliveries WHERE delivered_on >= ?"
        " AND delivered_on <= ?",
        (cooler_period[0], cooler_period[1])).fetchone()
    total = sum(int(row["n"]) for row in coolers)
    return {"period": cooler_period, "cooler_count": total,
            "in_service_permille": permille_of(
                sum(int(row["n"]) for row in coolers
                    if row["status"] == "in_service"), total),
            "bottles_in_stock": sum(int(row["stock"])
                                    for row in coolers),
            "bottles_delivered": int(deliveries["bottles"])}
