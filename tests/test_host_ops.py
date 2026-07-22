"""Host revenue share: statements from sessions, floors, payouts."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, completed_session, run_json, status_of
from voltline.domain import host_ops
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.store import Record, rid


def _agreement(conn: sqlite3.Connection, network: dict[str, Record],
               **kw: object) -> Record:
    values: dict[str, object] = { "actor": ACTOR, "site_id": rid(network["site"]),
        "host_name": "Harbour Estates", "revenue_share_bps": 1000,
        "starts_on": date(2026, 12, 1), "ends_on": date(2027, 11, 30), **kw}
    return host_ops.draft_agreement(conn, **values)  # type: ignore[arg-type]


def _active(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    agreement = _agreement(conn, network, **kw)
    return host_ops.activate_agreement(conn, rid(agreement), actor=ACTOR)


def _statement(conn: sqlite3.Connection, agreement: Record,
               start: date = date(2026, 12, 1),
               end: date = date(2026, 12, 31)) -> Record:
    return host_ops.generate_statement(
        conn, rid(agreement), actor=ACTOR, period_start=start,
        period_end=end)


def test_agreement_validation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as share:
        _agreement(conn, network, revenue_share_bps=10_001)
    assert share.value.code == "bad_share_bps"
    with pytest.raises(ValidationError) as term:
        _agreement(conn, network, ends_on=date(2026, 12, 1))
    assert term.value.code == "bad_agreement_term"
    with pytest.raises(ValidationError) as blank:
        _agreement(conn, network, host_name=" ")
    assert blank.value.code == "blank_host_name"
    drafted = _agreement(conn, network, host_email="host@example.com")
    assert drafted["status"] == "draft"
    assert drafted["payment_terms_days"] == 30


def test_one_active_host_per_site(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    first = _active(conn, network)
    second = _agreement(conn, network, host_name="Other Host",
                        starts_on=date(2027, 6, 1), ends_on=date(2028, 5, 31))
    with pytest.raises(StateError) as overlap:
        host_ops.activate_agreement(conn, rid(second), actor=ACTOR)
    assert overlap.value.code == "host_agreement_overlap"
    host_ops.suspend_agreement(conn, rid(first), actor=ACTOR,
                               reason="boundary dispute")
    assert status_of(conn, "host_agreement", rid(first)) == "suspended"
    host_ops.activate_agreement(conn, rid(second), actor=ACTOR)
    with pytest.raises(StateError, match="overlapping"):
        host_ops.activate_agreement(conn, rid(first), actor=ACTOR)


def test_end_agreement(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    agreement = _active(conn, network)
    with pytest.raises(ValidationError) as early:
        host_ops.end_agreement(conn, rid(agreement), actor=ACTOR,
                               ended_on=date(2026, 11, 1), reason="sold")
    assert early.value.code == "ended_before_start"
    ended = host_ops.end_agreement(conn, rid(agreement), actor=ACTOR,
                                   ended_on=date(2027, 3, 31),
                                   reason="site sold")
    assert ended["status"] == "ended" and ended["ended_reason"] == "site sold"
    with pytest.raises(StateError, match="end"):
        host_ops.end_agreement(conn, rid(agreement), actor=ACTOR,
                               ended_on=date(2027, 4, 1), reason="again")


def test_statement_share(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    agreement = _active(conn, network)
    completed_session(conn, network, day=10)
    completed_session(conn, network, day=11)
    statement = _statement(conn, agreement)
    assert statement["session_count"] == 2
    assert statement["gross_cents"] == 1900
    assert statement["share_cents"] == 190
    assert statement["minimum_topup_cents"] == 0
    assert statement["total_cents"] == 190
    with pytest.raises(StateError) as overlap:
        _statement(conn, agreement, date(2026, 12, 15), date(2027, 1, 14))
    assert overlap.value.code == "statement_overlap"


def test_statement_floor_topup(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    agreement = _active(conn, network, minimum_monthly_cents=30_000)
    completed_session(conn, network, day=10)
    statement = _statement(conn, agreement, date(2026, 12, 1),
                           date(2026, 12, 15))
    # 15 days at 30_000/month prorates to a 15_000 floor; share is 95.
    assert statement["share_cents"] == 95
    assert statement["minimum_topup_cents"] == 15_000 - 95
    assert statement["total_cents"] == 15_000


def test_statement_period_outside(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    agreement = _active(conn, network)
    with pytest.raises(ValidationError) as outside:
        _statement(conn, agreement, date(2026, 11, 1), date(2026, 11, 30))
    assert outside.value.code == "period_outside_agreement"
    drafted = _agreement(conn, network, host_name="Draft Host",
                         starts_on=date(2028, 1, 1), ends_on=date(2028, 12, 31))
    with pytest.raises(StateError, match="generate statements"):
        _statement(conn, drafted, date(2028, 2, 1), date(2028, 2, 29))


def _issued(conn: sqlite3.Connection, network: dict[str, Record],
            **kw: object) -> Record:
    agreement = _active(conn, network, **kw)
    completed_session(conn, network, day=10)
    statement = _statement(conn, agreement)
    return host_ops.issue_statement(conn, rid(statement), actor=ACTOR)


def test_issue_due_date(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    statement = _issued(conn, network, payment_terms_days=14)
    assert statement["status"] == "issued"
    assert statement["due_on"] == "2027-01-14"
    with pytest.raises(StateError, match="issue"):
        host_ops.issue_statement(conn, rid(statement), actor=ACTOR)


def test_part_payouts_settle(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    statement = _issued(conn, network, minimum_monthly_cents=30_000)
    assert statement["total_cents"] == 31_000
    with pytest.raises(StateError) as overpay:
        host_ops.record_payout(conn, rid(statement), actor=ACTOR, amount_cents=31_001,
                               paid_on=date(2027, 1, 10), method="bank_transfer")
    assert overpay.value.code == "payout_exceeds_owed"
    with pytest.raises(ValidationError) as method:
        host_ops.record_payout(conn, rid(statement), actor=ACTOR,
                               amount_cents=100, paid_on=date(2027, 1, 10),
                               method="cash")
    assert method.value.code == "bad_payout_method"
    first = host_ops.record_payout(conn, rid(statement), actor=ACTOR,
                                   amount_cents=10_000,
                                   paid_on=date(2027, 1, 10),
                                   method="bank_transfer", reference="PAY-1")
    assert first["status"] == "recorded"
    assert status_of(conn, "host_statement", rid(statement)) == "issued"
    host_ops.record_payout(conn, rid(statement), actor=ACTOR,
                           amount_cents=21_000, paid_on=date(2027, 1, 20),
                           method="bank_transfer", reference="PAY-2")
    assert status_of(conn, "host_statement", rid(statement)) == "paid"
    with pytest.raises(StateError, match="pay"):
        host_ops.record_payout(conn, rid(statement), actor=ACTOR,
                               amount_cents=1, paid_on=date(2027, 1, 21),
                               method="offset")


def test_reverse_payout_reopens(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    statement = _issued(conn, network)
    payout = host_ops.record_payout(conn, rid(statement), actor=ACTOR,
                                    amount_cents=95,
                                    paid_on=date(2027, 1, 10), method="bank_transfer")
    assert status_of(conn, "host_statement", rid(statement)) == "paid"
    reversed_payout = host_ops.reverse_payout(
        conn, rid(payout), actor=ACTOR, reason="wrong account")
    assert reversed_payout["status"] == "reversed"
    assert status_of(conn, "host_statement", rid(statement)) == "issued"
    row = conn.execute("SELECT paid_cents FROM host_statements WHERE id = ?",
                       (rid(statement),)).fetchone()
    assert row["paid_cents"] == 0
    with pytest.raises(StateError, match="reverse"):
        host_ops.reverse_payout(conn, rid(payout), actor=ACTOR,
                                reason="again")


def test_dispute_and_resolve(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    statement = _issued(conn, network)
    disputed = host_ops.dispute_statement(
        conn, rid(statement), actor=ACTOR, reason="missing sessions")
    assert disputed["status"] == "disputed"
    with pytest.raises(StateError, match="pay"):
        host_ops.record_payout(conn, rid(statement), actor=ACTOR,
                               amount_cents=95, paid_on=date(2027, 1, 10),
                               method="offset")
    resolved = host_ops.resolve_statement_dispute(conn, rid(statement),
                                                  actor=ACTOR)
    assert resolved["status"] == "issued"
    assert resolved["dispute_reason"] is None


def test_host_summary_due_and_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    agreement = _active(conn, network, minimum_monthly_cents=30_000)
    completed_session(conn, network, day=10)
    statement = _statement(conn, agreement)
    host_ops.issue_statement(conn, rid(statement), actor=ACTOR)
    summary = host_ops.host_summary(conn, rid(agreement), date(2027, 2, 15))
    assert summary["statements"] == 1 and summary["outstanding_cents"] == 31_000
    assert summary["overdue_statements"] == 1
    due = host_ops.statements_due(conn, date(2027, 1, 20), within_days=14)
    assert due["due_count"] == 1 and due["outstanding_cents"] == 31_000
    entry = due["due"][0]  # type: ignore[index]
    assert entry["host_name"] == "Harbour Estates" and entry["overdue"] is False
    report = host_ops.host_report(conn, *DECEMBER)
    assert report["statements"] == 1 and report["gross_cents"] == 950
    assert report["total_cents"] == 31_000
    assert report["minimum_topup_cents"] == 31_000 - 95
    empty = host_ops.host_report(conn, date(2026, 11, 1), date(2026, 11, 30))
    assert empty["statements"] == 0
    assert empty["effective_share_permille"] is None


def test_host_cli_round_trip(db_path: Path, cli_network: dict[str, int]) -> None:
    drafted = cli_json(db_path, "host-agreement", "draft", "--site-id", "1",
                       "--host-name", "Harbour Estates",
                       "--revenue-share-bps", "1000",
                       "--starts-on", "2026-12-01", "--ends-on", "2027-11-30",
                       "--minimum-monthly-cents", "30000")
    agreement_id = str(drafted["id"])
    cli_json(db_path, "host-agreement", "activate", agreement_id)
    statement = cli_json(db_path, "host-agreement", "generate-statement",
                         agreement_id, "--period-start", "2026-12-01",
                         "--period-end", "2026-12-31")
    assert statement["total_cents"] == 31_000
    issued = cli_json(db_path, "host-statement", "issue", str(statement["id"]))
    assert issued["due_on"] == "2027-01-30"
    payout = cli_json(db_path, "host-statement", "pay", str(statement["id"]),
                      "--amount-cents", "31000", "--paid-on", "2027-01-15",
                      "--method", "bank_transfer")
    assert payout["status"] == "recorded"
    summary = cli_json(db_path, "host-agreement", "summary", agreement_id,
                       "--today", "2027-02-01")
    assert summary["paid_cents"] == 31_000
    assert summary["outstanding_cents"] == 0


def test_host_trend_empty_estate(conn: sqlite3.Connection) -> None:
    host_trend = host_ops.host_trend(conn, *DECEMBER)
    assert host_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert host_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert host_trend["period_days"] == 31
    assert host_trend["statements_current"] == 0
    assert host_trend["statements_delta"] == 0
    assert host_trend["sessions_current"] == 0
    assert host_trend["sessions_delta"] == 0
    assert host_trend["gross_cents_current"] == 0
    assert host_trend["gross_cents_delta"] == 0
    assert host_trend["metrics_up"] == 0
    assert host_trend["metrics_down"] == 0
    assert host_trend["metrics_flat"] == 7


def test_host_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as host_trend_refusal:
        host_ops.host_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert host_trend_refusal.value.code == "bad_period"


def test_host_trend_cli(db_path: Path) -> None:
    host_trend_code, host_trend_payload, host_trend_err = run_json(
        db_path, "host-statement", "trend", "--from", "2026-12-01", "--to", "2026-12-31")
    assert host_trend_code == 0, host_trend_err
    assert isinstance(host_trend_payload, dict)
    assert host_trend_payload["period_days"] == 31
    assert host_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert host_trend_payload["metrics_flat"] == 7
