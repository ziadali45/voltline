"""IT operations: tickets, loans and licence seats."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import itops_ops
from voltline.errors import StateError
from voltline.store import rid


def test_ticket_and_licence(conn: sqlite3.Connection) -> None:
    ticket = itops_ops.raise_ticket(
        conn,
        actor=ACTOR,
        requester="Ana",
        subject="VPN down",
        priority="high",
        opened_on=date(2026, 12, 10),
    )
    itops_ops.resolve_ticket(
        conn, rid(ticket), actor=ACTOR, resolved_on=date(2026, 12, 11), satisfaction=5
    )
    licence = itops_ops.register_licence(
        conn,
        actor=ACTOR,
        product="CAD",
        seats_total=10,
        annual_cost_cents=50_000,
        renews_on=date(2027, 6, 1),
    )
    itops_ops.allocate_seat(conn, rid(licence), actor=ACTOR, seats=4)
    with pytest.raises(StateError):
        itops_ops.allocate_seat(conn, rid(licence), actor=ACTOR, seats=7)
    report = itops_ops.itops_report(conn, *DECEMBER)
    assert report["seat_utilisation_permille"] == 400
    assert report["mean_satisfaction_x10"] == 50


def test_device_loan(conn: sqlite3.Connection) -> None:
    loan = itops_ops.loan_device(
        conn,
        actor=ACTOR,
        asset_tag="LT-1",
        borrower="Ben",
        loaned_on=date(2026, 12, 10),
        due_on=date(2026, 12, 20),
    )
    returned = itops_ops.return_device(conn, rid(loan), actor=ACTOR, returned_on=date(2026, 12, 18))
    assert returned["status"] == "returned"


def test_itops_cli(db_path: Path) -> None:
    ticket = cli_json(
        db_path,
        "helpdesk-ticket",
        "raise",
        "--requester",
        "Ana",
        "--subject",
        "VPN",
        "--priority",
        "high",
        "--opened-on",
        "2026-12-10",
    )
    assert ticket["status"] == "open"
