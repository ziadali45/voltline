"""Debt: plans split balances, payments settle in order."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import debt_ops
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.store import Record, rid


def _case(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    case_values: dict[str, object] = {
        "actor": ACTOR,
        "customer_id": rid(network["customer"]),
        "balance_cents": 10_000,
        "opened_on": date(2026, 12, 1),
        **kw,
    }
    return debt_ops.open_case(conn, **case_values)  # type: ignore[arg-type]


def test_plan_splits_balance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    case = _case(conn, network)
    with pytest.raises(StateError) as duplicate:
        _case(conn, network)
    assert duplicate.value.code == "case_already_open"
    plan = debt_ops.agree_plan(
        conn, rid(case), actor=ACTOR, instalment_count=3, starts_on=date(2027, 1, 1)
    )
    assert plan["instalment_cents"] == 3333
    rows = conn.execute(
        "SELECT amount_cents, due_on FROM plan_instalments ORDER BY sequence"
    ).fetchall()
    assert [row["amount_cents"] for row in rows] == [3333, 3333, 3334]
    assert rows[2]["due_on"] == "2027-03-02"


def test_payments_settle_and_close(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    case = _case(conn, network)
    debt_ops.agree_plan(
        conn, rid(case), actor=ACTOR, instalment_count=2, starts_on=date(2027, 1, 1)
    )
    with pytest.raises(ValidationError) as over:
        debt_ops.record_payment(
            conn, rid(case), actor=ACTOR, amount_cents=10_001, paid_on=date(2027, 1, 2)
        )
    assert over.value.code == "overpayment"
    part = debt_ops.record_payment(
        conn, rid(case), actor=ACTOR, amount_cents=6000, paid_on=date(2027, 1, 2)
    )
    assert part["recovered_cents"] == 6000
    assert part["status"] == "plan_agreed"
    done = debt_ops.record_payment(
        conn, rid(case), actor=ACTOR, amount_cents=4000, paid_on=date(2027, 2, 2)
    )
    assert done["status"] == "settled"
    summary = debt_ops.case_summary(conn, rid(case))
    assert summary["recovered_permille"] == 1000


def test_contacts_and_write_off(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    case = _case(conn, network)
    debt_ops.agree_plan(
        conn, rid(case), actor=ACTOR, instalment_count=2, starts_on=date(2026, 12, 1)
    )
    contact = debt_ops.log_contact(
        conn,
        rid(case),
        actor=ACTOR,
        channel="phone",
        outcome="promised",
        contacted_on=date(2026, 12, 5),
        note="pays Friday",
    )
    assert contact["outcome"] == "promised"
    swept = debt_ops.sweep_instalments(conn, actor=ACTOR, today=date(2026, 12, 15))
    assert swept["marked_overdue"] == 1
    written = debt_ops.write_off(
        conn, rid(case), actor=ACTOR, reason="debtor untraceable", closed_on=date(2027, 3, 1)
    )
    assert written["status"] == "written_off"
    report = debt_ops.debt_report(conn, *DECEMBER)
    assert report["balance_cents"] == 10_000


def test_debt_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    case = cli_json(
        db_path,
        "debt-case",
        "open-case",
        "--customer-id",
        str(cli_network["customer"]),
        "--balance-cents",
        "5000",
        "--opened-on",
        "2026-12-01",
    )
    assert case["status"] == "open"
    plan = cli_json(
        db_path,
        "debt-case",
        "agree-plan",
        str(case["id"]),
        "--instalment-count",
        "5",
        "--starts-on",
        "2027-01-01",
    )
    assert plan["instalment_cents"] == 1000


def test_debt_trend_empty_estate(conn: sqlite3.Connection) -> None:
    debt_trend = debt_ops.debt_trend(conn, *DECEMBER)
    assert debt_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert debt_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert debt_trend["period_days"] == 31
    assert debt_trend["case_count_current"] == 0
    assert debt_trend["case_count_delta"] == 0
    assert debt_trend["balance_cents_current"] == 0
    assert debt_trend["balance_cents_delta"] == 0
    assert debt_trend["recovered_cents_current"] == 0
    assert debt_trend["recovered_cents_delta"] == 0
    assert debt_trend["metrics_up"] == 0
    assert debt_trend["metrics_down"] == 0
    assert debt_trend["metrics_flat"] == 4


def test_debt_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as debt_trend_refusal:
        debt_ops.debt_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert debt_trend_refusal.value.code == "bad_period"


def test_debt_trend_cli(db_path: Path) -> None:
    debt_trend_code, debt_trend_payload, debt_trend_err = run_json(
        db_path, "debt-case", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert debt_trend_code == 0, debt_trend_err
    assert isinstance(debt_trend_payload, dict)
    assert debt_trend_payload["period_days"] == 31
    assert debt_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert debt_trend_payload["metrics_flat"] == 4
