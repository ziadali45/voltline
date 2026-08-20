"""Parking: permits shield holders, fines escalate, blockers repeat."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import parking_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _permit(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    permit_values: dict[str, object] = {
        "actor": ACTOR,
        "site_id": rid(network["site"]),
        "plate": "abc 123",
        "permit_type": "resident",
        "starts_on": date(2026, 12, 1),
        "expires_on": date(2027, 5, 31),
        "fee_cents": 6000,
        **kw,
    }
    return parking_ops.issue_permit(conn, **permit_values)  # type: ignore[arg-type]


def test_permit_lifecycle_and_overlap(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    permit = _permit(conn, network)
    assert permit["plate"] == "ABC123" and permit["status"] == "active"
    with pytest.raises(StateError) as overlap:
        _permit(conn, network, plate="ABC123")
    assert overlap.value.code == "permit_overlap"
    with pytest.raises(ValidationError) as kind:
        _permit(conn, network, plate="XYZ9", permit_type="vip")
    assert kind.value.code == "bad_permit_type"
    expiring = parking_ops.permits_expiring(conn, date(2027, 5, 15), within_days=30)
    assert expiring["permit_count"] == 1
    swept = parking_ops.sweep_permits(conn, actor=ACTOR, today=date(2027, 6, 1))
    assert swept["expired_count"] == 1
    again = _permit(conn, network, starts_on=date(2027, 6, 1), expires_on=date(2027, 11, 30))
    revoked = parking_ops.revoke_permit(conn, rid(again), actor=ACTOR)
    assert revoked["status"] == "revoked"


def test_fine_shield_and_appeal(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    _permit(conn, network)
    with pytest.raises(StateError) as shield:
        parking_ops.issue_fine(
            conn,
            actor=ACTOR,
            site_id=rid(network["site"]),
            plate="ABC123",
            reason="no_permit",
            amount_cents=2500,
            issued_on=date(2026, 12, 10),
        )
    assert shield.value.code == "permit_holder"
    fine = parking_ops.issue_fine(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        plate="ZZZ1",
        reason="overstay",
        amount_cents=2500,
        issued_on=date(2026, 12, 10),
        customer_id=rid(network["customer"]),
    )
    assert fine["due_on"] == "2027-01-07"
    appealed = parking_ops.appeal_fine(
        conn, rid(fine), actor=ACTOR, appeal_note="charger was faulty"
    )
    assert appealed["status"] == "appealed"
    reopened = parking_ops.decide_appeal(conn, rid(fine), actor=ACTOR, upheld=False)
    assert reopened["status"] == "open"
    swept = parking_ops.sweep_fines(conn, actor=ACTOR, today=date(2027, 1, 8))
    assert swept["escalated_count"] == 1
    paid = parking_ops.pay_fine(conn, rid(fine), actor=ACTOR, paid_on=date(2027, 1, 9))
    assert paid["status"] == "paid"


def test_obstructions_and_blockers(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    for day in (10, 12):
        blocked = parking_ops.report_obstruction(
            conn,
            actor=ACTOR,
            site_id=rid(network["site"]),
            plate="block 1",
            reporter="Attendant",
            reported_on=date(2026, 12, day),
            charge_point_id=rid(network["charge_point"]),
        )
        cleared = parking_ops.clear_obstruction(
            conn, rid(blocked), actor=ACTOR, cleared_on=date(2026, 12, day), towed=day == 12
        )
    assert cleared["status"] == "towed"
    blockers = parking_ops.repeat_blockers(conn, minimum=2)
    assert blockers["plate_count"] == 1
    assert blockers["plates"][0]["reports"] == 2
    report = parking_ops.parking_report(conn, *DECEMBER)
    assert report["obstruction_count"] == 2


def test_parking_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    db = db_path
    issued = cli_json(
        db,
        "parking-permit",
        "issue",
        "--site-id",
        str(cli_network["site"]),
        "--plate",
        "cli 1",
        "--permit-type",
        "staff",
        "--starts-on",
        "2026-12-01",
        "--expires-on",
        "2027-05-31",
    )
    assert issued["plate"] == "CLI1"
    fined = cli_json(
        db,
        "parking-fine",
        "issue",
        "--site-id",
        str(cli_network["site"]),
        "--plate",
        "ZZZ2",
        "--reason",
        "not_charging",
        "--amount-cents",
        "1500",
        "--issued-on",
        "2026-12-10",
    )
    assert fined["status"] == "open"
