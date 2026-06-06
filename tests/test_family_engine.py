"""Family engine: parent load, atomic event+update, report shape."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR, DECEMBER
from voltline.domain.family import create_child, family_report, tally_grouped
from voltline.errors import NotFoundError, ValidationError
from voltline.store import Record, rid

Net = dict[str, Record]


def _door(conn: sqlite3.Connection, network: Net, entrance: str = "North") -> Record:
    return create_child(conn, ACTOR, "automatic_door", "site", rid(network["site"]), "site_id",
                        entrance=entrance, kind="sliding", status="working",
                        next_service_on="2026-12-10")


def _service(conn: sqlite3.Connection, door: Record, result: str, day: date,
             updates: dict[str, object] | None = None) -> Record:
    return create_child(conn, ACTOR, "door_service", "automatic_door", rid(door),
                        "automatic_door_id", updates, result=result, engineer="Ana",
                        serviced_on=day.isoformat())


def _report(conn: sqlite3.Connection, **extra: object) -> Record:
    return family_report(conn, *DECEMBER, "automatic_door", "door_service",
                         child_group="result", child_date="serviced_on", count_key="door_count",
                         good_status="working", permille_key="working_permille",
                         child_count_key="service_count", **extra)  # type: ignore[arg-type]


def _door_row(conn: sqlite3.Connection, door: Record) -> sqlite3.Row:
    return conn.execute("SELECT status, next_service_on FROM automatic_doors WHERE id = ?",
                        (rid(door),)).fetchone()


def test_child_parent_comes_from_loaded_record(conn: sqlite3.Connection, network: Net) -> None:
    door = _door(conn, network)
    assert door["site_id"] == rid(network["site"])
    assert door["entrance"] == "North"


def test_missing_parent_refused(conn: sqlite3.Connection, network: Net) -> None:
    with pytest.raises(NotFoundError):
        create_child(conn, ACTOR, "automatic_door", "site", 999_999, "site_id",
                     entrance="Nowhere", kind="swing", status="working",
                     next_service_on="2026-12-10")


def test_event_and_parent_update_together(conn: sqlite3.Connection, network: Net) -> None:
    door = _door(conn, network, entrance="East")
    service = _service(conn, door, "failed", date(2026, 12, 10),
                       {"status": "fault", "next_service_on": "2027-06-10"})
    assert service["automatic_door_id"] == rid(door)
    row = _door_row(conn, door)
    assert (row["status"], row["next_service_on"]) == ("fault", "2027-06-10")


def test_failed_child_leaves_parent_untouched(conn: sqlite3.Connection, network: Net) -> None:
    door = _door(conn, network, entrance="West")
    with pytest.raises(ValidationError):
        _service(conn, door, "not_a_result", date(2026, 12, 10), {"status": "fault"})
    assert _door_row(conn, door)["status"] == "working"


def test_report_empty_estate_reads_zero(conn: sqlite3.Connection) -> None:
    assert _report(conn) == {"period": ["2026-12-01", "2026-12-31"], "door_count": 0,
                             "working_permille": 0, "service_count": 0}


def test_report_counts_period_children_only(conn: sqlite3.Connection, network: Net) -> None:
    door = _door(conn, network, entrance="South")
    _service(conn, door, "pass", date(2026, 12, 3))
    _service(conn, door, "failed", date(2026, 12, 10))
    _service(conn, door, "failed", date(2026, 11, 10))
    report = _report(conn, child_share=("fail_count", "failed"))
    assert (report["door_count"], report["working_permille"]) == (1, 1000)
    assert (report["service_count"], report["fail_count"]) == (2, 1)


def test_tally_grouped_accumulates(conn: sqlite3.Connection, network: Net) -> None:
    _door(conn, network, entrance="Depot")
    rows = conn.execute("SELECT status, kind, COUNT(*) AS n FROM automatic_doors"
                        " GROUP BY status, kind").fetchall()
    assert tally_grouped(rows, "status") == {"working": 1}
    assert tally_grouped(rows, "kind") == {"sliding": 1}
    assert tally_grouped([], "status") == {}
