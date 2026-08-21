"""Registry integrity, DDL derivation and the identifier barrier."""

from __future__ import annotations

import sqlite3

import pytest

from voltline.errors import ValidationError
from voltline.schema import create_table_sql, ident, index_sql
from voltline.spec import Entity, Field
from voltline.specs import BY_NAME, ENTITIES, get_entity


def test_registry_entities_have_unique_tables() -> None:
    assert len({e.name for e in ENTITIES}) == len(ENTITIES)
    assert len({e.table for e in ENTITIES}) == len(ENTITIES)
    assert get_entity("charge-point").name == "charge_point"
    assert get_entity("session").table == "sessions"
    with pytest.raises(KeyError):
        get_entity("spaceship")


def test_every_reference_targets_a_known_entity() -> None:
    for entity in ENTITIES:
        for field in entity.references():
            assert field.ref in BY_NAME, f"{entity.name}.{field.name}"


def test_hidden_fields_are_protected() -> None:
    hidden = [
        (e.name, f.name) for e in ENTITIES for f in e.fields if f.hidden
    ]
    assert hidden == [("api_key", "key_hash")]
    with pytest.raises(ValueError, match="hidden"):
        Field("secret", "text", hidden=True)


def test_field_declaration_guards() -> None:
    with pytest.raises(ValueError, match="kind"):
        Field("x", "blob")
    with pytest.raises(ValueError, match="choices"):
        Field("x", "enum")
    with pytest.raises(ValueError, match="target"):
        Field("x", "ref")


@pytest.mark.parametrize(
    "name", ["sites", "sessions", "connector_id", "audit_log", "created_at"]
)
def test_ident_allows_declared(name: str) -> None:
    assert ident(name) == f'"{name}"'


@pytest.mark.parametrize(
    "name",
    ["sites; DROP TABLE sites", "password", "sqlite_master", "", "site name",
     "sites--", "1=1"],
)
def test_ident_refuses_undeclared(name: str) -> None:
    with pytest.raises(ValidationError):
        ident(name)


def test_ddl_carries_foreign_keys_and_checks(conn: sqlite3.Connection) -> None:
    sql = create_table_sql(get_entity("connector"))
    assert 'REFERENCES "charge_points"("id")' in sql
    assert "CHECK" in sql and "'ccs'" in sql
    assert 'UNIQUE ("charge_point_id", "label")' in sql


def test_indexes_for_indexed_fields() -> None:
    statements = index_sql(get_entity("session"))
    assert any("idx_sessions_status" in s for s in statements)
    assert any("idx_sessions_connector_id" in s for s in statements)


def test_database_enforces_foreign_keys(conn: sqlite3.Connection) -> None:
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO connectors (charge_point_id, label, standard,"
            " max_power_kw, status, created_at, updated_at)"
            " VALUES (999, 'A', 'ccs', 50, 'available', 't', 't')"
        )


def test_database_enforces_enum_and_range_checks(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO sites (name, code, grid_capacity_kw, status,"
        " created_at, updated_at) VALUES ('Y', 'Y1', 100, 'active', 't', 't')"
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO sites (name, code, grid_capacity_kw, status,"
            " created_at, updated_at) VALUES ('Z', 'Z1', 0, 'active', 't', 't')"
        )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO sites (name, code, grid_capacity_kw, status,"
            " created_at, updated_at) VALUES ('Z', 'Z1', 10, 'bogus', 't', 't')"
        )


def test_entity_views() -> None:
    session = get_entity("session")
    writable = {f.name for f in session.writable_fields()}
    assert "amount_cents" not in writable
    assert "connector_id" in writable
    assert session.domain_writes_only is True
    assert get_entity("site").domain_writes_only is False
    assert isinstance(session, Entity)


def test_sql_literal_barrier() -> None:
    from voltline.schema import sql_literal

    assert sql_literal("plain") == "'plain'"
    assert sql_literal("o'clock") == "'o''clock'"
    with pytest.raises(ValidationError) as excinfo:
        sql_literal("bad\nliteral")
    assert excinfo.value.code == "bad_literal"
