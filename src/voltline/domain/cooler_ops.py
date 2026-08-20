"""Cooler operations: water coolers and deliveries."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import apply, as_int, load, require_choice, require_text
from voltline.domain.family import create_child, family_report, period_trend
from voltline.specs_cooler import COOLER_KINDS
from voltline.store import Record, transaction

SANITISE_INTERVAL_DAYS = 91


def register_cooler(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    location: str,
    kind: str,
    next_sanitise_on: date,
) -> Record:
    """Register a water cooler."""
    require_choice(kind, COOLER_KINDS, "cooler kind", code="bad_cooler_kind")
    return create_child(
        conn,
        actor,
        "water_cooler",
        "site",
        site_id,
        "site_id",
        location=require_text(
            location, "a cooler names its location", code="blank_cooler_location"
        ),
        kind=kind,
        status="in_service",
        next_sanitise_on=next_sanitise_on.isoformat(),
        bottles_in_stock=0,
    )


def deliver_bottles(
    conn: sqlite3.Connection, cooler_id: int, *, actor: str, bottles: int, delivered_on: date
) -> Record:
    """Deliver bottles and top up cooler stock."""
    cooler = load(conn, "water_cooler", cooler_id)
    return create_child(
        conn,
        actor,
        "bottle_delivery",
        "water_cooler",
        cooler_id,
        "water_cooler_id",
        {"bottles_in_stock": as_int(cooler, "bottles_in_stock") + bottles},
        bottles=bottles,
        delivered_on=delivered_on.isoformat(),
    )


def sanitise_cooler(
    conn: sqlite3.Connection, cooler_id: int, *, actor: str, sanitised_on: date
) -> Record:
    """Sanitise a cooler and schedule the next visit."""
    with transaction(conn):
        load(conn, "water_cooler", cooler_id)
        return apply(
            conn,
            "water_cooler",
            cooler_id,
            actor,
            status="in_service",
            next_sanitise_on=(sanitised_on + timedelta(days=SANITISE_INTERVAL_DAYS)).isoformat(),
        )


def cooler_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Coolers in service and bottles delivered in a period."""
    return family_report(
        conn,
        start,
        end,
        "water_cooler",
        "bottle_delivery",
        child_group="water_cooler_id",
        child_date="delivered_on",
        count_key="cooler_count",
        good_status="in_service",
        permille_key="in_service_permille",
        child_sums=(("bottles_delivered", "bottles"),),
        parent_sums=(("bottles_in_stock", "bottles_in_stock"),),
    )


def cooler_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Cooler trend against the previous equal period.

    The cooler metrics for ``start``..``end`` beside the equal
    window before it, one delta per cooler metric.
    """
    return period_trend(conn, start, end, cooler_report)
