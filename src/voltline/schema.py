"""SQLite DDL derived from entity specs, plus the identifier barrier.

Values are always bound parameters. Identifiers (table/column names)
cannot be bound, so they pass through :func:`ident`, which only accepts
names declared in the specs or the small system-table allowlist. That is
the single choke point every query builder uses; there is no other path
by which a caller-supplied string can become SQL syntax.
"""

from __future__ import annotations

from voltline.errors import ValidationError
from voltline.spec import SQL_TYPES, Entity, Field
from voltline.specs import BY_NAME, ENTITIES

SCHEMA_VERSION = 2

_SYSTEM_IDENTIFIERS = frozenset(
    {
        "audit_log",
        "schema_meta",
        "id",
        "created_at",
        "updated_at",
        "actor",
        "action",
        "entity",
        "entity_id",
        "before_json",
        "after_json",
        "recorded_at",
        "key",
        "value",
    }
)


def _allowed_identifiers() -> frozenset[str]:
    names = set(_SYSTEM_IDENTIFIERS)
    for entity in ENTITIES:
        names.add(entity.table)
        names.update(field.name for field in entity.fields)
    return frozenset(names)


ALLOWED_IDENTIFIERS = _allowed_identifiers()


def ident(name: str) -> str:
    """Quote an identifier iff it is declared; refuse everything else."""
    if name not in ALLOWED_IDENTIFIERS:
        raise ValidationError(f"identifier not allowed: {name!r}", code="bad_identifier")
    return f'"{name}"'


def sql_literal(value: str) -> str:
    """Quote a spec-declared string literal for DDL.

    DDL cannot bind parameters, so enum choices and string defaults
    pass through this single barrier: control characters are refused
    outright and embedded quotes are doubled per SQL rules.
    """
    if any(ord(char) < 0x20 for char in value):
        raise ValidationError(f"unsafe DDL literal: {value!r}",
                              code="bad_literal")
    return "'" + value.replace("'", "''") + "'"


def _column_ddl(field: Field, *, for_alter: bool = False) -> str:
    parts = [ident(field.name), SQL_TYPES[field.kind]]
    # SQLite cannot add a NOT NULL or UNIQUE column to a populated
    # table; an added column carries its spec default instead and
    # validation enforces required/unique on every write.
    if field.required and not for_alter:
        parts.append("NOT NULL")
    if field.unique and not for_alter:
        parts.append("UNIQUE")
    if for_alter and isinstance(field.default, int) and not isinstance(
            field.default, bool):
        parts.append(f"DEFAULT {field.default}")
    if for_alter and isinstance(field.default, str):
        parts.append(f"DEFAULT {sql_literal(field.default)}")
    if field.kind == "ref" and field.ref is not None:
        target = BY_NAME[field.ref]
        parts.append(f"REFERENCES {ident(target.table)}({ident('id')})")
    if field.kind == "enum":
        choices = ", ".join(sql_literal(choice) for choice in field.choices)
        parts.append(f"CHECK ({ident(field.name)} IN ({choices}))")
    if field.minimum is not None and field.kind in {"int", "cents", "mwh", "kw", "ref"}:
        parts.append(f"CHECK ({ident(field.name)} >= {field.minimum})")
    if field.maximum is not None and field.kind in {"int", "cents", "mwh", "kw"}:
        parts.append(f"CHECK ({ident(field.name)} <= {field.maximum})")
    return " ".join(parts)


def create_table_sql(entity: Entity) -> str:
    columns = [
        f"{ident('id')} INTEGER PRIMARY KEY AUTOINCREMENT",
        *(_column_ddl(field) for field in entity.fields),
        f"{ident('created_at')} TEXT NOT NULL",
        f"{ident('updated_at')} TEXT NOT NULL",
    ]
    for group in entity.unique_together:
        columns.append(f"UNIQUE ({', '.join(ident(name) for name in group)})")
    return f"CREATE TABLE IF NOT EXISTS {ident(entity.table)} ({', '.join(columns)})"


def add_column_sql(entity: Entity, field: Field) -> str:
    """ALTER TABLE adding one spec column an older table lacks."""
    return (f"ALTER TABLE {ident(entity.table)} "
            f"ADD COLUMN {_column_ddl(field, for_alter=True)}")


def index_sql(entity: Entity) -> list[str]:
    statements = []
    for field in entity.fields:
        if field.indexed and not field.unique:
            index_name = f"idx_{entity.table}_{field.name}"
            # Index names are built only from declared table/field names.
            statements.append(
                f'CREATE INDEX IF NOT EXISTS "{index_name}" '
                f"ON {ident(entity.table)} ({ident(field.name)})"
            )
    return statements


SYSTEM_DDL = (
    """CREATE TABLE IF NOT EXISTS schema_meta (
        key TEXT PRIMARY KEY, value TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS audit_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        recorded_at TEXT NOT NULL,
        actor TEXT NOT NULL,
        action TEXT NOT NULL,
        entity TEXT NOT NULL,
        entity_id INTEGER,
        before_json TEXT,
        after_json TEXT)""",
    "CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_log (entity, entity_id)",
    "CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit_log (actor, recorded_at)",
)
