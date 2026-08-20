"""Connector outcome reports against seeded plugs and sessions."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, make, start_session
from voltline.domain import charging, connector_outcomes
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_standard_outcomes(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=9, customer=network["customer"])
    stdout_type2 = make(
        conn,
        "connector",
        label="SO2",
        standard="type2",
        charge_point_id=rid(network["charge_point"]),
        max_power_kw=22,
    )
    type2_started = start_session(
        conn,
        network,
        started_at=datetime(2026, 12, 11, 10, tzinfo=UTC),
        connector_id=rid(stdout_type2),
    )
    charging.stop_session(
        conn,
        rid(type2_started),
        actor=ACTOR,
        end_meter_mwh=11_000_000,
        ended_at=datetime(2026, 12, 11, 11, tzinfo=UTC),
    )
    ccs_cancelled = start_session(conn, network, started_at=datetime(2026, 12, 12, 10, tzinfo=UTC))
    charging.cancel_session(conn, rid(ccs_cancelled), actor=ACTOR)
    type2_faulted = start_session(
        conn,
        network,
        connector_id=rid(stdout_type2),
        started_at=datetime(2026, 12, 13, 14, tzinfo=UTC),
    )
    charging.fault_session(conn, rid(type2_faulted), actor=ACTOR)
    stdout_report = connector_outcomes.standard_outcomes(conn, *DEC)
    stdout_by_std = {row["standard"]: row for row in stdout_report["standards"]}
    assert stdout_by_std["ccs"]["sessions"] == 2
    assert stdout_by_std["ccs"]["completed_sessions"] == 1
    assert stdout_by_std["ccs"]["cancelled_sessions"] == 1
    assert stdout_by_std["ccs"]["completion_permille"] == 500
    assert stdout_by_std["ccs"]["revenue_cents"] == 950
    assert stdout_by_std["type2"]["faulted_sessions"] == 1
    assert stdout_by_std["type2"]["energy_mwh"] == 10_000_000
    assert stdout_by_std["gbt"]["sessions"] == 0
    assert stdout_by_std["gbt"]["connectors"] == 0
    assert stdout_report["sessions"] == 4
    assert stdout_report["completed_sessions"] == 2
