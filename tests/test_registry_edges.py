"""Registry guards and shared domain helper edge behaviour."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

import voltline.specs as specs_module
from conftest import DECEMBER
from voltline.domain.common import (
    as_opt_int,
    as_opt_str,
    band_report,
    band_rows,
    hour_rows,
    label_report,
    label_rows,
    weekday_rows,
)
from voltline.errors import StateError
from voltline.spec import Entity, Field

_BASE_ENTITIES = specs_module.ENTITIES


def _with_extra(monkeypatch: pytest.MonkeyPatch, extra: Entity) -> None:
    entities = (*_BASE_ENTITIES, extra)
    monkeypatch.setattr(specs_module, "ENTITIES", entities)
    monkeypatch.setattr(specs_module, "BY_NAME", {e.name: e for e in entities})
    monkeypatch.setattr(specs_module, "BY_TABLE", {e.table: e for e in entities})


def test_registry_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    duplicate = Entity(name="site", table="sites2", description="x", fields=())
    _with_extra(monkeypatch, duplicate)
    with pytest.raises(RuntimeError, match="duplicate entity"):
        specs_module._check_registry()
    dupe_table = Entity(name="other", table="sites", description="x", fields=())
    _with_extra(monkeypatch, dupe_table)
    with pytest.raises(RuntimeError, match="duplicate table"):
        specs_module._check_registry()


def test_registry_bad_ref_and_unique(monkeypatch: pytest.MonkeyPatch) -> None:
    bad_ref = Entity(
        name="badref",
        table="badrefs",
        description="x",
        fields=(Field("x_id", "ref", ref="nowhere"),),
    )
    _with_extra(monkeypatch, bad_ref)
    with pytest.raises(RuntimeError, match="unknown ref"):
        specs_module._check_registry()
    bad_unique = Entity(
        name="baduniq",
        table="baduniqs",
        description="x",
        fields=(Field("name", "text"),),
        unique_together=(("missing",),),
    )
    _with_extra(monkeypatch, bad_unique)
    with pytest.raises(RuntimeError, match="unique_together"):
        specs_module._check_registry()


def test_common_helpers() -> None:
    record = {"id": 1, "a": 5, "b": None, "c": "text", "d": None}
    assert as_opt_int(record, "a") == 5
    assert as_opt_int(record, "b") is None
    assert as_opt_str(record, "c") == "text"
    assert as_opt_str(record, "d") is None


def _rows(*records: tuple[object, ...]) -> list[sqlite3.Row]:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE t (band TEXT, weekday INTEGER, hour INTEGER, sessions INTEGER, label TEXT)"
    )
    conn.executemany("INSERT INTO t VALUES (?, ?, ?, ?, ?)", records)
    return conn.execute("SELECT * FROM t").fetchall()


def test_seeded_band_weekday_hour_rows() -> None:
    source = _rows(("brief", 1, 10, 3, "x"), ("none", 0, 10, 2, "y"))
    bands = band_rows(source, key="band", labels=("none", "brief", "blocking"), ints=("sessions",))
    assert bands == [
        {"band": "none", "sessions": 2},
        {"band": "brief", "sessions": 3},
        {"band": "blocking", "sessions": 0},
    ]
    weekdays = weekday_rows(source, ints=("sessions",))
    assert [row["weekday"] for row in weekdays] == [
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
    ]
    assert weekdays[0]["sessions"] == 3
    assert weekdays[6]["sessions"] == 2
    assert weekdays[1]["sessions"] == 0
    hours = hour_rows(_rows((None, None, 10, 3, "x")), key="hour", ints=("sessions",))
    assert len(hours) == 24
    assert hours[10] == {"hour": 10, "sessions": 3}
    assert hours[0] == {"hour": 0, "sessions": 0}
    stamped = band_rows(
        source,
        key="band",
        labels=("none", "brief", "blocking"),
        ints=("sessions",),
        texts=("label",),
    )
    assert stamped == [
        {"band": "none", "sessions": 2, "label": "y"},
        {"band": "brief", "sessions": 3, "label": "x"},
        {"band": "blocking", "sessions": 0, "label": None},
    ]
    labels = label_rows(source, ints=("sessions",), strs=("label",))
    assert labels == [{"sessions": 3, "label": "x"}, {"sessions": 2, "label": "y"}]


def test_seeded_rows_refuse_undeclared_and_duplicate_labels() -> None:
    with pytest.raises(StateError, match="not a declared"):
        band_rows(
            _rows(("mystery", 1, 1, 1, "x")), key="band", labels=("none",), ints=("sessions",)
        )
    with pytest.raises(StateError, match="two rows"):
        hour_rows(
            _rows((None, None, 10, 1, "x"), (None, None, 10, 2, "y")),
            key="hour",
            ints=("sessions",),
        )
    with pytest.raises(StateError, match="not a declared"):
        weekday_rows(_rows((None, 7, None, 1, "x")), ints=("sessions",))


def test_band_and_label_report_runner(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE slices (band TEXT, hits INTEGER, misses INTEGER)")
    conn.executemany("INSERT INTO slices VALUES (?, ?, ?)", [("low", 3, 1), ("high", 1, 3)])
    report = band_report(
        conn,
        "SELECT band, hits, misses FROM slices",
        rows_key="bands",
        key="band",
        labels=("low", "mid", "high"),
        ints=("hits", "misses"),
        derived=(
            ("hit_share_permille", "share", "hits", "hits"),
            ("hit_permille", "permille", "hits", "misses"),
            ("hits_per_miss_milli", "avg_milli", "hits", "misses"),
            ("hits_per_miss", "avg", "hits", "misses"),
            ("net", "diff", "hits", "misses"),
        ),
        totals=("hits", "misses"),
        period=DECEMBER,
    )
    by_band = {row["band"]: row for row in report["bands"]}
    assert report["period"] == ["2026-12-01", "2026-12-31"]
    assert report["hits"] == 4 and report["misses"] == 4
    assert by_band["low"]["hit_share_permille"] == 750
    assert by_band["low"]["hits_per_miss_milli"] == 3000
    assert by_band["low"]["net"] == 2
    assert by_band["mid"]["hits"] == 0
    assert by_band["mid"]["hit_share_permille"] == 0
    assert by_band["mid"]["hits_per_miss_milli"] == 0
    labelled = label_report(
        conn,
        "SELECT band, hits FROM slices ORDER BY band",
        rows_key="bands",
        ints=("hits",),
        strs=("band",),
        totals=("hits",),
        today=date(2026, 12, 20),
    )
    assert labelled["today"] == "2026-12-20"
    assert labelled["hits"] == 4
    with pytest.raises(StateError) as excinfo:
        band_report(
            conn,
            "SELECT band, hits FROM slices WHERE band = 'low'",
            rows_key="bands",
            key="band",
            labels=("low",),
            ints=("hits",),
            derived=(("bogus", "median", "hits", "hits"),),
        )
    assert excinfo.value.code == "unknown_derived_kind"
