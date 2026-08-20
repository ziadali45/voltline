"""Platform CLI verbs: reports, transfer, backup, audit, health, metrics."""

from __future__ import annotations

import json
from pathlib import Path

from conftest import DEC_ARGS, cli_completed_session, cli_json, cli_ok, run_cli, run_json
from voltline.cli_platform import REPORT_NAMES


def test_report_list_and_period_reports(db_path: Path, cli_network: dict[str, int]) -> None:
    cli_completed_session(db_path)
    payload = cli_json(db_path, "report", "list")
    assert payload["reports"] == list(REPORT_NAMES)
    assert len(REPORT_NAMES) == 14
    for name in (
        "revenue-by-site",
        "revenue-by-tariff",
        "revenue-by-day",
        "site-utilisation",
        "roaming-summary",
        "reservation-outcomes",
        "top-customers",
    ):
        code, payload, err = run_json(
            db_path,
            "report",
            "run",
            name,
            *DEC_ARGS,
        )
        assert code == 0, (name, err)
        assert payload["report"] == name
    payload = cli_json(
        db_path,
        "report",
        "run",
        "session-statistics",
        *DEC_ARGS,
    )
    assert payload["sessions"] == 1
    code, _, err = run_cli(db_path, "report", "run", "revenue-by-site")
    assert code == 2 and "missing_period" in err


def test_plain_reports(db_path: Path, cli_network: dict[str, int]) -> None:
    cli_completed_session(db_path)
    for name in ("connector-status", "fault-summary", "charge-point-health", "settlement-totals"):
        code, payload, err = run_json(db_path, "report", "run", name)
        assert code == 0, (name, err)
        assert "rows" in payload
    overdue = cli_json(db_path, "report", "run", "overdue-invoices", "--today", "2027-01-01")
    assert "rows" in overdue
    maintenance = cli_json(
        db_path,
        "report",
        "run",
        "maintenance-due",
        "--today",
        "2026-12-25",
        "--horizon-days",
        "30",
    )
    assert "rows" in maintenance


def test_transfer_verbs(db_path: Path, cli_network: dict[str, int], tmp_path: Path) -> None:
    export_path = tmp_path / "export.json"
    payload = cli_json(db_path, "transfer", "export", str(export_path))
    assert payload["records"] == 5
    document = json.loads(export_path.read_text(encoding="utf-8"))
    assert document["format"] == "voltline-transfer"
    payload = cli_json(db_path, "transfer", "schema")
    assert payload["title"] == "Voltline transfer file"
    # Importing the same file back conflicts on unique codes: partial, exit 1.
    code, out, err = run_cli(db_path, "--json", "transfer", "import", str(export_path))
    assert code == 1
    assert "partial_failure" in err
    result = json.loads(out)
    assert result["failures"]


def test_backup_verbs(db_path: Path, cli_network: dict[str, int], tmp_path: Path) -> None:
    backup = tmp_path / "cli-backup.db"
    payload = cli_json(db_path, "backup", "create", str(backup))
    assert payload["ok"] is True
    payload = cli_json(db_path, "backup", "verify", str(backup))
    assert payload["ok"] is True
    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"nope" * 100)
    code, payload, _ = run_json(db_path, "backup", "verify", str(garbage))
    assert code == 1
    assert payload["ok"] is False
    cli_ok(
        db_path, "site", "create", "--name", "Extra", "--code", "EXTRA", "--grid-capacity-kw", "10"
    )
    payload = cli_json(db_path, "backup", "restore", str(backup))
    assert payload["ok"] is True
    # The restored database is exactly the backed-up state, and the
    # next invocation reads it cleanly (no stale WAL shadowing).
    payload = cli_json(db_path, "site", "list")
    assert payload["total"] == 1


def test_audit_health_metrics_verbs(db_path: Path, cli_network: dict[str, int]) -> None:
    cli_completed_session(db_path)
    payload = cli_json(db_path, "audit", "list", "--entity", "session")
    rows = payload["rows"]
    assert isinstance(rows, list) and len(rows) == 2
    assert rows[0]["actor"] == "test-operator"
    payload = cli_json(db_path, "audit", "list", "--actor-filter", "nobody")
    assert payload["total"] == 0
    payload = cli_json(db_path, "healthcheck")
    assert payload["status"] == "ok"
    out = cli_ok(db_path, "metrics")
    assert "voltline_entity_rows" in out
    assert 'entity="session"} 1.0' in out


def test_healthcheck_degraded_exit_1(db_path: Path, cli_network: dict[str, int]) -> None:
    cli_ok(
        db_path,
        "fault",
        "open",
        "--charge-point-id",
        "1",
        "--code",
        "FIRE",
        "--severity",
        "critical",
    )
    code, payload, _ = run_json(db_path, "healthcheck")
    assert code == 1
    assert payload["status"] == "degraded"
