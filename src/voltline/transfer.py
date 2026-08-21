"""JSON export/import with a schema derived from the entity specs.

Export never includes hidden fields (API key hashes) or protected
operation-owned fields (computed amounts, balances): a transfer file is
master data and record skeletons, not a database dump — backup/restore
is the tool for exact copies. Import validates the whole document
against the derived JSON Schema first, then applies rows in entity
dependency order inside one transaction with a savepoint per row, so a
bad row is reported by position while a crash rolls back the file.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from pathlib import Path

import jsonschema

from voltline import __version__
from voltline.errors import (
    EnvironmentError_,
    PartialError,
    ValidationError,
    VoltlineError,
)
from voltline.queries import list_records
from voltline.spec import Entity, Field
from voltline.specs import ENTITIES, get_entity
from voltline.store import Record, create_record, secure_file, transaction
from voltline.timeutil import format_ts, now_utc

FORMAT = "voltline-transfer"
FORMAT_VERSION = 1


def _field_schema(field: Field) -> dict[str, object]:
    schema: dict[str, object]
    if field.kind in {"text", "enum"}:
        schema = {"type": "string", "maxLength": field.max_length}
        if field.kind == "enum":
            schema["enum"] = list(field.choices)
    elif field.kind == "bool":
        schema = {"type": "boolean"}
    elif field.kind in {"timestamp", "date"}:
        schema = {"type": "string", "maxLength": 64}
    else:
        schema = {"type": "integer"}
        if field.minimum is not None:
            schema["minimum"] = field.minimum
        if field.maximum is not None:
            schema["maximum"] = field.maximum
    if not field.required:
        schema = {"anyOf": [schema, {"type": "null"}]}
    return schema


def entity_schema(entity: Entity) -> dict[str, object]:
    """JSON Schema for one transferable record: writable fields only."""
    properties = {
        field.name: _field_schema(field) for field in entity.writable_fields()
    }
    properties["id"] = {"type": "integer", "minimum": 1}
    required = [f.name for f in entity.writable_fields() if f.required]
    return _object_schema(properties, required)


def _object_schema(properties: Mapping[str, object],
                   required: list[str] | None = None) -> dict[str, object]:
    """Closed JSON-Schema object: unknown keys refused everywhere."""
    schema: dict[str, object] = {
        "type": "object", "additionalProperties": False,
        "properties": dict(properties),
    }
    if required is not None:
        schema["required"] = required
    return schema


def transfer_schema() -> dict[str, object]:
    entities = _object_schema({
        entity.name: {"type": "array", "items": entity_schema(entity)}
        for entity in ENTITIES
    })
    schema = _object_schema(
        {
            "format": {"const": FORMAT},
            "format_version": {"const": FORMAT_VERSION},
            "exported_at": {"type": "string"},
            "voltline_version": {"type": "string"},
            "entities": entities,
        },
        ["format", "format_version", "entities"],
    )
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Voltline transfer file",
        **schema,
    }


def export_data(conn: sqlite3.Connection, entity_names: list[str] | None = None) -> Record:
    selected = [get_entity(name) for name in entity_names] if entity_names else list(ENTITIES)
    entities: dict[str, object] = {}
    for entity in selected:
        records: list[Record] = []
        while True:
            page, total = list_records(
                conn, entity, limit=1_000, offset=len(records)
            )
            records.extend(page)
            if len(records) >= total:
                break
        writable = {field.name for field in entity.writable_fields()}
        entities[entity.name] = [
            {key: value for key, value in record.items() if key in writable or key == "id"}
            for record in records
        ]
    return {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "exported_at": format_ts(now_utc()),
        "voltline_version": __version__,
        "entities": entities,
    }


def write_export(conn: sqlite3.Connection, path: Path, entity_names: list[str] | None) -> Record:
    data = export_data(conn, entity_names)
    try:
        path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except OSError as exc:
        raise EnvironmentError_(f"cannot write export {path}: {exc}") from exc
    secure_file(path)
    entities = data["entities"]
    if not isinstance(entities, dict):  # export_data guarantees this shape
        raise EnvironmentError_("export produced a malformed document")
    return {
        "path": str(path),
        "entities": {name: len(rows) for name, rows in entities.items()},
        "records": sum(len(rows) for rows in entities.values()),
    }


def _load_document(path: Path) -> dict[str, object]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise EnvironmentError_(f"cannot read import {path}: {exc}") from exc
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"import file is not valid JSON: {exc}", code="bad_json") from exc
    if not isinstance(document, dict):
        raise ValidationError("import document must be a JSON object", code="bad_document")
    return document


def validate_document(document: dict[str, object]) -> None:
    """Schema-validate, naming protected/hidden fields explicitly first.

    The schema already forbids them via additionalProperties, but an
    operator importing a hand-edited file deserves to hear "amount_cents
    is operation-owned", not a generic schema path error.
    """
    entities = document.get("entities")
    if isinstance(entities, dict):
        for name, rows in entities.items():
            entity = get_entity(name) if name in {e.name for e in ENTITIES} else None
            if entity is None or not isinstance(rows, list):
                continue
            for index, row in enumerate(rows):
                if not isinstance(row, dict):
                    continue
                for key in row:
                    field = entity.field(str(key))
                    if field is not None and field.hidden:
                        raise ValidationError(
                            f"{name}[{index}].{key} is a hidden field and is never imported",
                            code="hidden_field",
                        )
                    if field is not None and field.protected:
                        raise ValidationError(
                            f"{name}[{index}].{key} is operation-owned;"
                            " import refuses to set it",
                            code="protected_field",
                        )
    try:
        jsonschema.validate(document, transfer_schema())
    except jsonschema.ValidationError as exc:
        path = ".".join(str(part) for part in exc.absolute_path)
        raise ValidationError(
            f"import document fails schema at {path or '<root>'}: {exc.message}",
            code="schema_violation",
        ) from exc


def import_data(conn: sqlite3.Connection, path: Path, *, actor: str) -> Record:
    """Apply a transfer file; row failures are partial, reported, exit 1."""
    document = _load_document(path)
    validate_document(document)
    entities = document["entities"]
    if not isinstance(entities, dict):  # schema validation guarantees this
        raise ValidationError("entities must be an object", code="bad_document")
    imported: dict[str, int] = {}
    failures: list[Record] = []
    with transaction(conn):
        for entity in ENTITIES:
            rows = entities.get(entity.name) or []
            if not isinstance(rows, list):
                raise ValidationError(
                    f"{entity.name} must be an array", code="bad_document"
                )
            count = 0
            for index, row in enumerate(rows):
                if not isinstance(row, dict):
                    raise ValidationError(
                        f"{entity.name}[{index}] must be an object",
                        code="bad_document",
                    )
                values = {k: v for k, v in row.items() if k != "id"}
                conn.execute("SAVEPOINT import_row")
                try:
                    create_record(conn, entity, values, actor=actor)
                except (VoltlineError, sqlite3.IntegrityError) as exc:
                    # Per-row data failure: report and keep going. Any
                    # other exception is a bug and rolls back the file.
                    conn.execute("ROLLBACK TO import_row")
                    conn.execute("RELEASE import_row")
                    failures.append(
                        {
                            "entity": entity.name,
                            "index": index,
                            "error": getattr(exc, "code", "error"),
                            "message": str(exc),
                        }
                    )
                else:
                    conn.execute("RELEASE import_row")
                    count += 1
            if rows:
                imported[entity.name] = count
    result: Record = {"imported": imported, "failures": failures}
    if failures:
        error = PartialError(
            f"{len(failures)} row(s) failed to import; the rest were applied"
        )
        error.result = result  # type: ignore[attr-defined]
        raise error
    return result
