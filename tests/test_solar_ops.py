"""Solar: export bounded by generation, settlements price export."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import solar_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _array(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    array_values: dict[str, object] = {
        "actor": ACTOR,
        "site_id": rid(network["site"]),
        "name": "Canopy A",
        "mounting": "canopy",
        "capacity_kw": 50,
        "panel_count": 120,
        "installed_on": date(2026, 6, 1),
        **kw,
    }
    array = solar_ops.register_array(conn, **array_values)  # type: ignore[arg-type]
    return solar_ops.set_array_status(conn, rid(array), actor=ACTOR, status="active")


def test_readings_balance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    array = _array(conn, network)
    reading = solar_ops.record_reading(
        conn,
        rid(array),
        actor=ACTOR,
        reading_on=date(2026, 12, 10),
        generated_mwh=200_000_000,
        exported_mwh=80_000_000,
    )
    assert reading["self_consumed_mwh"] == 120_000_000
    with pytest.raises(ValidationError) as excess:
        solar_ops.record_reading(
            conn,
            rid(array),
            actor=ACTOR,
            reading_on=date(2026, 12, 11),
            generated_mwh=10,
            exported_mwh=11,
        )
    assert excess.value.code == "export_exceeds_generation"
    with pytest.raises(StateError) as duplicate:
        solar_ops.record_reading(
            conn,
            rid(array),
            actor=ACTOR,
            reading_on=date(2026, 12, 10),
            generated_mwh=1,
            exported_mwh=0,
        )
    assert duplicate.value.code == "reading_exists"
    corrected = solar_ops.correct_reading(
        conn, rid(reading), actor=ACTOR, generated_mwh=210_000_000, exported_mwh=90_000_000
    )
    assert corrected["status"] == "corrected"
    summary = solar_ops.array_summary(conn, rid(array))
    assert summary["export_permille"] == 429


def test_settlement_prices_export(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    array = _array(conn, network)
    for day in (10, 11):
        solar_ops.record_reading(
            conn,
            rid(array),
            actor=ACTOR,
            reading_on=date(2026, 12, day),
            generated_mwh=200_000_000,
            exported_mwh=50_000_000,
        )
    settlement = solar_ops.draft_settlement(
        conn,
        rid(array),
        actor=ACTOR,
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
        rate_cents_per_kwh=12,
    )
    assert settlement["exported_mwh"] == 100_000_000
    assert settlement["amount_cents"] == 1200
    solar_ops.issue_settlement(conn, rid(settlement), actor=ACTOR)
    paid = solar_ops.pay_settlement(conn, rid(settlement), actor=ACTOR, paid_on=date(2027, 1, 15))
    assert paid["status"] == "paid"
    report = solar_ops.solar_report(conn, *DECEMBER)
    assert report["settled_cents"] == 1200
    assert report["generated_mwh"] == 400_000_000


def test_solar_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as mounting:
        _array(conn, network, mounting="wall")
    assert mounting.value.code == "bad_mounting"
    array = _array(conn, network)
    with pytest.raises(StateError) as empty:
        solar_ops.draft_settlement(
            conn,
            rid(array),
            actor=ACTOR,
            period_start=date(2026, 12, 1),
            period_end=date(2026, 12, 31),
            rate_cents_per_kwh=12,
        )
    assert empty.value.code == "no_readings"


def test_solar_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    array = cli_json(
        db_path,
        "solar-array",
        "register",
        "--site-id",
        str(cli_network["site"]),
        "--name",
        "Roof B",
        "--mounting",
        "roof",
        "--capacity-kw",
        "30",
        "--panel-count",
        "80",
        "--installed-on",
        "2026-06-01",
    )
    assert array["status"] == "planned"
    cli_json(db_path, "solar-array", "set-status", str(array["id"]), "--status", "active")
    reading = cli_json(
        db_path,
        "solar-array",
        "record-reading",
        str(array["id"]),
        "--reading-on",
        "2026-12-10",
        "--generated-mwh",
        "100000000",
        "--exported-mwh",
        "40000000",
    )
    assert reading["self_consumed_mwh"] == 60_000_000
