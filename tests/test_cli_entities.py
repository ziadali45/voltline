"""Generated entity commands through the real CLI entry point."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import run_cli, run_json

from voltline.cli import build_parser, leaf_commands
from voltline.specs import ENTITIES


def test_leaf_command_count_pinned() -> None:
    commands = leaf_commands(build_parser())
    assert len(commands) == 177
    assert len(ENTITIES) == 21
    for entity in ENTITIES:
        for verb in ("create", "list", "show", "update", "delete"):
            assert f"{entity.cli_name} {verb}" in commands


def test_site_crud_cycle(db_path: Path) -> None:
    code, payload, err = run_json(
        db_path, "site", "create", "--name", "Harbour", "--code", "HAR",
        "--grid-capacity-kw", "400", "--status", "active", "--city", "Porto",
    )
    assert code == 0, err
    assert isinstance(payload, dict) and payload["id"] == 1
    code, payload, _ = run_json(db_path, "site", "show", "1")
    assert code == 0 and isinstance(payload, dict)
    assert payload["city"] == "Porto"
    code, payload, _ = run_json(db_path, "site", "update", "1", "--city", "Lisbon")
    assert code == 0 and isinstance(payload, dict)
    assert payload["city"] == "Lisbon"
    code, payload, _ = run_json(db_path, "site", "list", "--filter", "city=Lisbon")
    assert code == 0 and isinstance(payload, dict)
    assert payload["total"] == 1
    code, payload, _ = run_json(db_path, "site", "delete", "1")
    assert code == 0
    code, _, err = run_json(db_path, "site", "show", "1")
    assert code == 1
    assert "not_found" in err


def test_text_output_and_search(db_path: Path, cli_network: dict[str, int]) -> None:
    code, out, _ = run_cli(db_path, "site", "list")
    assert code == 0
    assert "HARBOUR" in out and "total" in out
    code, payload, _ = run_json(db_path, "connector", "list", "--search", "ccs")
    assert code == 0 and isinstance(payload, dict)
    assert payload["total"] == 1
    code, payload, _ = run_json(
        db_path, "connector", "list", "--filter", "standard=chademo")
    assert isinstance(payload, dict) and payload["total"] == 0


def test_missing_actor_is_exit_2(db_path: Path) -> None:
    code, _, err = run_cli(
        db_path, "site", "create", "--name", "X", "--code", "X1",
        "--grid-capacity-kw", "10", actor=None,
    )
    assert code == 2
    assert "missing_actor" in err


def test_validation_errors_exit_2(db_path: Path) -> None:
    code, _, err = run_cli(
        db_path, "site", "create", "--name", "X", "--code", "X1",
        "--grid-capacity-kw", "0",
    )
    assert code == 2 and "below_minimum" in err
    code, _, err = run_cli(
        db_path, "customer", "create", "--name", "A", "--email", "not-an-email")
    assert code == 2 and "bad_email" in err
    code, _, _ = run_cli(db_path, "site", "create", "--name", "X")
    assert code == 2  # argparse: missing required flags are not required, domain says so


def test_domain_records_refuse_generic_writes(
    db_path: Path, cli_network: dict[str, int]
) -> None:
    for argv in (
        ["session", "create", "--connector-id", "1", "--tariff-id", "1",
         "--started-at", "2026-12-25T10:00:00Z"],
        ["session", "update", "1", "--status", "completed"],
        ["session", "delete", "1"],
        ["invoice", "create", "--customer-id", "1",
         "--period-start", "2026-12-01", "--period-end", "2026-12-31"],
        ["api-key", "create", "--label", "x"],
    ):
        code, _, err = run_cli(db_path, *argv)
        assert code == 1, argv
        assert "domain_writes_only" in err
    # Reads stay generic.
    code, payload, _ = run_json(db_path, "session", "list")
    assert code == 0 and isinstance(payload, dict) and payload["total"] == 0


def test_protected_fields_have_no_flags(db_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        run_cli(
            db_path, "customer", "create", "--name", "A", "--email", "a@b.co",
            "--balance-cents", "100",
        )
    assert excinfo.value.code == 2  # argparse rejects the unknown flag


def test_list_paging_flags(db_path: Path) -> None:
    for index in range(3):
        code, _, err = run_cli(
            db_path, "site", "create", "--name", f"S{index}", "--code", f"S{index}",
            "--grid-capacity-kw", "10",
        )
        assert code == 0, err
    code, payload, _ = run_json(db_path, "site", "list", "--limit", "2")
    assert isinstance(payload, dict)
    assert payload["total"] == 3
    assert len(payload["rows"]) == 2  # type: ignore[arg-type]
    code, payload, _ = run_json(
        db_path, "site", "list", "--limit", "2", "--offset", "2")
    assert isinstance(payload, dict) and len(payload["rows"]) == 1  # type: ignore[arg-type]
    code, _, err = run_cli(db_path, "site", "list", "--limit", "0")
    assert code == 1 and "bad_limit" in err
    code, _, err = run_cli(db_path, "site", "list", "--filter", "bogus=1")
    assert code == 2 and "bad_filter" in err


def test_version_and_init(db_path: Path) -> None:
    code, out, _ = run_cli(db_path, "version")
    assert code == 0 and "0.1.0" in out
    code, payload, _ = run_json(db_path, "init")
    assert code == 0 and isinstance(payload, dict)
    assert payload["initialised"] is True


def test_json_error_shape(db_path: Path) -> None:
    code, out, err = run_cli(db_path, "--json", "site", "show", "99")
    assert code == 1
    assert out == ""
    error = json.loads(err)
    assert error["error"] == "not_found"


@pytest.mark.parametrize("argv", [["site"], ["bogus-command"], ["site", "bogus"]])
def test_argparse_errors_exit_2(db_path: Path, argv: list[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        run_cli(db_path, *argv)
    assert excinfo.value.code == 2
