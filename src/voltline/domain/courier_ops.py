"""Courier operations: booking, attempts, delivery."""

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
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
from voltline.specs_courier import SERVICE_LEVELS
from voltline.store import Record, transaction

LEVEL_RATES = {"standard": 500, "express": 900, "same_day": 1_600}
PER_KG_CENTS = 120


def parcel_cost(service_level: str, weight_grams: int) -> int:
    """Courier cost: base rate plus per-kilo charge."""
    kilos = round_ratio(weight_grams, 1_000)
    return LEVEL_RATES[service_level] + PER_KG_CENTS * max(kilos, 1)


def book_parcel(conn: sqlite3.Connection, *, actor: str,
                site_id: int, tracking_code: str,
                destination: str, service_level: str,
                weight_grams: int, booked_on: date) -> Record:
    """Book a courier parcel."""
    if service_level not in SERVICE_LEVELS:
        raise ValidationError(f"unknown service level {service_level!r}",
                              code="bad_service_level")
    if weight_grams < 1:
        raise ValidationError("weight must be positive",
                              code="bad_parcel_weight")
    named_tracking = require_text(tracking_code,
                                  "a parcel needs its tracking code",
                                  code="blank_tracking_code")
    with transaction(conn):
        site = load(conn, "site", site_id)
        clash = conn.execute(
            "SELECT id FROM parcels WHERE tracking_code = ?",
            (named_tracking,)).fetchone()
        if clash is not None:
            raise StateError("tracking code already used",
                             code="tracking_code_taken")
        return insert(conn, "parcel", actor,
                      site_id=as_int(site, "id"),
                      tracking_code=named_tracking,
                      destination=require_text(
                          destination, "a parcel names its destination",
                          code="blank_destination"),
                      service_level=service_level, status="booked",
                      weight_grams=weight_grams,
                      cost_cents=parcel_cost(service_level,
                                             weight_grams),
                      booked_on=booked_on.isoformat())


def attempt_delivery(conn: sqlite3.Connection, parcel_id: int, *,
                     actor: str, attempted_on: date,
                     outcome: str) -> Record:
    """Record a delivery attempt; success delivers the parcel."""
    with transaction(conn):
        parcel = load(conn, "parcel", parcel_id)
        require_status(parcel, "parcel",
                       ("booked", "in_transit"), "attempt delivery of")
        attempt = insert(conn, "delivery_attempt", actor,
                         parcel_id=parcel_id,
                         attempted_on=attempted_on.isoformat(),
                         outcome=require_text(
                             outcome, "an attempt records its outcome",
                             code="blank_attempt_outcome"))
        if outcome == "delivered":
            apply(conn, "parcel", parcel_id, actor,
                  status="delivered",
                  delivered_on=attempted_on.isoformat())
        else:
            apply(conn, "parcel", parcel_id, actor,
                  status="in_transit")
        return attempt


def courier_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Parcels, delivery rate and cost in a period."""
    parcel_period = checked_period(start, end)
    parcels = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(cost_cents) AS cents"
        " FROM parcels WHERE booked_on >= ? AND booked_on <= ?"
        " GROUP BY status",
        (parcel_period[0], parcel_period[1])).fetchall()
    total = sum(int(row["n"]) for row in parcels)
    delivered = sum(int(row["n"]) for row in parcels
                    if row["status"] == "delivered")
    return {"period": parcel_period, "parcel_count": total,
            "delivered_permille": permille_of(delivered, total),
            "cost_cents": sum(int(row["cents"]) for row in parcels)}
