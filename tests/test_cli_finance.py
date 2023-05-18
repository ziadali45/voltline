"""Finance/access CLI verbs: settlement, invoice, payment, keys, campaigns."""

from __future__ import annotations

from pathlib import Path

from conftest import run_cli, run_json


def _completed_session(db_path: Path) -> None:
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


def test_invoice_payment_flow(db_path: Path, cli_network: dict[str, int]) -> None:
    _completed_session(db_path)
    code, payload, err = run_json(
        db_path, "invoice", "generate", "--customer-id", "1",
        "--from", "2026-12-01", "--to", "2026-12-31",
    )
    assert code == 0, err
    assert isinstance(payload, dict) and payload["total_cents"] == 950
    code, _, err = run_cli(db_path, "invoice", "issue", "1")
    assert code == 0, err
    code, payload, err = run_json(
        db_path, "payment", "record", "--customer-id", "1",
        "--amount-cents", "950", "--method", "card", "--invoice-id", "1",
        "--reference", "PAY-CLI-1",
    )
    assert code == 0, err
    code, payload, _ = run_json(db_path, "invoice", "show", "1")
    assert isinstance(payload, dict) and payload["status"] == "paid"
    code, payload, _ = run_json(db_path, "customer", "statement", "1")
    assert isinstance(payload, dict) and payload["balance_cents"] == 0
    code, payload, err = run_json(db_path, "payment", "refund", "1")
    assert code == 0, err
    assert isinstance(payload, dict) and payload["status"] == "refunded"
    code, payload, _ = run_json(
        db_path, "invoice", "sweep-overdue", "--today", "2027-02-01")
    assert isinstance(payload, dict) and payload["overdue"] == 1
    code, _, err = run_cli(db_path, "invoice", "void", "1")
    assert code == 0, err


def test_roaming_settlement_flow(
    db_path: Path, cli_network: dict[str, int]
) -> None:
    code, payload, err = run_json(
        db_path, "roaming-partner", "create", "--name", "RoamCo",
        "--code", "ROAMCO", "--commission-bps", "1000",
    )
    assert code == 0, err
    code, payload, err = run_json(
        db_path, "roaming-partner", "authorize", "1", "--connector-id", "1",
        "--tariff-id", "1", "--start-meter-mwh", "1000000",
        "--external-id", "EXT-CLI", "--at", "2026-12-10T10:00:00Z",
    )
    assert code == 0, err
    code, _, err = run_cli(
        db_path, "session", "stop", "1", "--end-meter-mwh", "21000000",
        "--at", "2026-12-10T11:00:00Z",
    )
    assert code == 0, err
    code, payload, err = run_json(
        db_path, "settlement", "preview", "--partner-id", "1",
        "--from", "2026-12-01", "--to", "2026-12-31",
    )
    assert code == 0, err
    assert isinstance(payload, dict) and payload["net_cents"] == 855
    code, payload, err = run_json(
        db_path, "settlement", "generate", "--partner-id", "1",
        "--from", "2026-12-01", "--to", "2026-12-31",
    )
    assert code == 0, err
    for verb in ("issue", "dispute", "pay"):
        code, payload, err = run_json(db_path, "settlement", verb, "1")
        assert code == 0, (verb, err)
    assert isinstance(payload, dict) and payload["status"] == "paid"


def test_customer_status_and_api_key_verbs(
    db_path: Path, cli_network: dict[str, int]
) -> None:
    code, payload, err = run_json(
        db_path, "api-key", "issue", "--label", "app", "--customer-id", "1",
        "--scopes", "read,charge",
    )
    assert code == 0, err
    assert isinstance(payload, dict)
    secret = str(payload["secret"])
    assert secret.startswith("vlk_")
    assert "key_hash" not in payload
    code, payload, _ = run_json(db_path, "api-key", "verify", secret,
                                "--scope", "charge")
    assert code == 0
    assert isinstance(payload, dict) and payload["valid"] is True
    code, payload, _ = run_json(db_path, "api-key", "verify", secret,
                                "--scope", "admin")
    assert code == 1  # negative answer, not an error
    assert isinstance(payload, dict) and payload["valid"] is False
    code, payload, _ = run_json(db_path, "api-key", "list")
    assert isinstance(payload, dict)
    assert "key_hash" not in str(payload)
    code, _, err = run_cli(db_path, "api-key", "revoke", "1")
    assert code == 0, err
    code, payload, _ = run_json(db_path, "api-key", "verify", secret)
    assert code == 1
    code, payload, _ = run_json(db_path, "api-key", "expire-sweep")
    assert isinstance(payload, dict) and payload["expired"] == 0
    for verb, status in (("suspend", "suspended"), ("reactivate", "active"),
                         ("close", "closed")):
        code, payload, err = run_json(db_path, "customer", verb, "1")
        assert code == 0, (verb, err)
        assert isinstance(payload, dict) and payload["status"] == status


def test_campaign_and_notification_verbs(
    db_path: Path, cli_network: dict[str, int]
) -> None:
    code, payload, err = run_json(
        db_path, "firmware-campaign", "create", "--name", "Winter",
        "--target-version", "2.0.0",
    )
    assert code == 0, err
    code, payload, err = run_json(
        db_path, "firmware-campaign", "enrol", "1", "--charge-point-id", "1")
    assert code == 0, err
    code, payload, err = run_json(db_path, "firmware-campaign", "roll-out", "1")
    assert code == 0, err
    code, payload, err = run_json(
        db_path, "campaign-target", "report", "1", "--outcome", "updated")
    assert code == 0, err
    code, payload, _ = run_json(db_path, "charge-point", "show", "1")
    assert isinstance(payload, dict)
    assert payload["firmware_version"] == "2.0.0"
    code, payload, err = run_json(db_path, "firmware-campaign", "roll-back", "1")
    assert code == 0, err
    assert isinstance(payload, dict) and payload["status"] == "rolled_back"
    code, payload, err = run_json(
        db_path, "notification", "queue", "--customer-id", "1",
        "--channel", "email", "--template", "session_complete",
    )
    assert code == 0, err
    code, payload, err = run_json(
        db_path, "notification", "mark", "1", "--outcome", "sent")
    assert code == 0, err
    assert isinstance(payload, dict) and payload["status"] == "sent"
