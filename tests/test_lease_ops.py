"""Site leases: rent schedules, reviews, break notice, arrears."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR
from voltline.domain import lease_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _lease(conn: sqlite3.Connection, network: dict[str, Record],
           reference: str = "LEASE-001", **kw: object) -> Record:
    return lease_ops.draft_lease(conn, **{
        "actor": ACTOR, "site_id": rid(network["site"]),
        "landlord": "Northgate Estates", "lease_reference": reference,
        "starts_on": date(2027, 1, 1), "ends_on": date(2032, 1, 1),
        "rent_cents": 120_000, "rent_frequency": "quarterly",
        "break_on": date(2029, 1, 1), "notice_days": 90,
        "deposit_cents": 360_000, **kw})  # type: ignore[arg-type]


def _active(conn: sqlite3.Connection, network: dict[str, Record],
            reference: str = "LEASE-001", **kw: object) -> Record:
    lease = _lease(conn, network, reference, **kw)
    lease_ops.activate_lease(conn, rid(lease), actor=ACTOR)
    return lease


def _payments(conn: sqlite3.Connection, lease_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM lease_payments WHERE site_lease_id = ?"
        " ORDER BY period_start", (lease_id,)).fetchall()


def test_activation_generates_quarterly_schedule(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    lease = _lease(conn, network)
    result = lease_ops.activate_lease(conn, rid(lease), actor=ACTOR)
    assert result["instalments_created"] == 20
    assert result["total_rent_cents"] == 20 * 120_000
    payments = _payments(conn, rid(lease))
    assert payments[0]["period_start"] == "2027-01-01"
    assert payments[0]["period_end"] == "2027-03-31"
    assert payments[-1]["period_start"] == "2031-10-01"
    assert payments[-1]["period_end"] == "2031-12-31"
    with pytest.raises(StateError) as again:
        lease_ops.activate_lease(conn, rid(lease), actor=ACTOR)
    assert again.value.code == "lease_not_draft"


def test_short_final_period_pro_rated(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    lease = _active(conn, network, "LEASE-SHORT",
                    ends_on=date(2027, 8, 15), break_on=None,
                    rent_frequency="monthly", rent_cents=31_000)
    payments = _payments(conn, rid(lease))
    assert len(payments) == 8
    # 1-14 August of a 31-day month at 31,000 is exactly 14,000.
    assert payments[-1]["period_start"] == "2027-08-01"
    assert payments[-1]["amount_cents"] == 14_000
    assert payments[0]["amount_cents"] == 31_000


def test_overlapping_live_lease_refuses(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _active(conn, network, "LEASE-FIRST")
    rival = _lease(conn, network, "LEASE-RIVAL",
                   starts_on=date(2030, 1, 1), ends_on=date(2035, 1, 1),
                   break_on=None)
    with pytest.raises(StateError) as overlap:
        lease_ops.activate_lease(conn, rid(rival), actor=ACTOR)
    assert overlap.value.code == "lease_overlap"
    successor = _lease(conn, network, "LEASE-NEXT",
                       starts_on=date(2032, 1, 1), ends_on=date(2037, 1, 1),
                       break_on=None)
    result = lease_ops.activate_lease(conn, rid(successor), actor=ACTOR)
    assert result["instalments_created"] == 20


def test_draft_validation(conn: sqlite3.Connection,
                          network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as term:
        _lease(conn, network, "LEASE-BAD", ends_on=date(2027, 1, 1))
    assert term.value.code == "bad_lease_term"
    with pytest.raises(ValidationError) as frequency:
        _lease(conn, network, "LEASE-FREQ", rent_frequency="weekly")
    assert frequency.value.code == "bad_rent_frequency"
    with pytest.raises(ValidationError) as break_date:
        _lease(conn, network, "LEASE-BREAK", break_on=date(2033, 1, 1))
    assert break_date.value.code == "bad_break_date"
    _lease(conn, network, "LEASE-DUP")
    with pytest.raises(StateError) as duplicate:
        _lease(conn, network, "LEASE-DUP")
    assert duplicate.value.code == "lease_taken"


def test_rent_review_reprices_future_instalments_only(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    lease = _active(conn, network)
    first = _payments(conn, rid(lease))[0]
    lease_ops.pay_rent(conn, int(first["id"]), actor=ACTOR,
                       paid_on=date(2027, 1, 3), payment_reference="BANK-1")
    result = lease_ops.record_rent_review(
        conn, rid(lease), actor=ACTOR, kind="index",
        effective_on=date(2028, 1, 1), new_rent_cents=126_000,
        basis="CPI energy index, December 2027")
    assert result["change_cents"] == 6_000
    assert result["review"]["change_bps"] == 500
    assert result["instalments_repriced"] == 16
    payments = _payments(conn, rid(lease))
    assert payments[0]["amount_cents"] == 120_000
    assert payments[3]["amount_cents"] == 120_000
    assert payments[4]["amount_cents"] == 126_000
    with pytest.raises(ValidationError) as unchanged:
        lease_ops.record_rent_review(
            conn, rid(lease), actor=ACTOR, kind="market",
            effective_on=date(2029, 1, 1), new_rent_cents=126_000,
            basis="valuer report")
    assert unchanged.value.code == "review_unchanged"


def test_late_sweep_and_waiver(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    lease = _active(conn, network, rent_frequency="monthly",
                    ends_on=date(2027, 7, 1), break_on=None)
    swept = lease_ops.sweep_late_rent(conn, actor=ACTOR, today=date(2027, 3, 15))
    assert swept["marked_late"] == 3
    payments = _payments(conn, rid(lease))
    assert [p["status"] for p in payments[:4]] == ["late"] * 3 + ["due"]
    waived = lease_ops.waive_rent(
        conn, int(payments[0]["id"]), actor=ACTOR,
        reason="landlord goodwill after access road closure")
    assert waived["status"] == "waived"
    paid = lease_ops.pay_rent(
        conn, int(payments[1]["id"]), actor=ACTOR, paid_on=date(2027, 3, 16),
        payment_reference="BANK-LATE")
    assert paid["status"] == "paid"
    with pytest.raises(StateError) as repay:
        lease_ops.pay_rent(conn, int(payments[1]["id"]), actor=ACTOR,
                           paid_on=date(2027, 3, 17), payment_reference="BANK-2")
    assert repay.value.code == "rent_not_due"


