"""Audits: findings gate closure until actions land."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import audit_ops
from voltline.errors import StateError, VoltlineError
from voltline.store import Record, rid


def _audit(conn: sqlite3.Connection, network: dict[str, Record]) -> Record:
    audit = audit_ops.plan_audit(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        scope="cash handling",
        lead_auditor="Priya Nair",
        planned_on=date(2026, 12, 1),
    )
    return audit_ops.start_audit(conn, rid(audit), actor=ACTOR, started_on=date(2026, 12, 2))


def _finding(conn: sqlite3.Connection, audit: Record, severity: str = "high") -> Record:
    return audit_ops.raise_finding(
        conn,
        rid(audit),
        actor=ACTOR,
        severity=severity,
        title="Refunds lack second approval",
        evidence="3 of 10 sampled refunds single-approved",
        raised_on=date(2026, 12, 3),
    )


def test_actions_gate_verification(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    audit = _audit(conn, network)
    finding = _finding(conn, audit)
    action = audit_ops.add_action(
        conn,
        rid(finding),
        actor=ACTOR,
        description="Require second approval over 5000 cents",
        owner="Jo Hands",
        due_on=date(2026, 12, 20),
    )
    with pytest.raises(StateError) as unfinished:
        audit_ops.verify_finding(conn, rid(finding), actor=ACTOR)
    assert unfinished.value.code == "actions_unfinished"
    with pytest.raises(StateError) as open_findings:
        audit_ops.close_audit(
            conn, rid(audit), actor=ACTOR, closed_on=date(2026, 12, 10), conclusion="Too early"
        )
    assert open_findings.value.code == "findings_open"
    audit_ops.complete_action(
        conn,
        rid(action),
        actor=ACTOR,
        done_on=date(2026, 12, 15),
        completion_note="Approval rule live in billing",
    )
    verified = audit_ops.verify_finding(conn, rid(finding), actor=ACTOR)
    assert verified["status"] == "verified"
    closed = audit_ops.close_audit(
        conn, rid(audit), actor=ACTOR, closed_on=date(2026, 12, 16), conclusion="Control remediated"
    )
    assert closed["status"] == "closed"


def test_accept_overdue_and_summary(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    audit = _audit(conn, network)
    accepted = _finding(conn, audit, "low")
    audit_ops.accept_finding(
        conn, rid(accepted), actor=ACTOR, reason="Manual check proportionate at this volume"
    )
    late = _finding(conn, audit, "critical")
    audit_ops.add_action(
        conn,
        rid(late),
        actor=ACTOR,
        description="Rotate safe codes",
        owner="Sam Ortiz",
        due_on=date(2026, 12, 5),
    )
    swept = audit_ops.sweep_overdue_actions(conn, actor=ACTOR, today=date(2026, 12, 10))
    assert swept["overdue"] == 1
    due = audit_ops.actions_due(conn, date(2026, 12, 10), within_days=14)
    assert due["action_count"] == 1
    summary = audit_ops.audit_summary(conn, rid(audit))
    assert summary["findings"] == 2
    assert summary["findings_by_severity"] == {"critical": 1, "low": 1}
    assert summary["actions_done_permille"] == 0
    report = audit_ops.audit_report(conn, *DECEMBER)
    assert report["findings"] == 2
    assert report["verified_permille"] == 0


def test_audit_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    audit = cli_json(
        db_path,
        "internal-audit",
        "plan",
        "--site-id",
        "1",
        "--scope",
        "cash handling",
        "--lead-auditor",
        "Priya Nair",
        "--planned-on",
        "2026-12-01",
    )
    audit_id = str(audit["id"])
    cli_json(db_path, "internal-audit", "start", audit_id, "--started-on", "2026-12-02")
    finding = cli_json(
        db_path,
        "internal-audit",
        "raise-finding",
        audit_id,
        "--severity",
        "high",
        "--title",
        "Refunds lack second approval",
        "--evidence",
        "3 of 10 sampled",
        "--raised-on",
        "2026-12-03",
    )
    action = cli_json(
        db_path,
        "audit-finding",
        "add-action",
        str(finding["id"]),
        "--description",
        "Require second approval",
        "--owner",
        "Jo Hands",
        "--due-on",
        "2026-12-20",
    )
    cli_json(
        db_path,
        "audit-action",
        "complete",
        str(action["id"]),
        "--done-on",
        "2026-12-15",
        "--completion-note",
        "Rule live",
    )
    verified = cli_json(db_path, "audit-finding", "verify", str(finding["id"]))
    assert verified["status"] == "verified"
    summary = cli_json(db_path, "internal-audit", "summary", audit_id)
    assert summary["actions_done_permille"] == 1000


def test_audit_trend_empty_estate(conn: sqlite3.Connection) -> None:
    audit_trend = audit_ops.audit_trend(conn, *DECEMBER)
    assert audit_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert audit_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert audit_trend["period_days"] == 31
    assert audit_trend["audits_current"] == 0
    assert audit_trend["audits_delta"] == 0
    assert audit_trend["findings_current"] == 0
    assert audit_trend["findings_delta"] == 0
    assert audit_trend["metrics_up"] == 0
    assert audit_trend["metrics_down"] == 0
    assert audit_trend["metrics_flat"] == 2


def test_audit_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as audit_trend_refusal:
        audit_ops.audit_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert audit_trend_refusal.value.code == "bad_period"


def test_audit_trend_cli(db_path: Path) -> None:
    audit_trend_code, audit_trend_payload, audit_trend_err = run_json(
        db_path, "internal-audit", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert audit_trend_code == 0, audit_trend_err
    assert isinstance(audit_trend_payload, dict)
    assert audit_trend_payload["period_days"] == 31
    assert audit_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert audit_trend_payload["metrics_flat"] == 2
