"""Fixed assets: straight-line charges land exactly on residual."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import asset_ops
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.store import Record, rid


def _asset(conn: sqlite3.Connection, **kw: object) -> Record:
    asset_values: dict[str, object] = {
        "actor": ACTOR,
        "asset_tag": "CHG-001",
        "description": "150kW charger",
        "cost_cents": 120000,
        "residual_cents": 20000,
        "life_months": 10,
        "in_service_on": date(2026, 12, 1),
        **kw,
    }
    return asset_ops.register_asset(conn, **asset_values)  # type: ignore[arg-type]


def test_straight_line_and_final_plug(conn: sqlite3.Connection) -> None:
    asset = _asset(conn)
    run = asset_ops.post_depreciation(conn, rid(asset), actor=ACTOR, period_month=date(2026, 12, 1))
    assert run["charge_cents"] == 10000
    assert run["book_value_cents"] == 110000
    short = _asset(conn, asset_tag="CHG-002", cost_cents=10000, residual_cents=0, life_months=3)
    charges = [
        asset_ops.post_depreciation(
            conn, rid(short), actor=ACTOR, period_month=date(2026, month, 1)
        )["charge_cents"]
        for month in (12,)
    ]
    charges.append(
        asset_ops.post_depreciation(conn, rid(short), actor=ACTOR, period_month=date(2027, 1, 1))[
            "charge_cents"
        ]
    )
    charges.append(
        asset_ops.post_depreciation(conn, rid(short), actor=ACTOR, period_month=date(2027, 2, 1))[
            "charge_cents"
        ]
    )
    assert charges == [3333, 3333, 3334]
    summary = asset_ops.asset_summary(conn, rid(short))
    assert summary["book_value_cents"] == 0
    with pytest.raises(StateError) as fully:
        asset_ops.post_depreciation(conn, rid(short), actor=ACTOR, period_month=date(2027, 3, 1))
    assert fully.value.code == "fully_depreciated"


def test_impair_dispose_and_register(conn: sqlite3.Connection) -> None:
    asset = _asset(conn)
    asset_ops.post_depreciation(conn, rid(asset), actor=ACTOR, period_month=date(2026, 12, 1))
    with pytest.raises(ValidationError) as breach:
        asset_ops.impair_asset(conn, rid(asset), actor=ACTOR, write_down_cents=90001)
    assert breach.value.code == "write_down_below_residual"
    impaired = asset_ops.impair_asset(conn, rid(asset), actor=ACTOR, write_down_cents=10000)
    assert impaired["status"] == "impaired"
    disposal = asset_ops.dispose_asset(
        conn,
        rid(asset),
        actor=ACTOR,
        disposed_on=date(2027, 1, 15),
        proceeds_cents=95000,
        buyer="Depot Co",
    )
    # Book value 120000 - 10000 depreciation - 10000 impairment.
    assert disposal["book_value_cents"] == 100000
    assert disposal["gain_loss_cents"] == -5000
    register = asset_ops.register_summary(conn)
    assert register["live_assets"] == 0
    report = asset_ops.asset_report(conn, date(2026, 12, 1), date(2027, 1, 31))
    assert report["charge_cents"] == 10000
    assert report["gain_loss_cents"] == -5000


def test_asset_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    asset = cli_json(
        db_path,
        "fixed-asset",
        "register",
        "--asset-tag",
        "CHG-001",
        "--description",
        "150kW charger",
        "--cost-cents",
        "120000",
        "--life-months",
        "10",
        "--in-service-on",
        "2026-12-01",
        "--residual-cents",
        "20000",
        "--site-id",
        "1",
    )
    asset_id = str(asset["id"])
    run = cli_json(db_path, "fixed-asset", "depreciate", asset_id, "--period-month", "2026-12-01")
    assert run["charge_cents"] == 10000
    summary = cli_json(db_path, "fixed-asset", "summary", asset_id)
    assert summary["book_value_cents"] == 110000
    register = cli_json(db_path, "fixed-asset", "register-summary")
    assert register["book_value_cents"] == 110000


def test_asset_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as life:
        _asset(conn, life_months=0)
    assert life.value.code == "bad_life_months"
    with pytest.raises(ValidationError) as residual:
        _asset(conn, residual_cents=120000)
    assert residual.value.code == "bad_residual"
    asset = _asset(conn, site_id=rid(network["site"]))
    with pytest.raises(ValidationError) as month:
        asset_ops.post_depreciation(conn, rid(asset), actor=ACTOR, period_month=date(2026, 12, 2))
    assert month.value.code == "bad_period_month"
    with pytest.raises(ValidationError) as early:
        asset_ops.post_depreciation(conn, rid(asset), actor=ACTOR, period_month=date(2026, 11, 1))
    assert early.value.code == "before_in_service"
    with pytest.raises(ValidationError) as proceeds:
        asset_ops.dispose_asset(
            conn, rid(asset), actor=ACTOR, disposed_on=date(2027, 1, 1), proceeds_cents=-1
        )
    assert proceeds.value.code == "bad_proceeds"


def test_asset_trend_empty_estate(conn: sqlite3.Connection) -> None:
    asset_trend = asset_ops.asset_trend(conn, *DECEMBER)
    assert asset_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert asset_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert asset_trend["period_days"] == 31
    assert asset_trend["runs_current"] == 0
    assert asset_trend["runs_delta"] == 0
    assert asset_trend["charge_cents_current"] == 0
    assert asset_trend["charge_cents_delta"] == 0
    assert asset_trend["disposals_current"] == 0
    assert asset_trend["disposals_delta"] == 0
    assert asset_trend["metrics_up"] == 0
    assert asset_trend["metrics_down"] == 0
    assert asset_trend["metrics_flat"] == 5


def test_asset_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as asset_trend_refusal:
        asset_ops.asset_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert asset_trend_refusal.value.code == "bad_period"


def test_asset_trend_cli(db_path: Path) -> None:
    asset_trend_code, asset_trend_payload, asset_trend_err = run_json(
        db_path, "depreciation-run", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert asset_trend_code == 0, asset_trend_err
    assert isinstance(asset_trend_payload, dict)
    assert asset_trend_payload["period_days"] == 31
    assert asset_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert asset_trend_payload["metrics_flat"] == 5
