"""JSON transfer: schema derivation, export filters, import refusals."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from conftest import ACTOR, completed_session, make
from voltline.domain import accounts
from voltline.errors import PartialError, ValidationError
from voltline.queries import list_records
from voltline.specs import ENTITIES, get_entity
from voltline.store import Record, connect, initialise, transaction
from voltline.transfer import (
    entity_schema,
    export_data,
    import_data,
    transfer_schema,
    validate_document,
    write_export,
)


def _fresh(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "imported.db")
    initialise(conn)
    return conn


def test_schema_derived_from_specs() -> None:
    schema = transfer_schema()
    entities = schema["properties"]["entities"]["properties"]  # type: ignore[index]
    assert set(entities) == {entity.name for entity in ENTITIES}
    session_schema = entity_schema(get_entity("session"))
    properties = session_schema["properties"]  # type: ignore[assignment]
    assert "amount_cents" not in properties  # protected: operation-owned
    assert "connector_id" in properties
    key_schema = entity_schema(get_entity("api_key"))
    assert "key_hash" not in key_schema["properties"]  # type: ignore[operator]
    site_schema = entity_schema(get_entity("site"))
    assert site_schema["required"] == ["name", "code", "grid_capacity_kw"]


def test_export_excludes_hidden_and_protected(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network)
    issued = accounts.issue_api_key(conn, actor=ACTOR, label="app")
    data = export_data(conn)
    text = json.dumps(data)
    assert str(issued["secret"]) not in text
    assert "key_hash" not in text
    assert "amount_cents" not in text
    assert "balance_cents" not in text
    entities = data["entities"]
    assert isinstance(entities, dict)
    assert len(entities["site"]) == 1
    assert len(entities["session"]) == 1
    assert data["format"] == "voltline-transfer"


def test_export_selected_entities(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    data = export_data(conn, ["site", "tariff"])
    entities = data["entities"]
    assert isinstance(entities, dict)
    assert set(entities) == {"site", "tariff"}


def test_roundtrip_into_fresh_database(
    conn: sqlite3.Connection, network: dict[str, Record], tmp_path: Path
) -> None:
    path = tmp_path / "export.json"
    report = write_export(conn, path, None)
    assert report["records"] == 5
    target = _fresh(tmp_path)
    result = import_data(target, path, actor=ACTOR)
    imported = result["imported"]
    assert isinstance(imported, dict)
    assert imported["site"] == 1
    assert imported["connector"] == 1
    rows, total = list_records(target, get_entity("connector"))
    assert total == 1
    assert rows[0]["label"] == "A"
    target.close()


def test_import_refuses_protected_and_hidden(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    for entity, field in (("session", "amount_cents"), ("api_key", "key_hash"),
                          ("customer", "balance_cents")):
        document = {
            "format": "voltline-transfer", "format_version": 1,
            "entities": {entity: [{field: 1}]},
        }
        with pytest.raises(ValidationError) as excinfo:
            validate_document(document)
        assert field in str(excinfo.value)


def test_import_schema_violations_named(tmp_path: Path) -> None:
    document = {
        "format": "voltline-transfer", "format_version": 1,
        "entities": {"site": [{"name": "X", "code": "X1",
                               "grid_capacity_kw": "lots"}]},
    }
    with pytest.raises(ValidationError) as excinfo:
        validate_document(document)
    assert excinfo.value.code == "schema_violation"
    unknown = {"format": "voltline-transfer", "format_version": 1,
               "entities": {"spaceship": []}}
    with pytest.raises(ValidationError):
        validate_document(unknown)
    wrong_format = {"format": "other", "format_version": 1, "entities": {}}
    with pytest.raises(ValidationError):
        validate_document(wrong_format)


def test_import_partial_failure_reports_rows(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    make(conn, "site", code="TAKEN")
    document = {
        "format": "voltline-transfer", "format_version": 1,
        "entities": {"site": [
            {"name": "Good", "code": "GOOD", "grid_capacity_kw": 10},
            {"name": "Dupe", "code": "TAKEN", "grid_capacity_kw": 10},
            {"name": "Also good", "code": "GOOD2", "grid_capacity_kw": 10},
        ]},
    }
    path = tmp_path / "partial.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(PartialError) as excinfo:
        import_data(conn, path, actor=ACTOR)
    assert excinfo.value.exit_code == 1
    result = excinfo.value.result  # type: ignore[attr-defined]
    assert result["imported"]["site"] == 2
    assert len(result["failures"]) == 1
    assert result["failures"][0]["index"] == 1
    _rows, total = list_records(conn, get_entity("site"))
    assert total == 3  # TAKEN + two good rows; the dupe did not apply


def test_import_bad_json_and_missing_file(tmp_path: Path) -> None:
    conn = _fresh(tmp_path)
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValidationError):
        import_data(conn, bad, actor=ACTOR)
    with pytest.raises(Exception) as excinfo:
        import_data(conn, tmp_path / "missing.json", actor=ACTOR)
    assert getattr(excinfo.value, "code", "") == "environment_error"
    conn.close()


def test_export_pages_past_ten_thousand_rows(conn: sqlite3.Connection) -> None:
    stamp = "2026-12-25T00:00:00Z"
    with transaction(conn):
        conn.executemany(
            "INSERT INTO sites (name, code, grid_capacity_kw, status,"
            " created_at, updated_at) VALUES (?, ?, 100, 'planned', ?, ?)",
            [(f"Site {n}", f"S{n}", stamp, stamp) for n in range(10_001)],
        )
    data = export_data(conn, ["site"])
    entities = data["entities"]
    assert isinstance(entities, dict)
    rows = entities["site"]
    assert isinstance(rows, list)
    assert len(rows) == 10_001
