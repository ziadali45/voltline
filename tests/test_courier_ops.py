"""Courier: parcel cost, attempts and delivery."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json, refusal_code
from voltline.domain import courier_ops
from voltline.store import Record, rid


def test_parcel_delivery(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    parcel = courier_ops.book_parcel(
        conn, actor=ACTOR, site_id=rid(network["site"]), tracking_code="T1", destination="Depot B",
        service_level="express", weight_grams=2_500,
        booked_on=date(2026, 12, 10))
    assert parcel["cost_cents"] == 900 + 3 * 120
    courier_ops.attempt_delivery(
        conn, rid(parcel), actor=ACTOR, attempted_on=date(2026, 12, 11), outcome="no_answer")
    courier_ops.attempt_delivery(
        conn, rid(parcel), actor=ACTOR, attempted_on=date(2026, 12, 12), outcome="delivered")
    report = courier_ops.courier_report(conn, *DECEMBER)
    assert report["delivered_permille"] == 1000
    assert (report["parcel_count"], report["cost_cents"]) == (1, 1260)
    assert refusal_code(lambda: courier_ops.book_parcel(
        conn, actor=ACTOR, site_id=rid(network["site"]), tracking_code="T1",
        destination="Elsewhere", service_level="standard", weight_grams=400,
        booked_on=date(2026, 12, 10))) == "tracking_code_taken"
    assert refusal_code(lambda: courier_ops.attempt_delivery(
        conn, rid(parcel), actor=ACTOR, attempted_on=date(2026, 12, 13),
        outcome="delivered")) == "invalid_state"


def test_courier_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    parcel = cli_json(db_path, "parcel", "book", "--site-id",
                      str(cli_network["site"]),
                      "--tracking-code", "T1",
                      "--destination", "Depot B",
                      "--service-level", "standard",
                      "--weight-grams", "500",
                      "--booked-on", "2026-12-10")
    assert parcel["status"] == "booked"


