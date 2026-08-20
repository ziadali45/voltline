"""Competitors: market position percentile arithmetic holds."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, refusal_code, run_json
from voltline.domain import competitor_ops
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.store import Record, rid


def _rival(conn: sqlite3.Connection, name: str) -> Record:
    return competitor_ops.track_competitor(
        conn, actor=ACTOR, name=name, region="Cairo", site_count=12
    )


def test_market_position(conn: sqlite3.Connection) -> None:
    for name, price in (("Alpha", 40), ("Beta", 50), ("Gamma", 60), ("Delta", 70)):
        rival = _rival(conn, name)
        competitor_ops.observe_price(
            conn,
            rid(rival),
            actor=ACTOR,
            source="app",
            connector_class="rapid",
            price_cents_per_kwh=price,
            observed_on=date(2026, 12, 10),
        )
    position = competitor_ops.market_position(
        conn, region="Cairo", reference_cents_per_kwh=55, since=date(2026, 12, 1)
    )
    assert position["median_cents_per_kwh"] == 55
    assert position["cheaper_rivals"] == 2
    assert position["reference_percentile"] == 50
    report = competitor_ops.competitor_report(conn, *DECEMBER)
    assert report["mean_price_cents_per_kwh"] == 55
    assert report["observation_count"] == 4
    assert (
        refusal_code(
            lambda: competitor_ops.track_competitor(
                conn, actor=ACTOR, name="Alpha", region="Cairo", site_count=3
            )
        )
        == "competitor_tracked"
    )


def test_competitor_guards(conn: sqlite3.Connection) -> None:
    rival = _rival(conn, "Alpha")
    with pytest.raises(StateError) as duplicate:
        _rival(conn, "Alpha")
    assert duplicate.value.code == "competitor_tracked"
    with pytest.raises(ValidationError) as source:
        competitor_ops.observe_price(
            conn,
            rid(rival),
            actor=ACTOR,
            source="rumour",
            connector_class="rapid",
            price_cents_per_kwh=40,
            observed_on=date(2026, 12, 10),
        )
    assert source.value.code == "bad_observation_source"
    competitor_ops.ignore_competitor(conn, rid(rival), actor=ACTOR)
    with pytest.raises(StateError) as ignored:
        competitor_ops.observe_price(
            conn,
            rid(rival),
            actor=ACTOR,
            source="app",
            connector_class="rapid",
            price_cents_per_kwh=40,
            observed_on=date(2026, 12, 10),
        )
    assert ignored.value.code == "competitor_ignored"


def test_competitor_cli(db_path: Path) -> None:
    rival = cli_json(db_path, "competitor", "track", "--name", "Alpha", "--region", "Cairo")
    observation = cli_json(
        db_path,
        "competitor",
        "observe-price",
        str(rival["id"]),
        "--source",
        "app",
        "--connector-class",
        "rapid",
        "--price-cents-per-kwh",
        "45",
        "--observed-on",
        "2026-12-10",
    )
    assert observation["status"] == "recorded"


def test_competitor_trend_empty_estate(conn: sqlite3.Connection) -> None:
    competitor_trend = competitor_ops.competitor_trend(conn, *DECEMBER)
    assert competitor_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert competitor_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert competitor_trend["period_days"] == 31
    assert competitor_trend["observation_count_current"] == 0
    assert competitor_trend["observation_count_delta"] == 0
    assert competitor_trend["mean_price_cents_per_kwh_current"] == 0
    assert competitor_trend["mean_price_cents_per_kwh_delta"] == 0
    assert competitor_trend["metrics_up"] == 0
    assert competitor_trend["metrics_down"] == 0
    assert competitor_trend["metrics_flat"] == 2


def test_competitor_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as competitor_trend_refusal:
        competitor_ops.competitor_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert competitor_trend_refusal.value.code == "bad_period"


def test_competitor_trend_cli(db_path: Path) -> None:
    competitor_trend_code, competitor_trend_payload, competitor_trend_err = run_json(
        db_path, "price-observation", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert competitor_trend_code == 0, competitor_trend_err
    assert isinstance(competitor_trend_payload, dict)
    assert competitor_trend_payload["period_days"] == 31
    assert competitor_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert competitor_trend_payload["metrics_flat"] == 2
