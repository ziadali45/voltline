"""Vouchers: batch quantity, balances, reversal and expiry."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR
from voltline.domain import voucher_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _batch(conn: sqlite3.Connection, **kw: object) -> Record:
    batch_values: dict[str, object] = {
        "actor": ACTOR, "name": "Winter top-up", "face_cents": 5000,
        "quantity": 2, "valid_from": date(2026, 12, 1),
        "valid_until": date(2027, 3, 31), **kw}
    batch = voucher_ops.create_batch(
        conn, **batch_values)  # type: ignore[arg-type]
    return voucher_ops.set_batch_status(
        conn, rid(batch), actor=ACTOR, status="active")


def _issued(conn: sqlite3.Connection, batch: Record,
            code: str = "WINTER-001") -> Record:
    return voucher_ops.issue_voucher(
        conn, rid(batch), actor=ACTOR, code=code,
        issued_on=date(2026, 12, 5))


def test_batch_and_issue_quantity(conn: sqlite3.Connection) -> None:
    draft = voucher_ops.create_batch(
        conn, actor=ACTOR, name="Draft run", face_cents=1000, quantity=1,
        valid_from=date(2026, 12, 1), valid_until=date(2027, 1, 31))
    with pytest.raises(StateError, match="issue from"):
        voucher_ops.issue_voucher(
            conn, rid(draft), actor=ACTOR, code="DRAFT-1",
            issued_on=date(2026, 12, 5))
    batch = _batch(conn)
    first = _issued(conn, batch)
    assert first["balance_cents"] == 5000
    assert first["expires_on"] == "2027-03-31"
    _issued(conn, batch, "WINTER-002")
    with pytest.raises(StateError) as exhausted:
        _issued(conn, batch, "WINTER-003")
    assert exhausted.value.code == "batch_exhausted"
    summary = voucher_ops.batch_summary(conn, rid(batch))
    assert summary["issued_count"] == 2
    assert summary["outstanding_cents"] == 10000


def test_redeem_part_spend_and_reverse(conn: sqlite3.Connection) -> None:
    batch = _batch(conn)
    voucher = _issued(conn, batch)
    redemption = voucher_ops.redeem_voucher(
        conn, rid(voucher), actor=ACTOR, amount_cents=2000,
        redeemed_on=date(2026, 12, 10))
    part = voucher_ops.batch_summary(conn, rid(batch))
    assert part["redeemed_cents"] == 2000
    assert part["outstanding_cents"] == 3000
    with pytest.raises(ValidationError) as exceeds:
        voucher_ops.redeem_voucher(
            conn, rid(voucher), actor=ACTOR, amount_cents=3001,
            redeemed_on=date(2026, 12, 11))
    assert exceeds.value.code == "redemption_exceeds_balance"
    voucher_ops.reverse_redemption(
        conn, rid(redemption), actor=ACTOR, reason="charged twice")
    restored = voucher_ops.batch_summary(conn, rid(batch))
    assert restored["outstanding_cents"] == 5000
    assert restored["redeemed_cents"] == 0
    spent = voucher_ops.redeem_voucher(
        conn, rid(voucher), actor=ACTOR, amount_cents=5000,
        redeemed_on=date(2026, 12, 12))
    assert spent["amount_cents"] == 5000
    with pytest.raises(StateError, match="redeem"):
        voucher_ops.redeem_voucher(
            conn, rid(voucher), actor=ACTOR, amount_cents=1,
            redeemed_on=date(2026, 12, 13))

