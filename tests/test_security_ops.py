"""Security: SLA due dates and verified patch rollout."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import security_ops
from voltline.errors import ValidationError
from voltline.store import Record, rid


def _vuln(conn: sqlite3.Connection, **kw: object) -> Record:
    vuln_values: dict[str, object] = {
        "actor": ACTOR,
        "cve_id": "CVE-2026-1001",
        "title": "OCPP message injection",
        "severity": "critical",
        "cvss_x10": 91,
        "affected_model": "VoltCharger 150",
        "disclosed_on": date(2026, 12, 1),
        **kw,
    }
    return security_ops.record_vulnerability(conn, **vuln_values)  # type: ignore[arg-type]


def test_sla_due_and_rollout(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    vuln = _vuln(conn)
    assert vuln["due_on"] == "2026-12-15"
    patch = security_ops.release_patch(
        conn, rid(vuln), actor=ACTOR, version="4.2.1", released_on=date(2026, 12, 5)
    )
    deployment = security_ops.schedule_deployment(
        conn,
        rid(patch),
        actor=ACTOR,
        charge_point_id=rid(network["charge_point"]),
        scheduled_on=date(2026, 12, 6),
    )
    failed = security_ops.complete_deployment(
        conn,
        rid(deployment),
        actor=ACTOR,
        deployed_on=date(2026, 12, 6),
        success=False,
        failure_reason="unit offline",
    )
    assert failed["status"] == "failed"
    security_ops.complete_deployment(
        conn, rid(deployment), actor=ACTOR, deployed_on=date(2026, 12, 7)
    )
    verified = security_ops.verify_deployment(conn, rid(deployment), actor=ACTOR)
    assert verified["status"] == "verified"
    summary = security_ops.vuln_summary(conn, rid(vuln), date(2026, 12, 20))
    assert summary["status"] == "fixed"
    assert summary["overdue"] is False
    assert summary["verified_permille"] == 1000


def test_accept_due_list_and_report(conn: sqlite3.Connection) -> None:
    low = _vuln(conn, cve_id="CVE-2026-1002", severity="low", cvss_x10=21)
    assert low["due_on"] == "2027-05-30"
    with pytest.raises(ValidationError) as grounds:
        security_ops.set_vuln_status(conn, rid(low), actor=ACTOR, status="accepted")
    assert grounds.value.code == "blank_acceptance_reason"
    _vuln(conn, cve_id="CVE-2026-1003", severity="high", cvss_x10=74)
    due = security_ops.vulns_due(conn, date(2026, 12, 20), within_days=14)
    assert due["vuln_count"] == 1
    assert due["due"][0]["cve_id"] == "CVE-2026-1003"
    report = security_ops.security_report(conn, *DECEMBER)
    assert report["vulnerabilities"] == 2
    assert report["by_severity"] == {"high": 1, "low": 1}


def test_security_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    vuln = cli_json(
        db_path,
        "vulnerability",
        "record",
        "--cve-id",
        "CVE-2026-1001",
        "--title",
        "OCPP message injection",
        "--severity",
        "critical",
        "--cvss-x10",
        "91",
        "--affected-model",
        "VoltCharger 150",
        "--disclosed-on",
        "2026-12-01",
    )
    assert vuln["due_on"] == "2026-12-15"
    patch = cli_json(
        db_path,
        "vulnerability",
        "release-patch",
        str(vuln["id"]),
        "--version",
        "4.2.1",
        "--released-on",
        "2026-12-05",
    )
    deployment = cli_json(
        db_path,
        "patch-release",
        "schedule",
        str(patch["id"]),
        "--charge-point-id",
        "1",
        "--scheduled-on",
        "2026-12-06",
    )
    cli_json(
        db_path,
        "patch-deployment",
        "complete",
        str(deployment["id"]),
        "--deployed-on",
        "2026-12-06",
    )
    verified = cli_json(db_path, "patch-deployment", "verify", str(deployment["id"]))
    assert verified["status"] == "verified"


def test_security_guards(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as severity:
        _vuln(conn, severity="severe")
    assert severity.value.code == "bad_severity"
    with pytest.raises(ValidationError) as cvss:
        _vuln(conn, cvss_x10=101)
    assert cvss.value.code == "bad_cvss"
    vuln = _vuln(conn)
    with pytest.raises(ValidationError) as status:
        security_ops.set_vuln_status(conn, rid(vuln), actor=ACTOR, status="fixed")
    assert status.value.code == "bad_vuln_status"
    mitigated = security_ops.set_vuln_status(conn, rid(vuln), actor=ACTOR, status="mitigated")
    assert mitigated["status"] == "mitigated"
    accepted = security_ops.set_vuln_status(
        conn, rid(vuln), actor=ACTOR, status="accepted", reason="isolated network segment"
    )
    assert accepted["status"] == "accepted"
