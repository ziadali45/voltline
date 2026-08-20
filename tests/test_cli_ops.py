"""Operational CLI verbs end to end: session, reservation, fault, load."""

from __future__ import annotations

from pathlib import Path

from conftest import cli_json, cli_ok, run_cli, run_json


def _start(db_path: Path) -> dict[str, object]:
    return cli_json(
        db_path,
        "session",
        "start",
        "--connector-id",
        "1",
        "--customer-id",
        "1",
        "--tariff-id",
        "1",
        "--start-meter-mwh",
        "1000000",
        "--at",
        "2026-12-25T10:00:00Z",
    )


def test_session_start_meter_stop(db_path: Path, cli_network: dict[str, int]) -> None:
    session = _start(db_path)
    assert session["status"] == "active"
    payload = cli_json(
        db_path,
        "session",
        "meter",
        "1",
        "--meter-mwh",
        "11000000",
        "--power-kw-milli",
        "120000",
    )
    payload = cli_json(db_path, "session", "energy", "1")
    assert payload["energy_mwh"] == 10_000_000
    payload = cli_json(
        db_path,
        "session",
        "stop",
        "1",
        "--end-meter-mwh",
        "21000000",
        "--at",
        "2026-12-25T11:00:00Z",
    )
    assert payload["amount_cents"] == 950
    price = payload["price"]
    assert isinstance(price, dict) and price["energy_cents"] == 900


def test_tariff_quote(db_path: Path, cli_network: dict[str, int]) -> None:
    payload = cli_json(
        db_path,
        "tariff",
        "quote",
        "1",
        "--energy-mwh",
        "20000000",
        "--at",
        "2026-12-25T10:00:00Z",
    )
    assert payload["total_cents"] == 950


def test_reservation_book_conflict_checkin(db_path: Path, cli_network: dict[str, int]) -> None:
    payload = cli_json(
        db_path,
        "reservation",
        "book",
        "--connector-id",
        "1",
        "--customer-id",
        "1",
        "--starts-at",
        "2026-12-25T12:00:00Z",
        "--ends-at",
        "2026-12-25T13:00:00Z",
        "--hold-fee-cents",
        "200",
    )
    code, _, err = run_cli(
        db_path,
        "reservation",
        "book",
        "--connector-id",
        "1",
        "--customer-id",
        "1",
        "--starts-at",
        "2026-12-25T12:30:00Z",
        "--ends-at",
        "2026-12-25T13:30:00Z",
    )
    assert code == 1 and "reservation_conflict" in err
    payload = cli_json(
        db_path,
        "reservation",
        "check-in",
        "1",
        "--tariff-id",
        "1",
        "--start-meter-mwh",
        "0",
        "--at",
        "2026-12-25T12:05:00Z",
    )
    assert payload["status"] == "active"
    payload = cli_json(
        db_path,
        "reservation",
        "upcoming",
        "--customer-id",
        "1",
        "--at",
        "2026-12-25T12:10:00Z",
    )
    assert payload["total"] == 1
    payload = cli_json(db_path, "reservation", "sweep", "--at", "2026-12-26T00:00:00Z")
    assert payload["expired"] == 0


def test_fault_and_maintenance_verbs(db_path: Path, cli_network: dict[str, int]) -> None:
    payload = cli_json(
        db_path,
        "fault",
        "open",
        "--charge-point-id",
        "1",
        "--code",
        "E_STOP",
        "--severity",
        "critical",
    )
    payload = cli_json(db_path, "charge-point", "show", "1")
    assert payload["status"] == "faulted"
    for verb in ("acknowledge", "start-work", "resolve", "close"):
        code, payload, err = run_json(db_path, "fault", verb, "1")
        assert code == 0, (verb, err)
    payload = cli_json(db_path, "charge-point", "show", "1")
    assert payload["status"] == "online"
    payload = cli_json(
        db_path,
        "maintenance-job",
        "schedule",
        "--charge-point-id",
        "1",
        "--title",
        "Inspect",
        "--scheduled-for",
        "2026-12-28",
        "--estimated-cost-cents",
        "10000",
    )
    cli_ok(db_path, "maintenance-job", "start", "1")
    payload = cli_json(
        db_path,
        "maintenance-job",
        "complete",
        "1",
        "--actual-cost-cents",
        "9000",
    )
    assert payload["status"] == "completed"


def test_load_verbs(db_path: Path, cli_network: dict[str, int]) -> None:
    _start(db_path)
    payload = cli_json(db_path, "site", "load-status", "1", "--at", "2026-12-25T10:30:00Z")
    assert payload["load_kw"] == 150 and payload["headroom_kw"] == 250
    payload = cli_json(
        db_path,
        "load-event",
        "schedule",
        "--site-id",
        "1",
        "--starts-at",
        "2026-12-25T10:00:00Z",
        "--ends-at",
        "2026-12-25T12:00:00Z",
        "--cap-kw",
        "100",
        "--reason",
        "grid_signal",
    )
    payload = cli_json(
        db_path,
        "site",
        "curtailment-plan",
        "1",
        "--at",
        "2026-12-25T10:30:00Z",
    )
    assert payload["curtailment_needed"] is True
    allocations = payload["allocations"]
    assert isinstance(allocations, list)
    assert allocations[0]["cap_kw"] == 100
    payload = cli_json(db_path, "load-event", "sweep", "--at", "2026-12-25T10:30:00Z")
    assert payload["activated"] == 1
    cli_ok(db_path, "load-event", "cancel", "1")


def test_session_cancel_and_fault_verbs(db_path: Path, cli_network: dict[str, int]) -> None:
    _start(db_path)
    payload = cli_json(db_path, "session", "cancel", "1")
    assert payload["status"] == "cancelled"
    _start(db_path)
    payload = cli_json(db_path, "session", "fault", "2")
    assert payload["status"] == "faulted"
    code, _, err = run_cli(db_path, "session", "cancel", "2")
    assert code == 1 and "invalid_state" in err
