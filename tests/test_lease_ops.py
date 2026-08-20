"""Site leases: rent schedules, reviews, break notice, arrears."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json
from voltline.domain import lease_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _lease(
    conn: sqlite3.Connection, network: dict[str, Record], reference: str = "LEASE-001", **kw: object
) -> Record:
    return lease_ops.draft_lease(
        conn,
        **{
            "actor": ACTOR,
            "site_id": rid(network["site"]),
            "landlord": "Northgate Estates",
            "lease_reference": reference,
            "starts_on": date(2027, 1, 1),
            "ends_on": date(2032, 1, 1),
            "rent_cents": 120_000,
            "rent_frequency": "quarterly",
            "break_on": date(2029, 1, 1),
            "notice_days": 90,
            "deposit_cents": 360_000,
            **kw,
        },
    )  # type: ignore[arg-type]


def _active(
    conn: sqlite3.Connection, network: dict[str, Record], reference: str = "LEASE-001", **kw: object
) -> Record:
    lease = _lease(conn, network, reference, **kw)
    lease_ops.activate_lease(conn, rid(lease), actor=ACTOR)
    return lease


def _payments(conn: sqlite3.Connection, lease_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM lease_payments WHERE site_lease_id = ? ORDER BY period_start", (lease_id,)
    ).fetchall()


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


def test_short_final_period_pro_rated(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    lease = _active(
        conn,
        network,
        "LEASE-SHORT",
        ends_on=date(2027, 8, 15),
        break_on=None,
        rent_frequency="monthly",
        rent_cents=31_000,
    )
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
    rival = _lease(
        conn,
        network,
        "LEASE-RIVAL",
        starts_on=date(2030, 1, 1),
        ends_on=date(2035, 1, 1),
        break_on=None,
    )
    with pytest.raises(StateError) as overlap:
        lease_ops.activate_lease(conn, rid(rival), actor=ACTOR)
    assert overlap.value.code == "lease_overlap"
    successor = _lease(
        conn,
        network,
        "LEASE-NEXT",
        starts_on=date(2032, 1, 1),
        ends_on=date(2037, 1, 1),
        break_on=None,
    )
    result = lease_ops.activate_lease(conn, rid(successor), actor=ACTOR)
    assert result["instalments_created"] == 20


def test_draft_validation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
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
    lease_ops.pay_rent(
        conn, int(first["id"]), actor=ACTOR, paid_on=date(2027, 1, 3), payment_reference="BANK-1"
    )
    result = lease_ops.record_rent_review(
        conn,
        rid(lease),
        actor=ACTOR,
        kind="index",
        effective_on=date(2028, 1, 1),
        new_rent_cents=126_000,
        basis="CPI energy index, December 2027",
    )
    assert result["change_cents"] == 6_000
    assert result["review"]["change_bps"] == 500
    assert result["instalments_repriced"] == 16
    payments = _payments(conn, rid(lease))
    assert payments[0]["amount_cents"] == 120_000
    assert payments[3]["amount_cents"] == 120_000
    assert payments[4]["amount_cents"] == 126_000
    with pytest.raises(ValidationError) as unchanged:
        lease_ops.record_rent_review(
            conn,
            rid(lease),
            actor=ACTOR,
            kind="market",
            effective_on=date(2029, 1, 1),
            new_rent_cents=126_000,
            basis="valuer report",
        )
    assert unchanged.value.code == "review_unchanged"


def test_late_sweep_and_waiver(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    lease = _active(
        conn, network, rent_frequency="monthly", ends_on=date(2027, 7, 1), break_on=None
    )
    swept = lease_ops.sweep_late_rent(conn, actor=ACTOR, today=date(2027, 3, 15))
    assert swept["marked_late"] == 3
    payments = _payments(conn, rid(lease))
    assert [p["status"] for p in payments[:4]] == ["late"] * 3 + ["due"]
    waived = lease_ops.waive_rent(
        conn,
        int(payments[0]["id"]),
        actor=ACTOR,
        reason="landlord goodwill after access road closure",
    )
    assert waived["status"] == "waived"
    paid = lease_ops.pay_rent(
        conn,
        int(payments[1]["id"]),
        actor=ACTOR,
        paid_on=date(2027, 3, 16),
        payment_reference="BANK-LATE",
    )
    assert paid["status"] == "paid"
    with pytest.raises(StateError) as repay:
        lease_ops.pay_rent(
            conn,
            int(payments[1]["id"]),
            actor=ACTOR,
            paid_on=date(2027, 3, 17),
            payment_reference="BANK-2",
        )
    assert repay.value.code == "rent_not_due"


def test_break_notice_window_arithmetic(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    lease = _active(conn, network)
    with pytest.raises(StateError) as too_late:
        lease_ops.serve_notice(
            conn, rid(lease), actor=ACTOR, served_on=date(2028, 11, 1), use_break=True
        )
    assert too_late.value.code == "notice_too_late"
    served = lease_ops.serve_notice(
        conn, rid(lease), actor=ACTOR, served_on=date(2028, 9, 15), use_break=True
    )
    assert served["ends_on"] == "2029-01-01"
    assert served["notice_deadline"] == "2028-10-03"
    assert served["days_to_spare"] == 18
    assert served["lease"]["status"] == "notice_served"


def test_end_lease_refuses_with_rent_outstanding(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    lease = _active(
        conn, network, rent_frequency="monthly", ends_on=date(2027, 4, 1), break_on=None
    )
    with pytest.raises(StateError) as owed:
        lease_ops.end_lease(
            conn, rid(lease), actor=ACTOR, ended_on=date(2027, 4, 1), reason="term expired"
        )
    assert owed.value.code == "rent_outstanding"
    for payment in _payments(conn, rid(lease)):
        lease_ops.pay_rent(
            conn,
            int(payment["id"]),
            actor=ACTOR,
            paid_on=date.fromisoformat(payment["period_start"]),
            payment_reference=f"BANK-{payment['id']}",
        )
    ended = lease_ops.end_lease(
        conn,
        rid(lease),
        actor=ACTOR,
        ended_on=date(2027, 4, 1),
        reason="term expired, site handed back",
    )
    assert ended["status"] == "ended"


def test_lease_summary_and_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    lease = _active(conn, network)
    first = _payments(conn, rid(lease))[0]
    lease_ops.pay_rent(
        conn, int(first["id"]), actor=ACTOR, paid_on=date(2027, 1, 2), payment_reference="BANK-1"
    )
    summary = lease_ops.lease_summary(conn, rid(lease), date(2027, 6, 1))
    assert summary["payments_by_status"]["paid"] == {"count": 1, "cents": 120_000}
    assert summary["next_due"]["due_on"] == "2027-04-01"
    assert summary["break_notice_deadline"] == "2028-10-03"
    report = lease_ops.lease_report(conn, date(2027, 1, 1), date(2027, 12, 31))
    assert report["instalments_due"] == 4
    assert report["rent_by_landlord_cents"] == {"Northgate Estates": 480_000}
    breaks = lease_ops.lease_report(conn, date(2028, 1, 1), date(2029, 12, 31))
    assert breaks["breaks_in_period"][0]["lease_reference"] == "LEASE-001"
    assert breaks["breaks_in_period"][0]["notice_deadline"] == "2028-10-03"


def test_lease_cli_round_trip(db_path: Path) -> None:
    site = cli_json(
        db_path,
        "site",
        "create",
        "--name",
        "Lease Yard",
        "--code",
        "LEASEYARD",
        "--grid-capacity-kw",
        "400",
        "--status",
        "active",
    )
    lease = cli_json(
        db_path,
        "site-lease",
        "draft",
        "--site-id",
        str(site["id"]),
        "--landlord",
        "Northgate Estates",
        "--lease-reference",
        "LEASE-CLI",
        "--starts-on",
        "2027-01-01",
        "--ends-on",
        "2030-01-01",
        "--rent-cents",
        "90000",
        "--rent-frequency",
        "monthly",
        "--break-on",
        "2028-07-01",
        "--notice-days",
        "60",
    )
    activated = cli_json(db_path, "site-lease", "activate", str(lease["id"]))
    assert activated["instalments_created"] == 36
    summary = cli_json(db_path, "site-lease", "summary", str(lease["id"]), "--today", "2027-02-01")
    assert summary["next_due"]["amount_cents"] == 90_000
    notice = cli_json(
        db_path,
        "site-lease",
        "serve-notice",
        str(lease["id"]),
        "--served-on",
        "2028-04-01",
        "--use-break",
        "true",
    )
    assert notice["ends_on"] == "2028-07-01"


def test_lease_review_and_notice_guards(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    draft = _lease(conn, network, "LEASE-DRAFT")
    with pytest.raises(StateError) as review_draft:
        lease_ops.record_rent_review(
            conn,
            rid(draft),
            actor=ACTOR,
            kind="index",
            effective_on=date(2028, 1, 1),
            new_rent_cents=130_000,
            basis="CPI",
        )
    assert review_draft.value.code == "lease_not_live"
    lease = _active(conn, network)
    with pytest.raises(ValidationError) as kind:
        lease_ops.record_rent_review(
            conn,
            rid(lease),
            actor=ACTOR,
            kind="guesswork",
            effective_on=date(2028, 1, 1),
            new_rent_cents=130_000,
            basis="CPI",
        )
    assert kind.value.code == "bad_review_kind"
    with pytest.raises(ValidationError) as negative:
        lease_ops.record_rent_review(
            conn,
            rid(lease),
            actor=ACTOR,
            kind="index",
            effective_on=date(2028, 1, 1),
            new_rent_cents=-1,
            basis="CPI",
        )
    assert negative.value.code == "bad_rent"
    with pytest.raises(ValidationError) as outside:
        lease_ops.record_rent_review(
            conn,
            rid(lease),
            actor=ACTOR,
            kind="index",
            effective_on=date(2033, 1, 1),
            new_rent_cents=130_000,
            basis="CPI",
        )
    assert outside.value.code == "review_outside_term"
    first = _payments(conn, rid(lease))[0]
    with pytest.raises(ValidationError) as early_pay:
        lease_ops.pay_rent(
            conn,
            int(first["id"]),
            actor=ACTOR,
            paid_on=date(2026, 12, 15),
            payment_reference="BANK-EARLY",
        )
    assert early_pay.value.code == "paid_before_period"
    lease_ops.pay_rent(
        conn, int(first["id"]), actor=ACTOR, paid_on=date(2027, 1, 2), payment_reference="BANK-1"
    )
    with pytest.raises(StateError) as waive_paid:
        lease_ops.waive_rent(conn, int(first["id"]), actor=ACTOR, reason="goodwill")
    assert waive_paid.value.code == "rent_not_due"
    served = lease_ops.serve_notice(conn, rid(lease), actor=ACTOR, served_on=date(2031, 9, 1))
    assert served["ends_on"] == "2032-01-01"
    with pytest.raises(StateError) as reserve:
        lease_ops.serve_notice(conn, rid(lease), actor=ACTOR, served_on=date(2031, 9, 2))
    assert reserve.value.code == "lease_not_active"


def test_lease_without_break_clause(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    lease = _active(conn, network, "LEASE-NOBREAK", break_on=None)
    with pytest.raises(StateError) as no_break:
        lease_ops.serve_notice(
            conn, rid(lease), actor=ACTOR, served_on=date(2028, 1, 1), use_break=True
        )
    assert no_break.value.code == "no_break_clause"
    summary = lease_ops.lease_summary(conn, rid(lease), date(2027, 6, 1))
    assert summary["break_on"] is None
    assert summary["break_notice_deadline"] is None
