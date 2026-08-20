"""Lockers: allocation and audit clearing."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import lockers_ops
from voltline.store import Record, rid


def test_lockers_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    locker = lockers_ops.register_locker(
        conn, actor=ACTOR, site_id=rid(network["site"]), label="L1", team="Ops"
    )
    lockers_ops.allocate_locker(
        conn, rid(locker), actor=ACTOR, holder="Ana", allocated_on=date(2026, 12, 10)
    )
    lockers_ops.audit_locker(
        conn,
        rid(locker),
        actor=ACTOR,
        result="cleared",
        auditor="Ben",
        audited_on=date(2026, 12, 20),
    )
    report = lockers_ops.lockers_report(conn, *DECEMBER)
    assert report["allocated_permille"] == 0
    assert report["audit_count"] == 1


def test_lockers_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    locker = cli_json(
        db_path, "staff-locker", "register", "--site-id", str(cli_network["site"]), "--label", "L2"
    )
    assert locker["status"] == "free"
