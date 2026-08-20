"""Courier operations: booking, attempts, delivery."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    checked_period,
    load,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import (
    create_child,
    load_in_status,
    period_trend,
    refuse_invalid,
    require_unique,
)
from voltline.money import round_ratio
from voltline.queries import grouped_rows
from voltline.specs_courier import SERVICE_LEVELS
from voltline.store import Record, transaction

LEVEL_RATES = {"standard": 500, "express": 900, "same_day": 1_600}
PER_KG_CENTS = 120


def parcel_cost(service_level: str, weight_grams: int) -> int:
    """Courier cost: base rate plus per-kilo charge."""
    kilos = round_ratio(weight_grams, 1_000)
    return LEVEL_RATES[service_level] + PER_KG_CENTS * max(kilos, 1)


def book_parcel(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    tracking_code: str,
    destination: str,
    service_level: str,
    weight_grams: int,
    booked_on: date,
) -> Record:
    """Book a courier parcel."""
    require_choice(service_level, SERVICE_LEVELS, "service level", code="bad_service_level")
    refuse_invalid(weight_grams < 1, "weight must be positive", code="bad_parcel_weight")
    named_tracking = require_text(
        tracking_code, "a parcel needs its tracking code", code="blank_tracking_code"
    )
    with transaction(conn):
        load(conn, "site", site_id)
        require_unique(
            conn,
            "parcel",
            "tracking code already used",
            code="tracking_code_taken",
            tracking_code=named_tracking,
        )
        return create_child(
            conn,
            actor,
            "parcel",
            "site",
            site_id,
            "site_id",
            tracking_code=named_tracking,
            destination=require_text(
                destination, "a parcel names its destination", code="blank_destination"
            ),
            service_level=service_level,
            status="booked",
            weight_grams=weight_grams,
            cost_cents=parcel_cost(service_level, weight_grams),
            booked_on=booked_on.isoformat(),
        )


def attempt_delivery(
    conn: sqlite3.Connection, parcel_id: int, *, actor: str, attempted_on: date, outcome: str
) -> Record:
    """Record a delivery attempt; success delivers the parcel."""
    with transaction(conn):
        load_in_status(
            conn, "parcel", parcel_id, ("booked", "in_transit"), verb="attempt delivery of"
        )
        named_outcome = require_text(
            outcome, "an attempt records its outcome", code="blank_attempt_outcome"
        )
        updates: dict[str, object] = (
            {"status": "delivered", "delivered_on": attempted_on.isoformat()}
            if outcome == "delivered"
            else {"status": "in_transit"}
        )
        return create_child(
            conn,
            actor,
            "delivery_attempt",
            "parcel",
            parcel_id,
            "parcel_id",
            updates,
            attempted_on=attempted_on.isoformat(),
            outcome=named_outcome,
        )


def courier_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Parcels, delivery rate and cost in a period."""
    period = checked_period(start, end)
    parcels = grouped_rows(
        conn, "parcel", "status", date_field="booked_on", period=period, sums=("cost_cents",)
    )
    total = rows_total(parcels)
    return {
        "period": period,
        "parcel_count": total,
        "delivered_permille": permille_of(rows_share(parcels, "status", "delivered"), total),
        "cost_cents": rows_sum(parcels, "cost_cents"),
    }


def courier_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Courier trend against the previous equal period.

    The courier metrics for ``start``..``end`` beside the equal
    window before it, one delta per courier metric.
    """
    return period_trend(conn, start, end, courier_report)
