"""Terminals: sale answers, refunds, settlement net of fee."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import terminal_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid

SOLD = date(2026, 12, 10)


def _terminal(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    terminal_values: dict[str, object] = {
        "actor": ACTOR,
        "site_id": rid(network["site"]),
        "serial": "TERM-001",
        "model": "PayPoint X2",
        "fee_bps": 150,
        "cert_expires_on": date(2027, 6, 30),
        **kw,
    }
    terminal = terminal_ops.register_terminal(conn, **terminal_values)  # type: ignore[arg-type]
    return terminal_ops.set_terminal_status(
        conn, rid(terminal), actor=ACTOR, status="active", today=date(2026, 12, 1)
    )


def _sale(conn: sqlite3.Connection, terminal: Record, amount: int = 10000) -> Record:
    return terminal_ops.record_sale(
        conn,
        rid(terminal),
        actor=ACTOR,
        amount_cents=amount,
        card_last4="4242",
        sold_on=SOLD,
        auth_code="AUTH42",
    )


def test_sale_answers_and_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    terminal = _terminal(conn, network)
    approved = _sale(conn, terminal)
    assert approved["status"] == "approved"
    declined = terminal_ops.record_sale(
        conn,
        rid(terminal),
        actor=ACTOR,
        amount_cents=5000,
        card_last4="4242",
        sold_on=SOLD,
        approved=False,
        decline_reason="insufficient funds",
    )
    assert declined["status"] == "declined"
    with pytest.raises(ValidationError) as auth:
        terminal_ops.record_sale(
            conn, rid(terminal), actor=ACTOR, amount_cents=100, card_last4="4242", sold_on=SOLD
        )
    assert auth.value.code == "blank_auth_code"
    with pytest.raises(ValidationError) as card:
        terminal_ops.record_sale(
            conn,
            rid(terminal),
            actor=ACTOR,
            amount_cents=100,
            card_last4="42",
            sold_on=SOLD,
            auth_code="A1",
        )
    assert card.value.code == "bad_card_last4"
    summary = terminal_ops.terminal_summary(conn, rid(terminal))
    assert summary["gross_cents"] == 10000
    assert summary["decline_permille"] == 500


def test_refund_then_settlement_net(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    terminal = _terminal(conn, network)
    first = _sale(conn, terminal, 10000)
    _sale(conn, terminal, 20000)
    terminal_ops.record_sale(
        conn,
        rid(terminal),
        actor=ACTOR,
        amount_cents=7000,
        card_last4="4242",
        sold_on=SOLD,
        approved=False,
        decline_reason="card blocked",
    )
    part_refunded = terminal_ops.refund_sale(conn, rid(first), actor=ACTOR, amount_cents=2500)
    assert part_refunded["status"] == "approved"
    settlement = terminal_ops.close_settlement(
        conn, rid(terminal), actor=ACTOR, settlement_day=SOLD
    )
    # Gross 30000, refunds 2500, fee 1.5% of 27500 = 413 (rounded).
    assert settlement["sale_count"] == 2
    assert settlement["gross_cents"] == 30000
    assert settlement["fee_cents"] == 413
    assert settlement["net_cents"] == 27087
    with pytest.raises(StateError) as settled:
        terminal_ops.refund_sale(conn, rid(first), actor=ACTOR, amount_cents=1)
    assert settled.value.code == "sale_settled"
    paid = terminal_ops.pay_settlement(
        conn, rid(settlement), actor=ACTOR, paid_on=date(2026, 12, 12)
    )
    assert paid["status"] == "paid"


def test_cert_expiry_and_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    terminal = _terminal(conn, network, cert_expires_on=date(2026, 12, 20))
    _sale(conn, terminal, 10000)
    with pytest.raises(StateError) as expired:
        terminal_ops.record_sale(
            conn,
            rid(terminal),
            actor=ACTOR,
            amount_cents=100,
            card_last4="4242",
            sold_on=date(2026, 12, 21),
            auth_code="LATE1",
        )
    assert expired.value.code == "cert_expired"
    soon = terminal_ops.certs_expiring(conn, date(2026, 12, 1), within_days=60)
    assert soon["terminal_count"] == 1
    terminal_ops.close_settlement(conn, rid(terminal), actor=ACTOR, settlement_day=SOLD)
    report = terminal_ops.terminal_report(conn, *DECEMBER)
    assert report["gross_cents"] == 10000
    assert report["net_cents"] == 9850


def test_terminal_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    terminal = cli_json(
        db_path,
        "payment-terminal",
        "register",
        "--site-id",
        "1",
        "--serial",
        "TERM-001",
        "--model",
        "PayPoint X2",
        "--cert-expires-on",
        "2027-06-30",
        "--fee-bps",
        "150",
    )
    terminal_id = str(terminal["id"])
    cli_json(
        db_path,
        "payment-terminal",
        "set-status",
        terminal_id,
        "--status",
        "active",
        "--today",
        "2026-12-01",
    )
    sale = cli_json(
        db_path,
        "payment-terminal",
        "sell",
        terminal_id,
        "--amount-cents",
        "10000",
        "--card-last4",
        "4242",
        "--sold-on",
        "2026-12-10",
        "--auth-code",
        "AUTH42",
    )
    assert sale["status"] == "approved"
    settlement = cli_json(
        db_path, "payment-terminal", "settle", terminal_id, "--settlement-day", "2026-12-10"
    )
    assert settlement["net_cents"] == 9850


def test_terminal_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as fee:
        _terminal(conn, network, fee_bps=1001)
    assert fee.value.code == "bad_fee_bps"
    terminal = _terminal(conn, network)
    with pytest.raises(ValidationError) as status:
        terminal_ops.set_terminal_status(conn, rid(terminal), actor=ACTOR, status="registered")
    assert status.value.code == "bad_terminal_status"
    with pytest.raises(StateError) as unchanged:
        terminal_ops.set_terminal_status(conn, rid(terminal), actor=ACTOR, status="active")
    assert unchanged.value.code == "terminal_unchanged"
    suspended = terminal_ops.set_terminal_status(
        conn, rid(terminal), actor=ACTOR, status="suspended", reason="acquirer review"
    )
    assert suspended["status"] == "suspended"
    retired = terminal_ops.set_terminal_status(conn, rid(terminal), actor=ACTOR, status="retired")
    assert retired["status"] == "retired"
    with pytest.raises(StateError) as gone:
        terminal_ops.set_terminal_status(conn, rid(terminal), actor=ACTOR, status="active")
    assert gone.value.code == "terminal_retired"
