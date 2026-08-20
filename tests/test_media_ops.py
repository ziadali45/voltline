"""Media: enquiry deadlines and asset rights expiry."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, cli_json
from voltline.domain import media_ops
from voltline.store import rid


def test_enquiry_and_asset(conn: sqlite3.Connection) -> None:
    enquiry = media_ops.log_enquiry(
        conn,
        actor=ACTOR,
        outlet="Daily News",
        journalist="Rana",
        topic="new hub",
        received_on=date(2026, 12, 10),
        deadline_on=date(2026, 12, 12),
    )
    due = media_ops.deadlines_due(conn, date(2026, 12, 11), within_days=7)
    assert due["enquiry_count"] == 1
    responded = media_ops.respond_enquiry(
        conn, rid(enquiry), actor=ACTOR, responded_on=date(2026, 12, 11)
    )
    assert responded["status"] == "responded"
    asset = media_ops.register_asset(
        conn,
        actor=ACTOR,
        kind="photo",
        title="hub opening",
        storage_ref="media/hub.jpg",
        rights_expire_on=date(2026, 12, 31),
    )
    expired = media_ops.expire_assets(conn, date(2027, 1, 2), actor=ACTOR)
    assert expired["expired"] == 1
    assert asset["kind"] == "photo"


def test_media_cli(db_path: Path) -> None:
    enquiry = cli_json(
        db_path,
        "press-enquiry",
        "log",
        "--outlet",
        "Daily",
        "--journalist",
        "Rana",
        "--topic",
        "hub",
        "--received-on",
        "2026-12-10",
        "--deadline-on",
        "2026-12-12",
    )
    assert enquiry["status"] == "open"
