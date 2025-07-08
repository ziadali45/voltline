"""Community: events, sponsorship decisions, meetings."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, cli_json
from voltline.domain import community_ops
from voltline.store import Record, rid


def test_event_and_sponsorship(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    event = community_ops.plan_event(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        kind="open_day", title="Site open day",
        event_on=date(2026, 12, 12), cost_cents=20_000)
    held = community_ops.hold_event(
        conn, rid(event), actor=ACTOR, attendees=85)
    assert held["attendees"] == 85
    sponsorship = community_ops.propose_sponsorship(
        conn, actor=ACTOR, recipient="Youth football",
        amount_cents=50_000, starts_on=date(2026, 12, 1),
        ends_on=date(2027, 5, 31))
    decided = community_ops.decide_sponsorship(
        conn, rid(sponsorship), actor=ACTOR, approved=True)
    assert decided["status"] == "active"
    report = community_ops.community_report(
        conn, date(2026, 12, 1), date(2026, 12, 31))
    assert report["attendees"] == 85
    assert report["sponsorship_cents"] == 50_000


def test_community_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    event = cli_json(
        db_path, "community-event", "plan", "--site-id",
        str(cli_network["site"]), "--kind", "launch",
        "--title", "Launch", "--event-on", "2026-12-12")
    assert event["status"] == "planned"
