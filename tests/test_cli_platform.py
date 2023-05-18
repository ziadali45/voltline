"""Platform CLI verbs: reports, transfer, backup, audit, health, metrics."""

from __future__ import annotations

import json
from pathlib import Path

from conftest import run_cli, run_json

from voltline.cli_platform import REPORT_NAMES


def _seed(db_path: Path) -> None:
    code, _, err = run_cli(
        db_path, "session", "start", "--connector-id", "1", "--customer-id", "1",
        "--tariff-id", "1", "--start-meter-mwh", "1000000",
        "--at", "2026-12-10T10:00:00Z",
    )
    assert code == 0, err
    code, _, err = run_cli(
        db_path, "session", "stop", "1", "--end-meter-mwh", "21000000",
        "--at", "2026-12-10T11:00:00Z",
    )
    assert code == 0, err


def test_report_list_and_period_reports(
    db_path: Path, cli_network: dict[str, int]
) -> None:
    _seed(db_path)
    code, payload, _ = run_json(db_path, "report", "list")
    assert code == 0 and isinstance(payload, dict)
    assert payload["reports"] == list(REPORT_NAMES)
    assert len(REPORT_NAMES) == 14
    for name in ("revenue-by-site", "revenue-by-tariff", "revenue-by-day",
                 "site-utilisation", "roaming-summary", "reservation-outcomes",
                 "top-customers"):
        code, payload, err = run_json(
            db_path, "report", "run", name,
            "--from", "2026-12-01", "--to", "2026-12-31",
        )
        assert code == 0, (name, err)
        assert isinstance(payload, dict) and payload["report"] == name
    code, payload, err = run_json(
        db_path, "report", "run", "session-statistics",
        "--from", "2026-12-01", "--to", "2026-12-31",
    )
    assert code == 0, err
    assert isinstance(payload, dict) and payload["sessions"] == 1
    code, _, err = run_cli(db_path, "report", "run", "revenue-by-site")
    assert code == 2 and "missing_period" in err


def test_plain_reports(db_path: Path, cli_network: dict[str, int]) -> None:
    _seed(db_path)
    for name in ("connector-status", "fault-summary", "charge-point-health",
                 "settlement-totals"):
        code, payload, err = run_json(db_path, "report", "run", name)
        assert code == 0, (name, err)
        assert isinstance(payload, dict) and "rows" in payload
    code, payload, err = run_json(
        db_path, "report", "run", "overdue-invoices", "--today", "2027-01-01")
    assert code == 0, err
    code, payload, err = run_json(
        db_path, "report", "run", "maintenance-due", "--today", "2026-12-25",
        "--horizon-days", "30",
    )
    assert code == 0, err


def test_transfer_verbs(
    db_path: Path, cli_network: dict[str, int], tmp_path: Path
) -> None:
    export_path = tmp_path / "export.json"
    code, payload, err = run_json(db_path, "transfer", "export", str(export_path))
    assert code == 0, err
    assert isinstance(payload, dict) and payload["records"] == 5
    document = json.loads(export_path.read_text(encoding="utf-8"))
    assert document["format"] == "voltline-transfer"
    code, payload, err = run_json(db_path, "transfer", "schema")
    assert code == 0, err
    assert isinstance(payload, dict) and payload["title"] == "Voltline transfer file"
    # Importing the same file back conflicts on unique codes: partial, exit 1.
    code, out, err = run_cli(db_path, "--json", "transfer", "import",
                             str(export_path))
    assert code == 1
    assert "partial_failure" in err
    result = json.loads(out)
    assert result["failures"]


def test_backup_verbs(
    db_path: Path, cli_network: dict[str, int], tmp_path: Path
) -> None:
    backup = tmp_path / "cli-backup.db"
    code, payload, err = run_json(db_path, "backup", "create", str(backup))
    assert code == 0, err
    assert isinstance(payload, dict) and payload["ok"] is True
    code, payload, _ = run_json(db_path, "backup", "verify", str(backup))
    assert code == 0
    assert isinstance(payload, dict) and payload["ok"] is True
    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"nope" * 100)
    code, payload, _ = run_json(db_path, "backup", "verify", str(garbage))
    assert code == 1
    assert isinstance(payload, dict) and payload["ok"] is False
    code, payload, err = run_json(db_path, "backup", "restore", str(backup))
    assert code == 0, err
    assert isinstance(payload, dict) and payload["ok"] is True


def test_audit_health_metrics_verbs(
    db_path: Path, cli_network: dict[str, int]
) -> None:
    _seed(db_path)
    code, payload, err = run_json(db_path, "audit", "list", "--entity", "session")
    assert code == 0, err
    assert isinstance(payload, dict)
    rows = payload["rows"]
    assert isinstance(rows, list) and len(rows) == 2
    assert rows[0]["actor"] == "test-operator"
    code, payload, _ = run_json(db_path, "audit", "list",
                                "--actor-filter", "nobody")
    assert isinstance(payload, dict) and payload["total"] == 0
    code, payload, err = run_json(db_path, "healthcheck")
    assert code == 0, err
    assert isinstance(payload, dict) and payload["status"] == "ok"
    code, out, _ = run_cli(db_path, "metrics")
    assert code == 0
    assert "voltline_entity_rows" in out
    assert 'entity="session"} 1.0' in out


def test_healthcheck_degraded_exit_1(
    db_path: Path, cli_network: dict[str, int]
) -> None:
    code, _, err = run_cli(
        db_path, "fault", "open", "--charge-point-id", "1", "--code", "FIRE",
        "--severity", "critical",
    )
    assert code == 0, err
    code, payload, _ = run_json(db_path, "healthcheck")
    assert code == 1
    assert isinstance(payload, dict) and payload["status"] == "degraded"
