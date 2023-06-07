"""Registry guards and shared domain helper edge behaviour."""

from __future__ import annotations

import pytest

import voltline.specs as specs_module
from voltline.domain.common import as_opt_int, as_opt_str, transition
from voltline.errors import StateError
from voltline.spec import Entity, Field

_BASE_ENTITIES = specs_module.ENTITIES


def _with_extra(monkeypatch: pytest.MonkeyPatch, extra: Entity) -> None:
    entities = (*_BASE_ENTITIES, extra)
    monkeypatch.setattr(specs_module, "ENTITIES", entities)
    monkeypatch.setattr(
        specs_module, "BY_NAME", {e.name: e for e in entities})
    monkeypatch.setattr(
        specs_module, "BY_TABLE", {e.table: e for e in entities})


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
        name="badref", table="badrefs", description="x",
        fields=(Field("x_id", "ref", ref="nowhere"),),
    )
    _with_extra(monkeypatch, bad_ref)
    with pytest.raises(RuntimeError, match="unknown ref"):
        specs_module._check_registry()
    bad_unique = Entity(
        name="baduniq", table="baduniqs", description="x",
        fields=(Field("name", "text"),), unique_together=(("missing",),),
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
    transition("open", ("open",), "closed", "fault", 1)
    with pytest.raises(StateError):
        transition("closed", ("open",), "closed", "fault", 1)
