"""Operations reports: faults, customers, roaming, billing health."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, DEC, completed_session, make
from voltline.domain import charging, faults, invoicing, reports_ops, reservations, roaming
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_fault_summary_mttr(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    mttr_cp_id = rid(network["charge_point"])
    first = faults.open_fault(
        conn, actor=ACTOR, charge_point_id=mttr_cp_id, code="A", severity="high",
        reported_at=datetime(2026, 12, 10, 10, 0, tzinfo=UTC),
    )
    faults.resolve_fault(
        conn, rid(first), actor=ACTOR,
        moment=datetime(2026, 12, 10, 12, 0, tzinfo=UTC),
    )
    faults.open_fault(conn, actor=ACTOR, charge_point_id=mttr_cp_id, code="B",
                      severity="high")
    faults.open_fault(conn, actor=ACTOR, charge_point_id=mttr_cp_id, code="C",
                      severity="low")
    rows = reports_ops.fault_summary(conn)
    high = next(row for row in rows if row["severity"] == "high")
    assert high["open_faults"] == 1
    assert high["resolved"] == 1
    assert high["mttr_minutes_milli"] == 120_000
    low = next(row for row in rows if row["severity"] == "low")
    assert low["mttr_minutes_milli"] == 0


def test_top_customers(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network)
    other = make(conn, "customer", name="Big Spender")
    completed_session(conn, network, day=11, end_meter=41_000_000, customer=other)
    rows = reports_ops.top_customers(conn, *DEC, limit=10)
    assert rows[0]["name"] == "Big Spender"
    assert rows[0]["spend_cents"] == 40 * 45 + 50
    assert rows[1]["spend_cents"] == 950
    with pytest.raises(ValidationError):
        reports_ops.top_customers(conn, *DEC, limit=0)


def test_roaming_summary(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    partner = make(conn, "roaming_partner", code="ROAMCO")
    session = roaming.authorize_roaming_session(
        conn, actor=ACTOR, partner_id=rid(partner),
        connector_id=rid(network["connector"]),
        tariff_id=rid(network["tariff"]), start_meter_mwh=1_000_000,
        external_id="EXT-R", started_at=datetime(2026, 12, 10, 10, tzinfo=UTC),
    )
    charging.stop_session(
        conn, rid(session), actor=ACTOR, end_meter_mwh=21_000_000,
        ended_at=datetime(2026, 12, 10, 11, tzinfo=UTC),
    )
    rows = reports_ops.roaming_summary(conn, *DEC)
    assert rows[0]["partner_code"] == "ROAMCO"
    assert rows[0]["gross_cents"] == 950
    assert rows[0]["sessions"] == 1


def test_overdue_and_maintenance_reports(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network)
    invoice = invoicing.generate_invoice(
        conn, actor=ACTOR, customer_id=rid(network["customer"]),
        period_start=DEC[0], period_end=DEC[1], due_days=5,
    )
    invoicing.issue_invoice(conn, rid(invoice), actor=ACTOR)
    rows = reports_ops.overdue_invoices(conn, date(2027, 1, 20))
    assert len(rows) == 1
    assert rows[0]["outstanding_cents"] == 950
    assert rows[0]["days_overdue"] == 15
    faults.schedule_maintenance(
        conn, actor=ACTOR, charge_point_id=rid(network["charge_point"]),
        title="Inspect", scheduled_for=date(2027, 1, 25),
    )
    due = reports_ops.maintenance_due(conn, date(2027, 1, 20), horizon_days=30)
    assert len(due) == 1
    assert due[0]["title"] == "Inspect"
    far = reports_ops.maintenance_due(conn, date(2026, 12, 1), horizon_days=7)
    assert far == []


def test_charge_point_health(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "connector", charge_point_id=network["charge_point"]["id"],
         label="B", status="faulted")
    faults.open_fault(
        conn, actor=ACTOR, charge_point_id=rid(network["charge_point"]),
        code="LED", severity="low",
    )
    rows = reports_ops.charge_point_health(conn)
    assert len(rows) == 1
    assert rows[0]["connectors"] == 2
    assert rows[0]["available_connectors"] == 1
    assert rows[0]["open_faults"] == 1
    assert rows[0]["active_sessions"] == 0


def test_reservation_outcomes_and_settlement_totals(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    reservations.book_reservation(
        conn, actor=ACTOR, connector_id=rid(network["connector"]),
        customer_id=rid(network["customer"]),
        starts_at=datetime(2026, 12, 20, 10, tzinfo=UTC),
        ends_at=datetime(2026, 12, 20, 11, tzinfo=UTC),
        hold_fee_cents=300,
    )
    rows = reports_ops.reservation_outcomes(conn, *DEC)
    assert rows == [{"status": "booked", "reservations": 1, "hold_fees_cents": 300}]
    partner = make(conn, "roaming_partner")
    roaming.generate_settlement(
        conn, actor=ACTOR, partner_id=rid(partner),
        period_start=DEC[0], period_end=DEC[1],
    )
    totals = reports_ops.settlement_totals(conn)
    assert totals[0]["status"] == "draft"
    assert totals[0]["settlements"] == 1
