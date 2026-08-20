"""Partner services: capacity, completion and ratings."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, refusal_code
from voltline.domain import partner_ops
from voltline.errors import StateError
from voltline.store import Record, rid


def test_booking_capacity(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    service = partner_ops.offer_service(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        kind="valet",
        partner="ValetCo",
        price_cents=2_000,
        capacity_daily=1,
    )
    booking = partner_ops.book_service(
        conn,
        actor=ACTOR,
        partner_service_id=rid(service),
        customer_id=rid(network["customer"]),
        booked_on=date(2026, 12, 10),
    )
    with pytest.raises(StateError):
        partner_ops.book_service(
            conn,
            actor=ACTOR,
            partner_service_id=rid(service),
            customer_id=rid(network["customer"]),
            booked_on=date(2026, 12, 10),
        )
    assert (
        refusal_code(
            lambda: partner_ops.complete_booking(conn, rid(booking), actor=ACTOR, rating=9)
        )
        == "bad_booking_rating"
    )
    partner_ops.complete_booking(conn, rid(booking), actor=ACTOR, rating=5)
    report = partner_ops.partner_report(conn, *DECEMBER)
    assert report["revenue_cents"] == 2_000
    assert report["mean_rating_x10"] == 50
    assert (report["booking_count"], report["completion_permille"]) == (1, 1000)
    assert (
        refusal_code(lambda: partner_ops.complete_booking(conn, rid(booking), actor=ACTOR))
        == "invalid_state"
    )


def test_partner_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    service = cli_json(
        db_path,
        "partner-service",
        "offer",
        "--site-id",
        str(cli_network["site"]),
        "--kind",
        "detailing",
        "--partner",
        "ShineCo",
        "--price-cents",
        "5000",
        "--capacity-daily",
        "3",
    )
    assert service["kind"] == "detailing"
