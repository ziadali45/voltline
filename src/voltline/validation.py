"""Spec-driven input validation: one home for field rules.

Values arrive as Python objects from the CLI (already typed by argparse
where possible) or from JSON transfer files (untyped). Validation never
clamps, zeroes or skips: anything unusable raises a typed error naming
the field. Booleans are rejected where integers are expected, because
``True`` is an ``int`` in Python and a silent ``1`` in a money field is
exactly the class of bug this layer exists to stop.
"""

from __future__ import annotations

import re

from voltline.errors import (
    HiddenFieldError,
    ProtectedFieldError,
    UnknownFieldError,
    ValidationError,
)
from voltline.spec import Entity, Field
from voltline.timeutil import normalise_ts, parse_date

# Field-name pattern rules: (names, regex, message, code). The email
# rule also applies to any *_email field, handled in _validate_text.
_TEXT_PATTERNS = (
    (
        {"email"},
        re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
        "is not a valid email address",
        "bad_email",
    ),
    (
        {"country_code"},
        re.compile(r"^[A-Z]{2}$"),
        "must be a two-letter uppercase code",
        "bad_country_code",
    ),
    (
        {"currency", "settlement_currency"},
        re.compile(r"^[A-Z]{3}$"),
        "must be a three-letter uppercase code",
        "bad_currency",
    ),
)


def _fail(field: Field, message: str, code: str) -> ValidationError:
    return ValidationError(f"{field.name}: {message}", code=code)


def validate_value(field: Field, value: object) -> object:
    """Validate and normalise one value; ``None`` passes only if optional."""
    if value is None:
        if field.required:
            raise _fail(field, "is required", "missing_required")
        return None
    if field.kind in {"text", "enum"}:
        return _validate_text(field, value)
    if field.kind == "bool":
        if not isinstance(value, bool):
            raise _fail(field, "must be true or false", "bad_bool")
        return value
    if field.kind == "timestamp":
        if not isinstance(value, str):
            raise _fail(field, "must be an ISO-8601 timestamp string", "bad_timestamp")
        return normalise_ts(value, field=field.name)
    if field.kind == "date":
        if not isinstance(value, str):
            raise _fail(field, "must be an ISO date string", "bad_date")
        return parse_date(value, field=field.name).isoformat()
    return _validate_int(field, value)


def _validate_text(field: Field, value: object) -> str:
    if not isinstance(value, str):
        raise _fail(field, "must be text", "bad_text")
    text = value.strip()
    if field.required and not text:
        raise _fail(field, "must not be blank", "blank_value")
    if len(text) > field.max_length:
        raise _fail(field, f"exceeds {field.max_length} characters", "too_long")
    if field.kind == "enum" and text not in field.choices:
        allowed = ", ".join(field.choices)
        raise _fail(field, f"must be one of: {allowed}", "bad_choice")
    for names, pattern, message, code in _TEXT_PATTERNS:
        if (
            text
            and (field.name in names or (field.name.endswith("_email") and "email" in names))
            and not pattern.match(text)
        ):
            raise _fail(field, message, code)
    return text


def _validate_int(field: Field, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _fail(field, "must be an integer", "bad_integer")
    if field.minimum is not None and value < field.minimum:
        raise _fail(field, f"must be at least {field.minimum}", "below_minimum")
    if field.maximum is not None and value > field.maximum:
        raise _fail(field, f"must be at most {field.maximum}", "above_maximum")
    return value


def validate_record(
    entity: Entity,
    values: dict[str, object],
    *,
    partial: bool = False,
    allow_protected: bool = False,
    allow_hidden: bool = False,
) -> dict[str, object]:
    """Validate a create/update payload against an entity spec.

    Unknown fields, hidden fields and (unless the domain layer itself is
    writing) protected operation-owned fields are refused by name. Hidden
    fields need the separate ``allow_hidden`` flag, which only the code
    that mints the secret (API key issue) passes; ``allow_protected``
    alone never unlocks them.
    Missing required fields fail on create; defaults fill the rest.
    """
    cleaned: dict[str, object] = {}
    for name, value in values.items():
        field = entity.field(name)
        if field is None:
            raise UnknownFieldError(f"{entity.name} has no field {name!r}")
        if field.hidden and not allow_hidden:
            raise HiddenFieldError(f"{entity.name}.{name} may not be supplied")
        if field.protected and not allow_protected:
            raise ProtectedFieldError(
                f"{entity.name}.{name} is operation-owned and may not be set directly"
            )
        cleaned[name] = validate_value(field, value)
    if not partial:
        for field in entity.fields:
            if field.name in cleaned:
                continue
            if field.default is not None:
                cleaned[field.name] = field.default
            elif field.required:
                raise ValidationError(
                    f"{entity.name}.{field.name} is required", code="missing_required"
                )
            else:
                cleaned[field.name] = None
    return cleaned
