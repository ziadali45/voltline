"""Load insights: headroom, curtailment impact, demand, compliance."""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pytest

from conftest import ACTOR, DEC, completed_session, make, start_session
from voltline.domain import charging, load_audit, load_insights, loadmgmt
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _event(conn: sqlite3.Connection, network: dict[str, Record],
           starts: datetime, ends: datetime, cap_kw: int) -> Record:
    return loadmgmt.create_load_event(
        conn, actor=ACTOR, site_id=rid(network["site"]), starts_at=starts,
        ends_at=ends, cap_kw=cap_kw, reason="peak_shaving")


def _second_plug(conn: sqlite3.Connection, network: dict[str, Record],
                 label: str) -> Record:
    return make(conn, "connector",
                charge_point_id=rid(network["charge_point"]), label=label)


def test_headroom_timeline(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    start_session(conn, network, started_at=datetime(2026, 12, 26, 9, 0, tzinfo=UTC))
    cap_end = datetime(2026, 12, 26, 18, 0, tzinfo=UTC)
    timeline_cap = _event(conn, network, datetime(2026, 12, 26, 12, 0, tzinfo=UTC),
                          cap_end, 100)
    assert timeline_cap["cap_kw"] == 100
    _event(conn, network, datetime(2026, 12, 26, 18, 0, tzinfo=UTC),
           datetime(2026, 12, 27, 6, 0, tzinfo=UTC), 200)
    timeline = load_insights.headroom_timeline(
        conn, rid(network["site"]), datetime(2026, 12, 26, 10, 0, tzinfo=UTC))
    assert timeline["current_load_kw"] == 150
    assert [row["cap_kw"] for row in timeline["segments"]] == [400, 100, 200, 400]
    assert [row["headroom_kw"] for row in timeline["segments"]] == [
        250, -50, 50, 250]
    assert [row["minutes"] for row in timeline["segments"]] == [120, 360, 720, 240]
    assert timeline["min_cap_kw"] == 100
    assert timeline["over_cap_segments"] == 1
    assert timeline["segments"][1]["over_cap"] is True
    assert len(timeline["segments"][1]["limiting_event_ids"]) == 1
    with pytest.raises(ValidationError):
        load_insights.headroom_timeline(
            conn, rid(network["site"]),
            datetime(2026, 12, 26, 10, 0, tzinfo=UTC), hours=0)
