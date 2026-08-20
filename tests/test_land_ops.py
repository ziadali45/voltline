"""Land: acquisition gated on diligence and accepted offer."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import land_ops
from voltline.errors import StateError
from voltline.store import Record, rid


def _parcel(conn: sqlite3.Connection) -> Record:
    parcel = land_ops.identify_parcel(
        conn,
        actor=ACTOR,
        address="Plot 9, Ring Road",
        region="Giza",
        area_sqm=2400,
        identified_on=date(2026, 12, 1),
        asking_cents=90_000_000,
    )
    return land_ops.set_parcel_status(conn, rid(parcel), actor=ACTOR, status="evaluating")


def test_acquisition_gate(conn: sqlite3.Connection) -> None:
    parcel = _parcel(conn)
    check = land_ops.add_check(
        conn, rid(parcel), actor=ACTOR, kind="title", owner="Legal", due_on=date(2026, 12, 20)
    )
    offer = land_ops.make_offer(
        conn, rid(parcel), actor=ACTOR, offer_cents=85_000_000, expires_on=date(2027, 1, 15)
    )
    land_ops.submit_offer(conn, rid(offer), actor=ACTOR, submitted_on=date(2026, 12, 10))
    land_ops.decide_offer(conn, rid(offer), actor=ACTOR, accepted=True)
    with pytest.raises(StateError) as blocked:
        land_ops.acquire_parcel(conn, rid(parcel), actor=ACTOR)
    assert blocked.value.code == "diligence_incomplete"
    land_ops.complete_check(
        conn,
        rid(check),
        actor=ACTOR,
        passed=True,
        completed_on=date(2026, 12, 18),
        finding="Title clean",
    )
    acquired = land_ops.acquire_parcel(conn, rid(parcel), actor=ACTOR)
    assert acquired["status"] == "acquired"
    report = land_ops.land_report(conn, *DECEMBER)
    assert report["checks_passed_permille"] == 1000


def test_land_cli(db_path: Path) -> None:
    parcel = cli_json(
        db_path,
        "land-parcel",
        "identify",
        "--address",
        "Plot 1",
        "--region",
        "Giza",
        "--area-sqm",
        "1000",
        "--identified-on",
        "2026-12-01",
    )
    assert parcel["status"] == "identified"
