"""Mail room: distribution and franking."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import mailroom_ops
from voltline.store import rid


def test_mail_flow(conn: sqlite3.Connection) -> None:
    mail = mailroom_ops.receive_mail(
        conn, actor=ACTOR, recipient="Ana", kind="recorded", received_on=date(2026, 12, 10)
    )
    mailroom_ops.distribute_mail(conn, rid(mail), actor=ACTOR, distributed_on=date(2026, 12, 11))
    mailroom_ops.frank_post(
        conn,
        actor=ACTOR,
        department="Ops",
        items=20,
        cost_cents=1_500,
        franked_on=date(2026, 12, 10),
    )
    report = mailroom_ops.mailroom_report(conn, *DECEMBER)
    assert report["distributed_permille"] == 1000
    assert report["franking_cents"] == 1_500


def test_mailroom_cli(db_path: Path) -> None:
    mail = cli_json(
        db_path,
        "inbound-mail",
        "receive",
        "--recipient",
        "Ana",
        "--kind",
        "letter",
        "--received-on",
        "2026-12-10",
    )
    assert mail["status"] == "received"
