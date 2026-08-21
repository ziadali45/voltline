"""Spec-driven validation: loud refusals, never silent correction."""

from __future__ import annotations

import pytest

from voltline.errors import (
    HiddenFieldError,
    ProtectedFieldError,
    UnknownFieldError,
    ValidationError,
)
from voltline.spec import Field
from voltline.specs import get_entity
from voltline.validation import validate_record, validate_value

SITE = get_entity("site")
CUSTOMER = get_entity("customer")
SESSION = get_entity("session")
API_KEY = get_entity("api_key")


def test_create_fills_defaults_and_nulls() -> None:
    cleaned = validate_record(SITE, {"name": "Yard", "code": "Y1", "grid_capacity_kw": 100})
    assert cleaned["status"] == "planned"
    assert cleaned["timezone"] == "UTC"
    assert cleaned["address"] is None


def test_missing_required_named() -> None:
    with pytest.raises(ValidationError, match=r"site\.name is required"):
        validate_record(SITE, {"code": "Y1", "grid_capacity_kw": 100})


def test_unknown_field_refused() -> None:
    with pytest.raises(UnknownFieldError):
        validate_record(SITE, {"name": "Y", "code": "Y1", "grid_capacity_kw": 1,
                               "colour": "red"})


def test_protected_field_refused_without_domain() -> None:
    with pytest.raises(ProtectedFieldError):
        validate_record(CUSTOMER, {"name": "A", "email": "a@b.co", "balance_cents": 5})
    cleaned = validate_record(
        CUSTOMER, {"name": "A", "email": "a@b.co", "balance_cents": 5},
        allow_protected=True,
    )
    assert cleaned["balance_cents"] == 5


def test_hidden_field_always_refused() -> None:
    with pytest.raises(HiddenFieldError):
        validate_record(API_KEY, {"label": "k", "key_hash": "abc"}, allow_protected=True)


def test_partial_update_skips_required() -> None:
    assert validate_record(SITE, {"city": "Porto"}, partial=True) == {"city": "Porto"}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        (Field("n", "int"), True),          # bool is not an int here
        (Field("n", "int"), 1.5),
        (Field("n", "int"), "3"),
        (Field("n", "int", minimum=5), 4),
        (Field("n", "int", maximum=5), 6),
        (Field("s", "text", required=True), "   "),
        (Field("s", "text", max_length=3), "toolong"),
        (Field("s", "text"), 42),
        (Field("e", "enum", choices=("a", "b")), "c"),
        (Field("b", "bool"), 1),
        (Field("t", "timestamp"), "2026-01-01T10:00:00"),
        (Field("d", "date"), "01/01/2026"),
        (Field("email", "text"), "not-an-email"),
        (Field("country_code", "text"), "gb"),
        (Field("country_code", "text"), "GBR"),
        (Field("currency", "text"), "usd"),
        (Field("currency", "text"), "US"),
    ],
)
def test_validate_value_refuses(field: Field, value: object) -> None:
    with pytest.raises(ValidationError):
        validate_value(field, value)


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        (Field("n", "int"), 3, 3),
        (Field("s", "text"), "  padded  ", "padded"),
        (Field("b", "bool"), False, False),
        (Field("t", "timestamp"), "2026-01-01T12:00:00+02:00", "2026-01-01T10:00:00Z"),
        (Field("d", "date"), "2026-01-01", "2026-01-01"),
        (Field("email", "text"), "ada@example.com", "ada@example.com"),
        (Field("country_code", "text"), "GB", "GB"),
        (Field("currency", "text"), "EUR", "EUR"),
        (Field("n", "int"), None, None),
    ],
)
def test_validate_value_accepts(field: Field, value: object, expected: object) -> None:
    assert validate_value(field, value) == expected


def test_required_none_refused() -> None:
    with pytest.raises(ValidationError):
        validate_value(Field("n", "int", required=True), None)


def test_session_protected_amounts() -> None:
    for name in ("amount_cents", "energy_mwh", "start_meter_mwh", "tax_cents"):
        with pytest.raises(ProtectedFieldError):
            validate_record(SESSION, {name: 1}, partial=True)
