"""Depot: bays, movements, washes and fuel."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, refusal_code, run_json
from voltline.domain import depot_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_depot_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    bay = depot_ops.register_bay(
        conn, actor=ACTOR, site_id=rid(network["site"]), bay_code="B1", kind="charging"
    )
    depot_ops.occupy_bay(conn, rid(bay), actor=ACTOR)
    wash = depot_ops.book_wash(
        conn, actor=ACTOR, registration="EV-1", kind="full", booked_on=date(2026, 12, 10)
    )
    depot_ops.complete_wash(conn, rid(wash), actor=ACTOR)
    depot_ops.log_fuel(
        conn,
        actor=ACTOR,
        registration="EV-1",
        litres=40,
        cost_cents=6_000,
        fuelled_on=date(2026, 12, 10),
    )
    report = depot_ops.depot_report(conn, *DECEMBER)
    assert report["wash_cents"] == 1_800
    assert report["fuel_cents_per_litre"] == 150
    assert report["bay_occupancy_permille"] == 1000
    assert (report["wash_count"], report["fuel_litres"]) == (1, 40)
    assert (
        refusal_code(
            lambda: depot_ops.register_bay(
                conn, actor=ACTOR, bay_code="B1", kind="parking", site_id=rid(network["site"])
            )
        )
        == "bay_code_taken"
    )
    assert (
        refusal_code(lambda: depot_ops.occupy_bay(conn, rid(bay), actor=ACTOR)) == "invalid_state"
    )
    assert (
        refusal_code(
            lambda: depot_ops.log_fuel(
                conn,
                actor=ACTOR,
                registration="EV-1",
                litres=0,
                cost_cents=0,
                fuelled_on=date(2026, 12, 11),
            )
        )
        == "bad_fuel_litres"
    )


def test_depot_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    bay = cli_json(
        db_path,
        "depot-bay",
        "register",
        "--site-id",
        str(cli_network["site"]),
        "--bay-code",
        "B1",
        "--kind",
        "parking",
    )
    assert bay["status"] == "free"


def test_depot_trend_empty_estate(conn: sqlite3.Connection) -> None:
    depot_trend = depot_ops.depot_trend(conn, *DECEMBER)
    assert depot_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert depot_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert depot_trend["period_days"] == 31
    assert depot_trend["movement_count_current"] == 0
    assert depot_trend["movement_count_delta"] == 0
    assert depot_trend["wash_count_current"] == 0
    assert depot_trend["wash_count_delta"] == 0
    assert depot_trend["wash_cents_current"] == 0
    assert depot_trend["wash_cents_delta"] == 0
    assert depot_trend["metrics_up"] == 0
    assert depot_trend["metrics_down"] == 0
    assert depot_trend["metrics_flat"] == 6


def test_depot_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as depot_trend_refusal:
        depot_ops.depot_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert depot_trend_refusal.value.code == "bad_period"


def test_depot_trend_cli(db_path: Path) -> None:
    depot_trend_code, depot_trend_payload, depot_trend_err = run_json(
        db_path, "depot-bay", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert depot_trend_code == 0, depot_trend_err
    assert isinstance(depot_trend_payload, dict)
    assert depot_trend_payload["period_days"] == 31
    assert depot_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert depot_trend_payload["metrics_flat"] == 6
