"""Edge behaviour: crash mapping and platform failure paths."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from conftest import cli_json, cli_ok, make, open_db, run_cli
from voltline import observability
from voltline.backup import create_backup, restore_backup
from voltline.errors import EnvironmentError_, ValidationError
from voltline.spec import Entity, Field
from voltline.store import connect, initialise, schema_version
from voltline.transfer import entity_schema, validate_document, write_export


def test_cli_crash_maps_to_internal_error(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import voltline.cli as cli_module

    def explode(ctx: object, args: object) -> tuple[object, int]:
        raise RuntimeError("boom")

    monkeypatch.setattr(cli_module, "_cmd_version", explode)
    # build_parser captured the original function object at registration
    # time in main(); patch through a fresh parser instead:
    parser = cli_module.build_parser()
    args = parser.parse_args(["--db", str(db_path), "version"])
    args.handler = explode
    monkeypatch.setattr(
        cli_module.argparse.ArgumentParser, "parse_args",
        lambda _self, _argv=None: args,
    )
    code = cli_module.main(["--db", str(db_path), "version"])
    assert code == 2


def test_cli_debug_reraises(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import voltline.cli as cli_module

    def explode(ctx: object, args: object) -> tuple[object, int]:
        raise RuntimeError("boom")

    parser = cli_module.build_parser()
    args = parser.parse_args(["--db", str(db_path), "version"])
    args.handler = explode
    monkeypatch.setattr(
        cli_module.argparse.ArgumentParser, "parse_args",
        lambda _self, _argv=None: args,
    )
    monkeypatch.setenv("VOLTLINE_DEBUG", "1")
    with pytest.raises(RuntimeError, match="boom"):
        cli_module.main(["--db", str(db_path), "version"])



def test_sentry_init_with_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, object]] = []
    captured: list[BaseException] = []
    monkeypatch.setattr(
        observability.sentry_sdk, "init",
        lambda **kwargs: calls.append(kwargs),
    )
    monkeypatch.setattr(
        observability.sentry_sdk, "capture_exception",
        lambda exc: captured.append(exc),
    )
    monkeypatch.setenv("SENTRY_DSN", "https://public@example.invalid/1")
    assert observability.init_error_tracking() is True
    assert observability.error_tracking_enabled() is True
    assert calls and calls[0]["dsn"] == "https://public@example.invalid/1"
    assert calls[0]["traces_sample_rate"] == 0.0
    observability.capture_exception(RuntimeError("captured"))
    assert len(captured) == 1
    monkeypatch.delenv("SENTRY_DSN")
    assert observability.init_error_tracking() is False
    observability.capture_exception(RuntimeError("ignored"))
    assert len(captured) == 1


def test_backup_failure_paths(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    make(conn, "site")
    with pytest.raises(EnvironmentError_):
        restore_backup(tmp_path / "missing.db", tmp_path / "target.db")
    # Destination parent missing is an environment error, not a crash.
    with pytest.raises(EnvironmentError_):
        create_backup(conn, tmp_path / "nope" / "b.db")


def test_transfer_write_failure_and_bool_schema(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    with pytest.raises(EnvironmentError_):
        write_export(conn, tmp_path / "no-dir" / "x.json", None)
    bool_entity = Entity(
        name="gadget", table="gadgets", description="x",
        fields=(Field("enabled", "bool", required=True),),
    )
    schema = entity_schema(bool_entity)
    properties = schema["properties"]
    assert isinstance(properties, dict)
    assert properties["enabled"] == {"type": "boolean"}
    with pytest.raises(ValidationError):
        validate_document({"format": "voltline-transfer",
                           "format_version": 1, "entities": []})


def test_connect_bad_directory_and_schema_version(tmp_path: Path) -> None:
    with pytest.raises(EnvironmentError_):
        connect(tmp_path / "missing-dir" / "x.db")
    fresh = connect(tmp_path / "fresh.db")
    assert schema_version(fresh) is None
    initialise(fresh)
    assert schema_version(fresh) == 2
    fresh.close()


def test_bool_field_cli_roundtrip(db_path: Path) -> None:
    # No entity has a bool field yet; the flag machinery is exercised
    # through filter parsing errors instead of inventing a field.
    cli_ok(
        db_path, "site", "create", "--name", "X", "--code", "X1",
        "--grid-capacity-kw", "10",
    )
    payload = cli_json(
        db_path, "site", "list", "--filter", "status=planned")
    assert payload["total"] == 1
    code, _, err = run_cli(db_path, "site", "list", "--filter", "grid_capacity_kw=abc")
    assert code == 2 and "bad_filter" in err
    code, _, err = run_cli(db_path, "site", "list", "--filter", "noequals")
    assert code == 2 and "bad_filter" in err


def test_actor_env_fallback(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VOLTLINE_ACTOR", "env-operator")
    _out = cli_ok(
        db_path, "site", "create", "--name", "Env", "--code", "ENV",
        "--grid-capacity-kw", "10", actor=None,
    )
    payload = cli_json(db_path, "audit", "list", "--entity", "site")
    rows = payload["rows"]
    assert isinstance(rows, list) and rows[0]["actor"] == "env-operator"


def test_initialise_fast_path_takes_no_write_lock(tmp_path: Path) -> None:
    path = tmp_path / "locked.db"
    first = connect(path)
    initialise(first)
    first.execute("BEGIN IMMEDIATE")
    try:
        second = connect(path)
        second.execute("PRAGMA busy_timeout = 200")
        initialise(second)  # already current: read-only fast path
        second.close()
    finally:
        first.execute("ROLLBACK")
        first.close()


def test_initialise_refuses_unknown_schema_version(tmp_path: Path) -> None:
    with open_db(tmp_path / "future.db") as conn:
        conn.execute(
            "UPDATE schema_meta SET value = '99' WHERE key = 'schema_version'"
        )
        with pytest.raises(EnvironmentError_) as excinfo:
            initialise(conn)
        assert excinfo.value.code == "bad_schema_version"


def test_cli_missing_database_directory_is_typed_error(tmp_path: Path) -> None:
    code, out, err = run_cli(tmp_path / "no-such-dir" / "voltline.db", "version")
    assert code == 2
    assert out == ""
    assert "error[environment_error]" in err
    assert "database directory does not exist" in err
    assert "Traceback" not in err


def test_schema_version_refuses_corrupt_database(tmp_path: Path) -> None:
    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"this is not a sqlite database" * 64)
    raw = sqlite3.connect(garbage)
    try:
        with pytest.raises(EnvironmentError_) as excinfo:
            schema_version(raw)
        assert excinfo.value.code == "corrupt_database"
    finally:
        raw.close()
    stamped = connect(tmp_path / "stamped.db")
    initialise(stamped)
    stamped.execute(
        "UPDATE schema_meta SET value = 'abc' WHERE key = 'schema_version'")
    with pytest.raises(EnvironmentError_) as bad_stamp:
        schema_version(stamped)
    assert bad_stamp.value.code == "corrupt_database"
    stamped.close()


def test_initialise_migrates_v1_database_forward(tmp_path: Path) -> None:
    """A v1 database gains tables added since, keeps its rows, restamps."""
    with open_db(tmp_path / "v1.db") as conn:
        site = make(conn, "site", name="Legacy Yard", code="LEGACY-1")
        conn.execute("DROP TABLE notifications")
        conn.execute(
            "UPDATE schema_meta SET value = '1' WHERE key = 'schema_version'")
        initialise(conn)
        assert schema_version(conn) == 2
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "notifications" in tables
        kept = conn.execute(
            "SELECT name FROM sites WHERE id = ?", (site["id"],)).fetchone()
        assert kept[0] == "Legacy Yard"
        initialise(conn)  # current stamp: read-only fast path, no error
        assert schema_version(conn) == 2


def test_initialise_adds_columns_an_older_table_lacks(tmp_path: Path) -> None:
    """Additive migration: missing spec columns return, rows keep data.

    A table created before a field existed must gain the column
    before the version stamp moves; stamping over the gap would
    leave every later query naming the column to fail.
    """
    with open_db(tmp_path / "older.db") as conn:
        site = make(conn, "site", name="Old Yard", code="OLD-1",
                    address="1 Legacy Road")
        customer = make(conn, "customer", credit_limit_cents=5000)
        conn.execute("ALTER TABLE sites DROP COLUMN address")
        conn.execute("ALTER TABLE customers DROP COLUMN credit_limit_cents")
        conn.execute(
            "UPDATE schema_meta SET value = '1' WHERE key = 'schema_version'")
        initialise(conn)
        assert schema_version(conn) == 2
        site_columns = {row[1] for row in conn.execute(
            "PRAGMA table_info(sites)")}
        assert "address" in site_columns
        kept = conn.execute(
            "SELECT name, address FROM sites WHERE id = ?",
            (site["id"],)).fetchone()
        assert kept[0] == "Old Yard"
        assert kept[1] is None  # added column: no spec default to backfill
        limit = conn.execute(
            "SELECT credit_limit_cents FROM customers WHERE id = ?",
            (customer["id"],)).fetchone()
        assert limit[0] == 0  # spec default backfills existing rows
        fresh = make(conn, "site", name="New Yard", code="NEW-1",
                     address="2 Current Road")
        assert fresh["address"] == "2 Current Road"
