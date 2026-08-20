"""Courier: parcel cost, attempts and delivery."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, refusal_code, run_json
from voltline.domain import courier_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_parcel_delivery(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    parcel = courier_ops.book_parcel(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        tracking_code="T1",
        destination="Depot B",
        service_level="express",
        weight_grams=2_500,
        booked_on=date(2026, 12, 10),
    )
    assert parcel["cost_cents"] == 900 + 3 * 120
    courier_ops.attempt_delivery(
        conn, rid(parcel), actor=ACTOR, attempted_on=date(2026, 12, 11), outcome="no_answer"
    )
    courier_ops.attempt_delivery(
        conn, rid(parcel), actor=ACTOR, attempted_on=date(2026, 12, 12), outcome="delivered"
    )
    report = courier_ops.courier_report(conn, *DECEMBER)
    assert report["delivered_permille"] == 1000
    assert (report["parcel_count"], report["cost_cents"]) == (1, 1260)
    assert (
        refusal_code(
            lambda: courier_ops.book_parcel(
                conn,
                actor=ACTOR,
                site_id=rid(network["site"]),
                tracking_code="T1",
                destination="Elsewhere",
                service_level="standard",
                weight_grams=400,
                booked_on=date(2026, 12, 10),
            )
        )
        == "tracking_code_taken"
    )
    assert (
        refusal_code(
            lambda: courier_ops.attempt_delivery(
                conn, rid(parcel), actor=ACTOR, attempted_on=date(2026, 12, 13), outcome="delivered"
            )
        )
        == "invalid_state"
    )


def test_courier_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    parcel = cli_json(
        db_path,
        "parcel",
        "book",
        "--site-id",
        str(cli_network["site"]),
        "--tracking-code",
        "T1",
        "--destination",
        "Depot B",
        "--service-level",
        "standard",
        "--weight-grams",
        "500",
        "--booked-on",
        "2026-12-10",
    )
    assert parcel["status"] == "booked"


def test_courier_trend_empty_estate(conn: sqlite3.Connection) -> None:
    courier_trend = courier_ops.courier_trend(conn, *DECEMBER)
    assert courier_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert courier_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert courier_trend["period_days"] == 31
    assert courier_trend["parcel_count_current"] == 0
    assert courier_trend["parcel_count_delta"] == 0
    assert courier_trend["delivered_permille_current"] == 0
    assert courier_trend["delivered_permille_delta"] == 0
    assert courier_trend["cost_cents_current"] == 0
    assert courier_trend["cost_cents_delta"] == 0
    assert courier_trend["metrics_up"] == 0
    assert courier_trend["metrics_down"] == 0
    assert courier_trend["metrics_flat"] == 3


def test_courier_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as courier_trend_refusal:
        courier_ops.courier_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert courier_trend_refusal.value.code == "bad_period"


def test_courier_trend_cli(db_path: Path) -> None:
    courier_trend_code, courier_trend_payload, courier_trend_err = run_json(
        db_path, "parcel", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert courier_trend_code == 0, courier_trend_err
    assert isinstance(courier_trend_payload, dict)
    assert courier_trend_payload["period_days"] == 31
    assert courier_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert courier_trend_payload["metrics_flat"] == 3
