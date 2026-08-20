"""Entity specification types: the one home for record shape knowledge.

Every layer derives from these declarations: SQLite DDL and foreign keys,
input validation, CLI flags, JSON transfer schema, rendering (hidden
fields are never rendered) and import rules (protected, operation-owned
fields are refused). Adding a field means editing one spec, not five
hand-synchronised lists.
"""

from __future__ import annotations

from dataclasses import dataclass

KINDS = frozenset({"text", "int", "cents", "mwh", "kw", "timestamp", "date", "enum", "bool", "ref"})

# SQLite storage type per field kind. Money/energy/power stay INTEGER so
# aggregation in SQL is exact; timestamps/dates are normalised ISO text.
SQL_TYPES = {
    "text": "TEXT",
    "int": "INTEGER",
    "cents": "INTEGER",
    "mwh": "INTEGER",
    "kw": "INTEGER",
    "timestamp": "TEXT",
    "date": "TEXT",
    "enum": "TEXT",
    "bool": "INTEGER",
    "ref": "INTEGER",
}


@dataclass(frozen=True)
class Field:
    name: str
    kind: str
    required: bool = False
    default: object = None
    choices: tuple[str, ...] = ()
    minimum: int | None = None
    maximum: int | None = None
    hidden: bool = False
    protected: bool = False
    unique: bool = False
    ref: str | None = None
    indexed: bool = False
    max_length: int = 500

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown field kind {self.kind!r} for {self.name}")
        if self.kind == "enum" and not self.choices:
            raise ValueError(f"enum field {self.name} needs choices")
        if self.kind == "ref" and not self.ref:
            raise ValueError(f"ref field {self.name} needs a target entity")
        if self.hidden and not self.protected:
            raise ValueError(f"hidden field {self.name} must also be protected")


@dataclass(frozen=True)
class Entity:
    name: str
    table: str
    description: str
    fields: tuple[Field, ...]
    unique_together: tuple[tuple[str, ...], ...] = ()
    # Records that operations own end-to-end (sessions, settlements...)
    # still expose generic reads, but generic writes go through domain
    # commands so state machines cannot be bypassed.
    domain_writes_only: bool = False

    @property
    def cli_name(self) -> str:
        return self.name.replace("_", "-")

    def field(self, name: str) -> Field | None:
        for candidate in self.fields:
            if candidate.name == name:
                return candidate
        return None

    def visible_fields(self) -> tuple[Field, ...]:
        return tuple(f for f in self.fields if not f.hidden)

    def writable_fields(self) -> tuple[Field, ...]:
        return tuple(f for f in self.fields if not f.protected and not f.hidden)

    def protected_fields(self) -> tuple[Field, ...]:
        return tuple(f for f in self.fields if f.protected)

    def references(self) -> tuple[Field, ...]:
        return tuple(f for f in self.fields if f.kind == "ref")


def text(name: str, **kw: object) -> Field:
    return Field(name, "text", **kw)  # type: ignore[arg-type]


def integer(name: str, **kw: object) -> Field:
    return Field(name, "int", **kw)  # type: ignore[arg-type]


def cents(name: str, **kw: object) -> Field:
    return Field(name, "cents", **kw)  # type: ignore[arg-type]


def enum(name: str, choices: tuple[str, ...], **kw: object) -> Field:
    return Field(name, "enum", choices=choices, **kw)  # type: ignore[arg-type]


def ref(name: str, target: str, **kw: object) -> Field:
    return Field(name, "ref", ref=target, indexed=True, **kw)  # type: ignore[arg-type]


def ref_to(target: str, *, required: bool = True) -> Field:
    """The conventional ``<target>_id`` reference field."""
    return ref(f"{target}_id", target, required=required)


def stamp(name: str, **kw: object) -> Field:
    return Field(name, "timestamp", **kw)  # type: ignore[arg-type]


def day(name: str, **kw: object) -> Field:
    return Field(name, "date", **kw)  # type: ignore[arg-type]


def kw(name: str, **kw: object) -> Field:
    return Field(name, "kw", **kw)  # type: ignore[arg-type]


def mwh(name: str, **kw: object) -> Field:
    return Field(name, "mwh", **kw)  # type: ignore[arg-type]


def boolean(name: str, **kw: object) -> Field:
    return Field(name, "bool", **kw)  # type: ignore[arg-type]


def status(choices: tuple[str, ...], default: str) -> Field:
    """The indexed lifecycle status field every operational entity has."""
    return Field("status", "enum", choices=choices, default=default, indexed=True)


def entity(
    name: str,
    table: str,
    description: str,
    *fields: Field,
    domain_writes_only: bool = True,
    unique_together: tuple[tuple[str, ...], ...] = (),
) -> Entity:
    """Declare an entity; writes go through domain operations by default.

    Generic record commands may create only the handful of
    reference entities that opt out explicitly with
    ``domain_writes_only=False`` — everything operational is
    written by a named operation so its invariants hold.
    """
    return Entity(
        name=name,
        table=table,
        description=description,
        fields=fields,
        domain_writes_only=domain_writes_only,
        unique_together=unique_together,
    )
