"""Finance/access CLI verbs: settlement, invoice, payment, keys, campaigns."""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import DEC_ARGS, cli_completed_session, cli_json, cli_ok, run_json


def test_invoice_payment_flow(db_path: Path, cli_network: dict[str, int]) -> None:
    cli_completed_session(db_path)
    payload = cli_json(
        db_path,
        "invoice",
        "generate",
        "--customer-id",
        "1",
        *DEC_ARGS,
    )
    assert payload["total_cents"] == 950
    cli_ok(db_path, "invoice", "issue", "1")
    payload = cli_json(
        db_path,
        "payment",
        "record",
        "--customer-id",
        "1",
        "--amount-cents",
        "950",
        "--method",
        "card",
        "--invoice-id",
        "1",
        "--reference",
        "PAY-CLI-1",
    )
    payload = cli_json(db_path, "invoice", "show", "1")
    assert payload["status"] == "paid"
    payload = cli_json(db_path, "customer", "statement", "1")
    assert payload["balance_cents"] == 0
    payload = cli_json(db_path, "payment", "refund", "1")
    assert payload["status"] == "refunded"
    payload = cli_json(db_path, "invoice", "sweep-overdue", "--today", "2027-02-01")
    assert payload["overdue"] == 1
    cli_ok(db_path, "invoice", "void", "1")


def test_roaming_settlement_flow(db_path: Path, cli_network: dict[str, int]) -> None:
    payload = cli_json(
        db_path,
        "roaming-partner",
        "create",
        "--name",
        "RoamCo",
        "--code",
        "ROAMCO",
        "--commission-bps",
        "1000",
    )
    payload = cli_json(
        db_path,
        "roaming-partner",
        "authorize",
        "1",
        "--connector-id",
        "1",
        "--tariff-id",
        "1",
        "--start-meter-mwh",
        "1000000",
        "--external-id",
        "EXT-CLI",
        "--at",
        "2026-12-10T10:00:00Z",
    )
    cli_ok(
        db_path,
        "session",
        "stop",
        "1",
        "--end-meter-mwh",
        "21000000",
        "--at",
        "2026-12-10T11:00:00Z",
    )
    payload = cli_json(
        db_path,
        "settlement",
        "preview",
        "--partner-id",
        "1",
        *DEC_ARGS,
    )
    assert payload["net_cents"] == 855
    payload = cli_json(
        db_path,
        "settlement",
        "generate",
        "--partner-id",
        "1",
        *DEC_ARGS,
    )
    for verb in ("issue", "dispute", "pay"):
        code, payload, err = run_json(db_path, "settlement", verb, "1")
        assert code == 0, (verb, err)
    assert payload["status"] == "paid"


def test_customer_status_and_api_key_verbs(
    db_path: Path,
    cli_network: dict[str, int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = cli_json(
        db_path,
        "api-key",
        "issue",
        "--label",
        "app",
        "--customer-id",
        "1",
        "--scopes",
        "read,charge",
    )
    secret = str(payload["secret"])
    assert secret.startswith("vlk_")
    assert "key_hash" not in payload
    monkeypatch.setenv("VOLTLINE_API_KEY", secret)
    payload = cli_json(db_path, "api-key", "verify", "--scope", "charge")
    assert payload["valid"] is True
    code, payload, _ = run_json(db_path, "api-key", "verify", "--scope", "admin")
    assert code == 1  # negative answer, not an error
    assert payload["valid"] is False
    payload = cli_json(db_path, "api-key", "list")
    assert "key_hash" not in str(payload)
    cli_ok(db_path, "api-key", "revoke", "1")
    code, payload, _ = run_json(db_path, "api-key", "verify")
    assert code == 1
    payload = cli_json(db_path, "api-key", "expire-sweep")
    assert payload["expired"] == 0
    for verb, status in (("suspend", "suspended"), ("reactivate", "active"), ("close", "closed")):
        code, payload, err = run_json(db_path, "customer", verb, "1")
        assert code == 0, (verb, err)
        assert payload["status"] == status


def test_campaign_and_notification_verbs(db_path: Path, cli_network: dict[str, int]) -> None:
    payload = cli_json(
        db_path,
        "firmware-campaign",
        "create",
        "--name",
        "Winter",
        "--target-version",
        "2.0.0",
    )
    payload = cli_json(db_path, "firmware-campaign", "enrol", "1", "--charge-point-id", "1")
    payload = cli_json(db_path, "firmware-campaign", "roll-out", "1")
    payload = cli_json(db_path, "campaign-target", "report", "1", "--outcome", "updated")
    payload = cli_json(db_path, "charge-point", "show", "1")
    assert payload["firmware_version"] == "2.0.0"
    payload = cli_json(db_path, "firmware-campaign", "roll-back", "1")
    assert payload["status"] == "rolled_back"
    payload = cli_json(
        db_path,
        "notification",
        "queue",
        "--customer-id",
        "1",
        "--channel",
        "email",
        "--template",
        "session_complete",
    )
    payload = cli_json(db_path, "notification", "mark", "1", "--outcome", "sent")
    assert payload["status"] == "sent"


def test_api_key_verify_reads_secret_from_environment(
    db_path: Path,
    cli_network: dict[str, int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = cli_json(db_path, "api-key", "issue", "--label", "stdin-app")
    secret = payload["secret"]
    assert isinstance(secret, str)
    monkeypatch.setenv("VOLTLINE_API_KEY", secret)
    payload = cli_json(db_path, "api-key", "verify")
    assert payload["valid"] is True
    monkeypatch.delenv("VOLTLINE_API_KEY")
    code, _payload, err = run_json(db_path, "api-key", "verify")
    assert code == 2 and "missing_secret" in err
    with pytest.raises(SystemExit):
        run_json(db_path, "api-key", "verify", secret)
