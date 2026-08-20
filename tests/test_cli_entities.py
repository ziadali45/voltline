"""Generated entity commands through the real CLI entry point."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import cli_json, cli_ok, run_cli, run_json
from voltline import __version__
from voltline.cli import build_parser, leaf_commands
from voltline.specs import ENTITIES


def test_leaf_commands_cover_every_entity() -> None:
    commands = leaf_commands(build_parser())
    assert len(commands) == len(set(commands))
    assert len(commands) >= 5 * len(ENTITIES)
    for insight in ("rollout-progress", "failure-clusters", "readiness"):
        assert f"firmware-campaign {insight}" in commands
    for entity in ENTITIES:
        for verb in ("create", "list", "show", "update", "delete"):
            assert f"{entity.cli_name} {verb}" in commands


def test_site_crud_cycle(db_path: Path) -> None:
    payload = cli_json(
        db_path,
        "site",
        "create",
        "--name",
        "Harbour",
        "--code",
        "HAR",
        "--grid-capacity-kw",
        "400",
        "--status",
        "active",
        "--city",
        "Porto",
    )
    assert payload["id"] == 1
    payload = cli_json(db_path, "site", "show", "1")
    assert payload["city"] == "Porto"
    payload = cli_json(db_path, "site", "update", "1", "--city", "Lisbon")
    assert payload["city"] == "Lisbon"
    payload = cli_json(db_path, "site", "list", "--filter", "city=Lisbon")
    assert payload["total"] == 1
    payload = cli_json(db_path, "site", "delete", "1")
    code, _, err = run_json(db_path, "site", "show", "1")
    assert code == 1
    assert "not_found" in err


def test_text_output_and_search(db_path: Path, cli_network: dict[str, int]) -> None:
    out = cli_ok(db_path, "site", "list")
    assert "HARBOUR" in out and "total" in out
    payload = cli_json(db_path, "connector", "list", "--search", "ccs")
    assert payload["total"] == 1
    payload = cli_json(db_path, "connector", "list", "--filter", "standard=chademo")
    assert payload["total"] == 0


def test_missing_actor_is_exit_2(db_path: Path) -> None:
    code, _, err = run_cli(
        db_path,
        "site",
        "create",
        "--name",
        "X",
        "--code",
        "X1",
        "--grid-capacity-kw",
        "10",
        actor=None,
    )
    assert code == 2
    assert "missing_actor" in err


def test_validation_errors_exit_2(db_path: Path) -> None:
    code, _, err = run_cli(
        db_path,
        "site",
        "create",
        "--name",
        "X",
        "--code",
        "X1",
        "--grid-capacity-kw",
        "0",
    )
    assert code == 2 and "below_minimum" in err
    code, _, err = run_cli(db_path, "customer", "create", "--name", "A", "--email", "not-an-email")
    assert code == 2 and "bad_email" in err
    code, _, _ = run_cli(db_path, "site", "create", "--name", "X")
    assert code == 2  # argparse: missing required flags are not required, domain says so


def test_domain_records_refuse_generic_writes(db_path: Path, cli_network: dict[str, int]) -> None:
    for argv in (
        [
            "session",
            "create",
            "--connector-id",
            "1",
            "--tariff-id",
            "1",
            "--started-at",
            "2026-12-25T10:00:00Z",
        ],
        ["session", "update", "1", "--status", "completed"],
        ["session", "delete", "1"],
        [
            "invoice",
            "create",
            "--customer-id",
            "1",
            "--period-start",
            "2026-12-01",
            "--period-end",
            "2026-12-31",
        ],
        ["api-key", "create", "--label", "x"],
    ):
        code, _, err = run_cli(db_path, *argv)
        assert code == 1, argv
        assert "domain_writes_only" in err
    # Reads stay generic.
    payload = cli_json(db_path, "session", "list")
    assert payload["total"] == 0


def test_protected_fields_have_no_flags(db_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        run_cli(
            db_path,
            "customer",
            "create",
            "--name",
            "A",
            "--email",
            "a@b.co",
            "--balance-cents",
            "100",
        )
    assert excinfo.value.code == 2  # argparse rejects the unknown flag


def test_list_paging_flags(db_path: Path) -> None:
    for index in range(3):
        cli_ok(
            db_path,
            "site",
            "create",
            "--name",
            f"S{index}",
            "--code",
            f"S{index}",
            "--grid-capacity-kw",
            "10",
        )
    payload = cli_json(db_path, "site", "list", "--limit", "2")
    assert payload["total"] == 3
    assert len(payload["rows"]) == 2  # type: ignore[arg-type]
    payload = cli_json(db_path, "site", "list", "--limit", "2", "--offset", "2")
    assert len(payload["rows"]) == 1  # type: ignore[arg-type]
    code, _, err = run_cli(db_path, "site", "list", "--limit", "0")
    assert code == 1 and "bad_limit" in err
    code, _, err = run_cli(db_path, "site", "list", "--filter", "bogus=1")
    assert code == 2 and "bad_filter" in err


def test_version_and_init(db_path: Path) -> None:
    code, out, _ = run_cli(db_path, "version")
    assert code == 0 and __version__ in out
    payload = cli_json(db_path, "init")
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
