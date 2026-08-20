"""Store: audited CRUD, paging, search escaping, references, actors."""

from __future__ import annotations

import json
import sqlite3

import pytest

from conftest import ACTOR, make
from voltline.errors import (
    ConflictError,
    MissingActorError,
    NotFoundError,
    ReferenceError_,
)
from voltline.queries import counts_by_entity, escape_like, list_audit, list_records
from voltline.specs import ENTITIES, get_entity
from voltline.store import (
    bulk_update,
    create_record,
    delete_record,
    get_record,
    require_actor,
    rid,
    update_record,
)

SITE = get_entity("site")


def test_create_show_roundtrip_hides_nothing_visible(conn: sqlite3.Connection) -> None:
    site = make(conn, "site", name="Harbour", code="HAR")
    fetched = get_record(conn, SITE, rid(site))
    assert fetched["name"] == "Harbour"
    assert fetched["created_at"] and fetched["updated_at"]
    with pytest.raises(NotFoundError):
        get_record(conn, SITE, 9999)


def test_actor_required_for_mutations(conn: sqlite3.Connection) -> None:
    with pytest.raises(MissingActorError):
        create_record(conn, SITE, {"name": "X", "code": "X1", "grid_capacity_kw": 1}, actor="  ")
    with pytest.raises(MissingActorError):
        require_actor(None)
    assert require_actor(" ops ") == "ops"


def test_unique_conflict_is_typed(conn: sqlite3.Connection) -> None:
    make(conn, "site", code="DUP")
    with pytest.raises(ConflictError):
        make(conn, "site", code="DUP")


def test_reference_must_exist(conn: sqlite3.Connection) -> None:
    with pytest.raises(ReferenceError_):
        make(conn, "charge_point", site_id=4242)


def test_update_and_delete_with_audit(conn: sqlite3.Connection) -> None:
    site = make(conn, "site", code="AUD")
    site_id = rid(site)
    updated = update_record(conn, SITE, site_id, {"city": "Porto"}, actor=ACTOR)
    assert updated["city"] == "Porto"
    with pytest.raises(ConflictError):
        update_record(conn, SITE, site_id, {}, actor=ACTOR)
    deleted = delete_record(conn, SITE, site_id, actor=ACTOR)
    assert deleted["code"] == "AUD"
    entries = list_audit(conn, entity="site")
    actions = [entry["action"] for entry in entries]
    assert actions == ["delete", "update", "create"]
    assert all(entry["actor"] == ACTOR for entry in entries)
    update_entry = entries[1]
    assert update_entry["before"]["city"] is None  # type: ignore[index]
    assert update_entry["after"]["city"] == "Porto"  # type: ignore[index]


def test_delete_referenced_record_refused(conn: sqlite3.Connection) -> None:
    site = make(conn, "site")
    make(conn, "charge_point", site_id=site["id"])
    with pytest.raises(ConflictError) as excinfo:
        delete_record(conn, SITE, rid(site), actor=ACTOR)
    assert excinfo.value.code == "still_referenced"


def test_list_filters_search_and_paging(conn: sqlite3.Connection) -> None:
    for index in range(5):
        make(
            conn,
            "site",
            name=f"Yard {index}",
            code=f"Y{index}",
            city="Porto" if index % 2 else "Lisbon",
        )
    rows, total = list_records(conn, SITE, filters={"city": "Porto"})
    assert total == 2 and len(rows) == 2
    rows, total = list_records(conn, SITE, search="Yard 3")
    assert total == 1 and rows[0]["code"] == "Y3"
    page1, total = list_records(conn, SITE, limit=2, offset=0)
    page2, _ = list_records(conn, SITE, limit=2, offset=2)
    page3, _ = list_records(conn, SITE, limit=2, offset=4)
    assert total == 5
    codes = [row["code"] for row in page1 + page2 + page3]
    assert codes == ["Y0", "Y1", "Y2", "Y3", "Y4"]


def test_list_rejects_bad_paging_and_filters(conn: sqlite3.Connection) -> None:
    with pytest.raises(ConflictError):
        list_records(conn, SITE, limit=0)
    with pytest.raises(ConflictError):
        list_records(conn, SITE, offset=-1)
    with pytest.raises(ConflictError):
        list_records(conn, SITE, filters={"nonsense": 1})


def test_search_escapes_like_wildcards(conn: sqlite3.Connection) -> None:
    make(conn, "site", name="100%_real", code="PCT")
    make(conn, "site", name="1000 real", code="NUM")
    rows, total = list_records(conn, SITE, search="100%_")
    assert total == 1 and rows[0]["code"] == "PCT"
    assert escape_like("a%b_c\\d") == "a\\%b\\_c\\\\d"


def test_counts_by_entity(conn: sqlite3.Connection) -> None:
    make(conn, "site")
    make(conn, "customer")
    counts = counts_by_entity(conn)
    assert counts["site"] == 1
    assert counts["customer"] == 1
    assert counts["session"] == 0
    assert len(counts) == len(ENTITIES)


def test_audit_actor_filter(conn: sqlite3.Connection) -> None:
    make(conn, "site")
    create_record(
        conn, SITE, {"name": "Other", "code": "OTH", "grid_capacity_kw": 5}, actor="someone-else"
    )
    entries = list_audit(conn, actor="someone-else")
    assert len(entries) == 1
    assert entries[0]["after"]["code"] == "OTH"  # type: ignore[index]


def test_bulk_update_is_set_based(conn: sqlite3.Connection) -> None:
    sites = [make(conn, "site") for _ in range(12)]
    statements: list[str] = []
    conn.set_trace_callback(statements.append)
    try:
        moved = bulk_update(
            conn, SITE, [rid(site) for site in sites], {"status": "active"}, actor=ACTOR
        )
    finally:
        conn.set_trace_callback(None)
    assert moved == [rid(site) for site in sites]
    updates = [sql for sql in statements if sql.lstrip().upper().startswith("UPDATE")]
    assert len(updates) == 1
    audits = conn.execute(
        "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'update' AND entity = 'site'"
    ).fetchone()["n"]
    assert audits == 12
    statuses = conn.execute("SELECT COUNT(*) AS n FROM sites WHERE status = 'active'").fetchone()[
        "n"
    ]
    assert statuses == 12


def test_bulk_update_audit_after_image_is_read_back(
    conn: sqlite3.Connection,
) -> None:
    site = make(conn, "site", code="ORIG")
    conn.execute(
        "CREATE TRIGGER sites_code_guard AFTER UPDATE OF status ON sites"
        " BEGIN UPDATE sites SET code = 'TRIG' WHERE id = NEW.id; END"
    )
    bulk_update(conn, SITE, [rid(site)], {"status": "active"}, actor=ACTOR)
    row = conn.execute(
        "SELECT after_json FROM audit_log WHERE entity = 'site'"
        " AND action = 'update' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    after = json.loads(row["after_json"])
    assert after["code"] == "TRIG"
    assert after["status"] == "active"
