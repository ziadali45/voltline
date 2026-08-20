"""Weather: closures measure downtime, alerts expire."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import weather_ops
from voltline.errors import StateError
from voltline.store import Record, rid


def test_closure_downtime(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    alert = weather_ops.issue_alert(
        conn,
        actor=ACTOR,
        kind="storm",
        severity="warning",
        region="Cairo",
        starts_on=date(2026, 12, 10),
        ends_on=date(2026, 12, 12),
    )
    closure = weather_ops.close_site(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        reason="Flooding in bays",
        closed_on=date(2026, 12, 10),
        weather_alert_id=rid(alert),
    )
    with pytest.raises(StateError) as again:
        weather_ops.close_site(
            conn,
            actor=ACTOR,
            site_id=rid(network["site"]),
            reason="Still flooded",
            closed_on=date(2026, 12, 11),
        )
    assert again.value.code == "site_already_closed"
    weather_ops.reopen_site(conn, rid(closure), actor=ACTOR, reopened_on=date(2026, 12, 13))
    swept = weather_ops.sweep_alerts(conn, actor=ACTOR, today=date(2026, 12, 13))
    assert swept["expired"] == 1
    report = weather_ops.weather_report(conn, *DECEMBER)
    assert report["downtime_days"] == 3


def test_weather_cli(db_path: Path) -> None:
    alert = cli_json(
        db_path,
        "weather-alert",
        "issue",
        "--kind",
        "heat",
        "--severity",
        "watch",
        "--region",
        "Cairo",
        "--starts-on",
        "2026-12-10",
        "--ends-on",
        "2026-12-12",
    )
    assert alert["status"] == "active"
