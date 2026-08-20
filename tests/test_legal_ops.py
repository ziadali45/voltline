"""Legal: deadlines gate closure, settlements complete matters."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import legal_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _matter(conn: sqlite3.Connection, **kw: object) -> Record:
    matter_values: dict[str, object] = {
        "actor": ACTOR,
        "title": "Landlord rent dispute",
        "matter_type": "property",
        "counsel": "Hart & Co",
        "opened_on": date(2026, 12, 1),
        "exposure_cents": 500_000,
        **kw,
    }
    return legal_ops.open_matter(conn, **matter_values)  # type: ignore[arg-type]


def test_deadlines_gate_closure(conn: sqlite3.Connection) -> None:
    matter = _matter(conn)
    deadline = legal_ops.add_deadline(
        conn,
        rid(matter),
        actor=ACTOR,
        kind="filing",
        description="File defence",
        due_on=date(2026, 12, 20),
    )
    with pytest.raises(StateError) as blocked:
        legal_ops.set_matter_status(
            conn, rid(matter), actor=ACTOR, status="closed", closed_on=date(2026, 12, 15)
        )
    assert blocked.value.code == "pending_deadlines"
    due = legal_ops.deadlines_due(conn, date(2026, 12, 10), within_days=14)
    assert due["deadline_count"] == 1
    legal_ops.meet_deadline(conn, rid(deadline), actor=ACTOR, met_on=date(2026, 12, 18))
    closed = legal_ops.set_matter_status(
        conn, rid(matter), actor=ACTOR, status="closed", closed_on=date(2026, 12, 19)
    )
    assert closed["status"] == "closed"


def test_settlement_completes_matter(conn: sqlite3.Connection) -> None:
    matter = _matter(conn)
    settlement = legal_ops.agree_settlement(
        conn,
        rid(matter),
        actor=ACTOR,
        amount_cents=100_000,
        agreed_on=date(2026, 12, 10),
        due_on=date(2027, 1, 10),
    )
    part = legal_ops.pay_settlement(conn, rid(settlement), actor=ACTOR, amount_cents=40_000)
    assert part["status"] == "performing"
    with pytest.raises(ValidationError) as over:
        legal_ops.pay_settlement(conn, rid(settlement), actor=ACTOR, amount_cents=60_001)
    assert over.value.code == "settlement_overpayment"
    done = legal_ops.pay_settlement(conn, rid(settlement), actor=ACTOR, amount_cents=60_000)
    assert done["status"] == "completed"
    report = legal_ops.legal_report(conn, *DECEMBER)
    assert report["settled_permille"] == 1000


def test_legal_guards_and_sweep(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as kind:
        _matter(conn, matter_type="criminal")
    assert kind.value.code == "bad_matter_type"
    matter = _matter(conn)
    legal_ops.add_deadline(
        conn,
        rid(matter),
        actor=ACTOR,
        kind="hearing",
        description="Case management hearing",
        due_on=date(2026, 12, 20),
    )
    swept = legal_ops.sweep_deadlines(conn, actor=ACTOR, today=date(2026, 12, 21))
    assert swept["marked_missed"] == 1


def test_legal_cli(db_path: Path) -> None:
    matter = cli_json(
        db_path,
        "legal-matter",
        "open-matter",
        "--title",
        "Supplier claim",
        "--matter-type",
        "contract",
        "--counsel",
        "Hart & Co",
        "--opened-on",
        "2026-12-01",
    )
    assert matter["status"] == "open"
    deadline = cli_json(
        db_path,
        "legal-matter",
        "add-deadline",
        str(matter["id"]),
        "--kind",
        "disclosure",
        "--description",
        "Exchange documents",
        "--due-on",
        "2027-01-15",
    )
    assert deadline["status"] == "pending"
