"""Rental: overlap refused, return charges days, damage adds."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, refusal_code
from voltline.domain import rental_ops
from voltline.errors import StateError
from voltline.store import Record, rid


def test_booking_charge_and_damage(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    vehicle = rental_ops.add_vehicle(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        plate="rent1",
        model="City EV",
        daily_rate_cents=5000,
    )
    booking = rental_ops.book_vehicle(
        conn,
        rid(vehicle),
        actor=ACTOR,
        customer_id=rid(network["customer"]),
        starts_on=date(2026, 12, 10),
        ends_on=date(2026, 12, 12),
    )
    with pytest.raises(StateError) as overlap:
        rental_ops.book_vehicle(
            conn,
            rid(vehicle),
            actor=ACTOR,
            customer_id=rid(network["customer"]),
            starts_on=date(2026, 12, 11),
            ends_on=date(2026, 12, 13),
        )
    assert overlap.value.code == "booking_overlap"
    rental_ops.collect_vehicle(conn, rid(booking), actor=ACTOR)
    returned = rental_ops.return_vehicle(
        conn, rid(booking), actor=ACTOR, returned_on=date(2026, 12, 12), odometer_km=1200
    )
    assert returned["charge_cents"] == 15_000
    damage = rental_ops.report_damage(
        conn,
        rid(booking),
        actor=ACTOR,
        description="Scuffed bumper",
        repair_cents=8000,
        reported_on=date(2026, 12, 12),
    )
    rental_ops.charge_damage(conn, rid(damage), actor=ACTOR)
    report = rental_ops.rental_report(conn, *DECEMBER)
    assert report["charged_cents"] == 23_000
    assert report["booking_count"] == 1
    assert (
        refusal_code(
            lambda: rental_ops.add_vehicle(
                conn,
                actor=ACTOR,
                site_id=rid(network["site"]),
                plate="RENT1",
                model="Other EV",
                daily_rate_cents=4000,
            )
        )
        == "plate_pooled"
    )
    assert (
        refusal_code(
            lambda: rental_ops.book_vehicle(
                conn,
                rid(vehicle),
                actor=ACTOR,
                customer_id=rid(network["customer"]),
                starts_on=date(2026, 12, 20),
                ends_on=date(2026, 12, 19),
            )
        )
        == "booking_ends_before_start"
    )


def test_rental_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    vehicle = cli_json(
        db_path,
        "rental-vehicle",
        "add-vehicle",
        "--site-id",
        str(cli_network["site"]),
        "--plate",
        "RENT2",
        "--model",
        "City EV",
        "--daily-rate-cents",
        "5000",
    )
    assert vehicle["status"] == "available"
