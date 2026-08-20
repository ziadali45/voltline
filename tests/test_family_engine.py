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
    return create_child(
        conn,
        ACTOR,
        "automatic_door",
        "site",
        rid(network["site"]),
        "site_id",
        entrance=entrance,
        kind="sliding",
        status="working",
        next_service_on="2026-12-10",
    )


def _service(
    conn: sqlite3.Connection,
    door: Record,
    result: str,
    day: date,
    updates: dict[str, object] | None = None,
) -> Record:
    return create_child(
        conn,
        ACTOR,
        "door_service",
        "automatic_door",
        rid(door),
        "automatic_door_id",
        updates,
        result=result,
        engineer="Ana",
        serviced_on=day.isoformat(),
    )


def _report(conn: sqlite3.Connection, **extra: object) -> Record:
    return family_report(
        conn,
        *DECEMBER,
        "automatic_door",
        "door_service",
        child_group="result",
        child_date="serviced_on",
        count_key="door_count",
        good_status="working",
        permille_key="working_permille",
        child_count_key="service_count",
        **extra,
    )  # type: ignore[arg-type]


def _door_row(conn: sqlite3.Connection, door: Record) -> sqlite3.Row:
    return conn.execute(
        "SELECT status, next_service_on FROM automatic_doors WHERE id = ?", (rid(door),)
    ).fetchone()


def test_child_parent_comes_from_loaded_record(conn: sqlite3.Connection, network: Net) -> None:
    door = _door(conn, network)
    assert door["site_id"] == rid(network["site"])
    assert door["entrance"] == "North"


def test_missing_parent_refused(conn: sqlite3.Connection, network: Net) -> None:
    with pytest.raises(NotFoundError):
        create_child(
            conn,
            ACTOR,
            "automatic_door",
            "site",
            999_999,
            "site_id",
            entrance="Nowhere",
            kind="swing",
            status="working",
            next_service_on="2026-12-10",
        )


def test_event_and_parent_update_together(conn: sqlite3.Connection, network: Net) -> None:
    door = _door(conn, network, entrance="East")
    service = _service(
        conn,
        door,
        "failed",
        date(2026, 12, 10),
        {"status": "fault", "next_service_on": "2027-06-10"},
    )
    assert service["automatic_door_id"] == rid(door)
    row = _door_row(conn, door)
    assert (row["status"], row["next_service_on"]) == ("fault", "2027-06-10")


def test_failed_child_leaves_parent_untouched(conn: sqlite3.Connection, network: Net) -> None:
    door = _door(conn, network, entrance="West")
    with pytest.raises(ValidationError):
        _service(conn, door, "not_a_result", date(2026, 12, 10), {"status": "fault"})
    assert _door_row(conn, door)["status"] == "working"


def test_report_empty_estate_reads_zero(conn: sqlite3.Connection) -> None:
    assert _report(conn) == {
        "period": ["2026-12-01", "2026-12-31"],
        "door_count": 0,
        "working_permille": 0,
        "service_count": 0,
    }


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
    rows = conn.execute(
        "SELECT status, kind, COUNT(*) AS n FROM automatic_doors GROUP BY status, kind"
    ).fetchall()
    assert tally_grouped(rows, "status") == {"working": 1}
    assert tally_grouped(rows, "kind") == {"sliding": 1}
    assert tally_grouped([], "status") == {}


def test_status_guards_keep_family_wording_and_code(conn: sqlite3.Connection, network: Net) -> None:
    from voltline.domain.family import (
        guard_status,
        load_in_status,
        load_not_status,
        move_record,
        refuse_status,
        refuse_when,
        require_row,
    )
    from voltline.errors import StateError

    door = _door(conn, network, entrance="Guarded")
    assert (
        guard_status(door, ("working", "fault"), "door is {status}", code="door_not_working")
        == "working"
    )
    with pytest.raises(StateError) as refused:
        refuse_status(door, ("working",), "door {id} already {status}", code="door_already_working")
    assert refused.value.code == "door_already_working"
    moved = move_record(
        conn,
        "automatic_door",
        rid(door),
        ACTOR,
        ("working",),
        "locked_open",
        "door is {status}",
        code="door_not_working",
    )
    assert moved["status"] == "locked_open"
    with pytest.raises(StateError) as again:
        move_record(
            conn,
            "automatic_door",
            rid(door),
            ACTOR,
            ("working",),
            "fault",
            "door is {status}",
            code="door_not_working",
        )
    assert again.value.code == "door_not_working"
    loaded = load_in_status(
        conn,
        "automatic_door",
        rid(door),
        ("locked_open",),
        "door is {status}",
        code="door_not_locked",
    )
    assert loaded["entrance"] == "Guarded"
    with pytest.raises(StateError) as closed:
        load_not_status(
            conn,
            "automatic_door",
            rid(door),
            ("locked_open",),
            "door is {status}",
            code="door_locked",
        )
    assert closed.value.code == "door_locked"
    refuse_when(False, "never raised", code="never")
    with pytest.raises(StateError) as when:
        refuse_when(True, "budget ceiling hit", code="ceiling_hit")
    assert when.value.code == "ceiling_hit"
    assert require_row(door, "door missing", code="door_missing") is door
    with pytest.raises(StateError) as missing:
        require_row(None, "door missing", code="door_missing")
    assert missing.value.code == "door_missing"


def test_child_queries_and_due_listing(conn: sqlite3.Connection, network: Net) -> None:
    from voltline.domain.family import due_listing
    from voltline.queries import child_rows, column_total, count_rows, find_row

    door = _door(conn, network, entrance="Listed")
    _service(conn, door, "failed", date(2026, 12, 10))
    _service(conn, door, "pass", date(2026, 12, 11))
    services = child_rows(
        conn, "door_service", {"automatic_door_id": rid(door)}, order_by="serviced_on"
    )
    assert [row["result"] for row in services] == ["failed", "pass"]
    found = find_row(conn, "door_service", result="failed")
    assert found is not None and found["engineer"] == "Ana"
    assert find_row(conn, "door_service", result="adjusted") is None
    assert count_rows(conn, "door_service", automatic_door_id=rid(door)) == 2
    assert column_total(conn, "bollard_strike", "repair_cost_cents") == 0
    listing = due_listing(
        conn,
        date(2026, 12, 1),
        14,
        "automatic_door",
        statuses=("working",),
        date_field="next_service_on",
        count_key="door_count",
        rows_key="doors",
        extra_counts=(("sliding_count", "kind", "sliding"),),
    )
    assert listing["door_count"] == 1
    assert listing["sliding_count"] == 1
    assert listing["today"] == "2026-12-01"
    doors = listing["doors"]
    assert isinstance(doors, list) and doors[0]["entrance"] == "Listed"


def test_shared_value_guards() -> None:
    from voltline.domain.common import (
        require_non_negative,
        require_score,
        require_window,
    )
    from voltline.errors import ValidationError as Refused

    assert require_non_negative(0, "budget negative", code="bad_budget") == 0
    assert require_score(100, "score range", code="bad_score") == 100
    require_window(date(2026, 12, 1), date(2026, 12, 1), "window", code="bad_window")
    for call in (
        lambda: require_non_negative(-1, "budget negative", code="bad_budget"),
        lambda: require_score(101, "score range", code="bad_score"),
        lambda: require_window(date(2026, 12, 2), date(2026, 12, 1), "window", code="bad_window"),
        lambda: require_window(
            date(2026, 12, 1), date(2026, 12, 1), "window", code="bad_window", strict=True
        ),
    ):
        with pytest.raises(Refused):
            call()


def test_period_trend_compares_equal_windows(conn: sqlite3.Connection, network: Net) -> None:
    from voltline.domain.family import period_trend

    door = _door(conn, network)
    _service(conn, door, "pass", date(2026, 11, 15))
    _service(conn, door, "failed", date(2026, 12, 10))
    _service(conn, door, "pass", date(2026, 12, 20))

    def report(c: sqlite3.Connection, start: date, end: date) -> Record:
        return family_report(
            c,
            start,
            end,
            "automatic_door",
            "door_service",
            child_group="result",
            child_date="serviced_on",
            count_key="door_count",
            good_status="working",
            permille_key="working_permille",
            child_count_key="service_count",
        )

    trend = period_trend(conn, *DECEMBER, report)
    assert trend["period"] == ["2026-12-01", "2026-12-31"]
    assert trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert trend["period_days"] == 31
    assert trend["service_count_current"] == 2
    assert trend["service_count_previous"] == 1
    assert trend["service_count_delta"] == 1
    assert trend["door_count_delta"] == 0
    assert trend["metrics_up"] >= 1
    assert trend["metrics_flat"] >= 1


def test_period_trend_nested_tally_and_refusal(conn: sqlite3.Connection) -> None:
    from voltline.domain.family import period_trend

    def report(c: sqlite3.Connection, start: date, end: date) -> Record:
        december = start.month == 12
        return {
            "period": [start.isoformat(), end.isoformat()],
            "by_status": {"open": 3 if december else 1, "closed": 0 if december else 2},
            "flag": december,
            "label": "x",
        }

    trend = period_trend(conn, *DECEMBER, report)
    assert trend["by_status_open_delta"] == 2
    assert trend["by_status_closed_delta"] == -2
    assert "flag_delta" not in trend
    assert trend["metrics_up"] == 0
    with pytest.raises(ValidationError) as refusal:
        period_trend(conn, date(2026, 12, 31), date(2026, 12, 1), report)
    assert refusal.value.code == "bad_period"
