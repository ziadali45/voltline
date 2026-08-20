"""Rendering shapes and the typed-error contract."""

from __future__ import annotations

import json

import pytest

from voltline.errors import (
    ConflictError,
    MissingActorError,
    NotFoundError,
    PartialError,
    ProtectedFieldError,
    StateError,
    ValidationError,
    VoltlineError,
)
from voltline.render import render_json, render_payload, render_record, render_table


def test_render_record_scalars_and_none() -> None:
    text = render_record({"id": 1, "name": "Harbour", "city": None, "active": True})
    assert "id" in text and "Harbour" in text
    assert "-" in text
    assert "yes" in text


def test_render_record_nested() -> None:
    text = render_record(
        {
            "id": 1,
            "price": {"total_cents": 950, "tax_cents": 0},
            "allocations": [{"session_id": 1, "cap_kw": 100}],
        }
    )
    assert "total_cents: 950" in text
    assert "session_id" in text and "cap_kw" in text


def test_render_table_alignment_and_empty() -> None:
    assert render_table([]) == "(no rows)"
    text = render_table(
        [
            {"site": "A", "revenue": 950},
            {"site": "Longer name", "revenue": 5},
        ]
    )
    lines = text.splitlines()
    assert lines[0].startswith("site")
    assert set(lines[1].replace(" ", "")) == {"-"}
    assert "Longer name" in lines[3]


def test_render_payload_rows_with_summary() -> None:
    text = render_payload({"rows": [{"id": 1}], "total": 1, "limit": 100})
    assert "total" in text
    assert render_payload([{"id": 2}]).splitlines()[2].strip() == "2"
    assert render_payload("plain") == "plain"
    assert render_payload(42) == "42"


def test_render_json_sorted_and_typed() -> None:
    payload = json.loads(render_json({"b": 1, "a": [1, 2]}))
    assert payload == {"a": [1, 2], "b": 1}
    assert render_json({"x": None}) == '{\n  "x": null\n}'


@pytest.mark.parametrize(
    ("error", "code", "exit_code"),
    [
        (ValidationError("bad"), "validation_error", 2),
        (ProtectedFieldError("no"), "protected_field", 2),
        (MissingActorError("who"), "missing_actor", 2),
        (NotFoundError("gone"), "not_found", 1),
        (ConflictError("clash"), "conflict", 1),
        (StateError("state"), "invalid_state", 1),
        (PartialError("some"), "partial_failure", 1),
        (VoltlineError("base"), "voltline_error", 2),
    ],
)
def test_error_codes_and_exit_codes(error: VoltlineError, code: str, exit_code: int) -> None:
    assert error.code == code
    assert error.exit_code == exit_code
    assert error.as_dict() == {"error": code, "message": error.message}


def test_error_code_override() -> None:
    error = ConflictError("specific", code="load_cap")
    assert error.code == "load_cap"
    assert error.exit_code == 1
