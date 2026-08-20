"""Community: events, sponsorship decisions, meetings."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import community_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_event_and_sponsorship(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    event = community_ops.plan_event(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        kind="open_day",
        title="Site open day",
        event_on=date(2026, 12, 12),
        cost_cents=20_000,
    )
    held = community_ops.hold_event(conn, rid(event), actor=ACTOR, attendees=85)
    assert held["attendees"] == 85
    sponsorship = community_ops.propose_sponsorship(
        conn,
        actor=ACTOR,
        recipient="Youth football",
        amount_cents=50_000,
        starts_on=date(2026, 12, 1),
        ends_on=date(2027, 5, 31),
    )
    decided = community_ops.decide_sponsorship(conn, rid(sponsorship), actor=ACTOR, approved=True)
    assert decided["status"] == "active"
    report = community_ops.community_report(conn, *DECEMBER)
    assert report["attendees"] == 85
    assert report["sponsorship_cents"] == 50_000


def test_community_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    event = cli_json(
        db_path,
        "community-event",
        "plan",
        "--site-id",
        str(cli_network["site"]),
        "--kind",
        "launch",
        "--title",
        "Launch",
        "--event-on",
        "2026-12-12",
    )
    assert event["status"] == "planned"


def test_community_trend_empty_estate(conn: sqlite3.Connection) -> None:
    community_trend = community_ops.community_trend(conn, *DECEMBER)
    assert community_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert community_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert community_trend["period_days"] == 31
    assert community_trend["event_count_current"] == 0
    assert community_trend["event_count_delta"] == 0
    assert community_trend["attendees_current"] == 0
    assert community_trend["attendees_delta"] == 0
    assert community_trend["event_cost_cents_current"] == 0
    assert community_trend["event_cost_cents_delta"] == 0
    assert community_trend["metrics_up"] == 0
    assert community_trend["metrics_down"] == 0
    assert community_trend["metrics_flat"] == 4


def test_community_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as community_trend_refusal:
        community_ops.community_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert community_trend_refusal.value.code == "bad_period"


def test_community_trend_cli(db_path: Path) -> None:
    community_trend_code, community_trend_payload, community_trend_err = run_json(
        db_path, "community-event", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert community_trend_code == 0, community_trend_err
    assert isinstance(community_trend_payload, dict)
    assert community_trend_payload["period_days"] == 31
    assert community_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert community_trend_payload["metrics_flat"] == 4
