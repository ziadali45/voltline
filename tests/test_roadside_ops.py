"""Roadside: dispatch, resolution and SLA reporting."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import roadside_ops
from voltline.store import Record, rid


def test_case_lifecycle(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    case = roadside_ops.open_case(
        conn,
        actor=ACTOR,
        customer_id=rid(network["customer"]),
        issue="flat_battery",
        opened_on=date(2026, 12, 10),
        site_id=rid(network["site"]),
    )
    roadside_ops.dispatch_provider(
        conn, rid(case), actor=ACTOR, provider="RescueCo", dispatched_on=date(2026, 12, 10)
    )
    resolved = roadside_ops.resolve_case(
        conn,
        rid(case),
        actor=ACTOR,
        resolved_on=date(2026, 12, 10),
        response_minutes=45,
        cost_cents=12_000,
    )
    assert resolved["status"] == "resolved"
    report = roadside_ops.roadside_report(conn, *DECEMBER)
    assert report["sla_permille"] == 1000
    assert report["mean_response_minutes"] == 45


def test_roadside_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    case = cli_json(
        db_path,
        "assistance-case",
        "open",
        "--customer-id",
        str(cli_network["customer"]),
        "--issue",
        "flat_battery",
        "--opened-on",
        "2026-12-10",
    )
    assert case["status"] == "open"
