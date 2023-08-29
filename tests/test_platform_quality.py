"""Platform and audit quality reports over seeded operational state."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, completed_session, make, seeded_booking, seeded_fault, seeded_job
from voltline.domain import audit_quality, charging, platform_quality
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_reference_scan(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    reference_session = completed_session(conn, network, day=10)
    assert reference_session["status"] == "completed"
    sound_report = platform_quality.reference_scan(conn)
    assert sound_report["sound"] is True
    assert sound_report["orphan_total"] == 0
    assert sound_report["broken_references"] == []
    assert sound_report["references_checked"] > 20
    assert sound_report["entities_checked"] == 21
    # Written around the domain with enforcement off: the state this
    # scan exists to catch, which no domain path can produce.
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("UPDATE connectors SET charge_point_id = 999999 WHERE id = ?",
                 (rid(network["connector"]),))
    conn.execute("PRAGMA foreign_keys = ON")  # restore enforcement
    broken_report = platform_quality.reference_scan(conn)
    assert broken_report["sound"] is False
    assert broken_report["orphan_total"] == 1
    assert broken_report["foreign_key_violations"] >= 1
    assert broken_report["broken_references"] == [{
        "entity": "connector", "field": "charge_point_id",
        "parent": "charge_point", "orphans": 1}]
