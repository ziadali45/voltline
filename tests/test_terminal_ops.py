"""Terminals: sale answers, refunds, settlement net of fee."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR
from voltline.domain import terminal_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid

SOLD = date(2026, 12, 10)


def _terminal(conn: sqlite3.Connection, network: dict[str, Record],
              **kw: object) -> Record:
    terminal_values: dict[str, object] = {
        "actor": ACTOR, "site_id": rid(network["site"]),
        "serial": "TERM-001", "model": "PayPoint X2", "fee_bps": 150,
        "cert_expires_on": date(2027, 6, 30), **kw}
    terminal = terminal_ops.register_terminal(
        conn, **terminal_values)  # type: ignore[arg-type]
    return terminal_ops.set_terminal_status(
        conn, rid(terminal), actor=ACTOR, status="active",
        today=date(2026, 12, 1))


def _sale(conn: sqlite3.Connection, terminal: Record,
          amount: int = 10000) -> Record:
    return terminal_ops.record_sale(
        conn, rid(terminal), actor=ACTOR, amount_cents=amount,
        card_last4="4242", sold_on=SOLD, auth_code="AUTH42")


def test_sale_answers_and_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    terminal = _terminal(conn, network)
    approved = _sale(conn, terminal)
    assert approved["status"] == "approved"
    declined = terminal_ops.record_sale(
        conn, rid(terminal), actor=ACTOR, amount_cents=5000,
        card_last4="4242", sold_on=SOLD, approved=False,
        decline_reason="insufficient funds")
    assert declined["status"] == "declined"
    with pytest.raises(ValidationError) as auth:
        terminal_ops.record_sale(
            conn, rid(terminal), actor=ACTOR, amount_cents=100,
            card_last4="4242", sold_on=SOLD)
    assert auth.value.code == "blank_auth_code"
    with pytest.raises(ValidationError) as card:
        terminal_ops.record_sale(
            conn, rid(terminal), actor=ACTOR, amount_cents=100,
            card_last4="42", sold_on=SOLD, auth_code="A1")
    assert card.value.code == "bad_card_last4"
    summary = terminal_ops.terminal_summary(conn, rid(terminal))
    assert summary["gross_cents"] == 10000
    assert summary["decline_permille"] == 500


def test_refund_then_settlement_net(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    terminal = _terminal(conn, network)
    first = _sale(conn, terminal, 10000)
    _sale(conn, terminal, 20000)
    terminal_ops.record_sale(
        conn, rid(terminal), actor=ACTOR, amount_cents=7000,
        card_last4="4242", sold_on=SOLD, approved=False,
        decline_reason="card blocked")
    part_refunded = terminal_ops.refund_sale(
        conn, rid(first), actor=ACTOR, amount_cents=2500)
    assert part_refunded["status"] == "approved"
    settlement = terminal_ops.close_settlement(
        conn, rid(terminal), actor=ACTOR, settlement_day=SOLD)
    # Gross 30000, refunds 2500, fee 1.5% of 27500 = 413 (rounded).
    assert settlement["sale_count"] == 2
    assert settlement["gross_cents"] == 30000
    assert settlement["fee_cents"] == 413
    assert settlement["net_cents"] == 27087
    with pytest.raises(StateError) as settled:
        terminal_ops.refund_sale(
            conn, rid(first), actor=ACTOR, amount_cents=1)
    assert settled.value.code == "sale_settled"
    paid = terminal_ops.pay_settlement(
        conn, rid(settlement), actor=ACTOR, paid_on=date(2026, 12, 12))
    assert paid["status"] == "paid"

