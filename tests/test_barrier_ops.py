"""Barriers: denied events and fault handling."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import barrier_ops
from voltline.errors import ValidationError
from voltline.store import Record, rid


def test_barrier_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    barrier = barrier_ops.register_barrier(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        label="Main gate", kind="arm",
        installed_on=date(2024, 1, 10))
    barrier_ops.log_event(conn, rid(barrier), actor=ACTOR,
                          kind="entry", plate="AB12CDE",
                          event_on=date(2026, 12, 10))
    barrier_ops.log_event(conn, rid(barrier), actor=ACTOR,
                          kind="denied", plate=None,
                          event_on=date(2026, 12, 10))
    report = barrier_ops.barrier_report(conn, *DECEMBER)
    assert report["denied_permille"] == 500
    barrier_ops.set_barrier_status(conn, rid(barrier),
                                   actor=ACTOR, status="fault")
    with pytest.raises(ValidationError):
        barrier_ops.log_event(conn, rid(barrier), actor=ACTOR,
                              kind="entry", plate=None,
                              event_on=date(2026, 12, 11))


def test_barrier_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    barrier = cli_json(db_path, "entry-barrier", "register",
                       "--site-id", str(cli_network["site"]),
                       "--label", "Gate", "--kind", "gate",
                       "--installed-on", "2024-01-10")
    assert barrier["status"] == "working"
