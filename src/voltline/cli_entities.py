"""Generated entity record commands: one table-driven scaffolding.

Every entity gets create/list/show/update/delete from its spec.
Operational records (sessions, settlements, ...) refuse generic writes
here and change only through domain verbs, so state machines cannot be
bypassed from the CLI; reads stay generic for all 21 entities.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable

from voltline.cli_common import Context, Handler
from voltline.errors import StateError, ValidationError
from voltline.queries import list_records
from voltline.spec import Entity, Field
from voltline.specs import ENTITIES
from voltline.store import create_record, delete_record, get_record, update_record


def _field_type(field: Field) -> Callable[[str], object]:
    if field.kind in {"int", "cents", "mwh", "kw", "ref"}:
        return int  # type: ignore[return-value]
    return str  # type: ignore[return-value]


def _add_field_flags(parser: argparse.ArgumentParser, entity: Entity) -> None:
    for field in entity.writable_fields():
        flag = "--" + field.name.replace("_", "-")
        if field.kind == "bool":
            parser.add_argument(
                flag, dest=field.name, action=argparse.BooleanOptionalAction,
                default=argparse.SUPPRESS, help=f"{field.name} (true/false)",
            )
        elif field.kind == "enum":
            parser.add_argument(
                flag, dest=field.name, choices=list(field.choices),
                default=argparse.SUPPRESS, help=f"one of: {', '.join(field.choices)}",
            )
        else:
            parser.add_argument(
                flag, dest=field.name, type=_field_type(field),
                default=argparse.SUPPRESS,
                help=f"{field.name}" + (" (required)" if field.required else ""),
            )


def _collected(entity: Entity, args: argparse.Namespace) -> dict[str, object]:
    values: dict[str, object] = {}
    for field in entity.writable_fields():
        if hasattr(args, field.name):
            values[field.name] = getattr(args, field.name)
    return values


def _parse_filters(entity: Entity, raw: list[str]) -> dict[str, object]:
    filters: dict[str, object] = {}
    for item in raw:
        name, separator, value = item.partition("=")
        field = entity.field(name.strip())
        if not separator or field is None or field.hidden:
            raise ValidationError(
                f"bad filter {item!r}; use field=value with a visible field",
                code="bad_filter",
            )
        if field.kind in {"int", "cents", "mwh", "kw", "ref"}:
            try:
                filters[field.name] = int(value)
            except ValueError:
                raise ValidationError(
                    f"filter {field.name} needs an integer, got {value!r}",
                    code="bad_filter",
                ) from None
        elif field.kind == "bool":
            if value.lower() not in {"true", "false"}:
                raise ValidationError(
                    f"filter {field.name} needs true/false", code="bad_filter"
                )
            filters[field.name] = value.lower() == "true"
        else:
            filters[field.name] = value
    return filters


def _entity_handlers(entity: Entity) -> dict[str, Handler]:
    def create(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        if entity.domain_writes_only:
            raise StateError(
                f"{entity.cli_name} records are created by operational commands,"
                " not generic create; see docs/COMMANDS.md",
                code="domain_writes_only",
            )
        record = create_record(
            ctx.conn, entity, _collected(entity, args), actor=ctx.require_actor()
        )
        return record, 0

    def show(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return get_record(ctx.conn, entity, args.id), 0

    def listing(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        rows, total = list_records(
            ctx.conn,
            entity,
            filters=_parse_filters(entity, args.filter or []),
            search=args.search,
            limit=args.limit,
            offset=args.offset,
        )
        return {"rows": rows, "total": total, "limit": args.limit, "offset": args.offset}, 0

    def update(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        if entity.domain_writes_only:
            raise StateError(
                f"{entity.cli_name} records change through operational commands,"
                " not generic update; see docs/COMMANDS.md",
                code="domain_writes_only",
            )
        record = update_record(
            ctx.conn, entity, args.id, _collected(entity, args), actor=ctx.require_actor()
        )
        return record, 0

    def delete(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        if entity.domain_writes_only:
            raise StateError(
                f"{entity.cli_name} records are retained for audit and cannot be"
                " deleted generically",
                code="domain_writes_only",
            )
        record = delete_record(ctx.conn, entity, args.id, actor=ctx.require_actor())
        return {"deleted": record}, 0

    return {
        "create": create,
        "show": show,
        "list": listing,
        "update": update,
        "delete": delete,
    }


def register_entity_commands(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    for entity in ENTITIES:
        group = subparsers.add_parser(entity.cli_name, help=entity.description)
        verbs = group.add_subparsers(dest="verb", required=True)
        handlers = _entity_handlers(entity)
        create = verbs.add_parser("create", help=f"create a {entity.cli_name}")
        _add_field_flags(create, entity)
        create.set_defaults(handler=handlers["create"], command=f"{entity.cli_name} create")
        listing = verbs.add_parser("list", help=f"list {entity.cli_name} records")
        listing.add_argument("--filter", action="append", metavar="FIELD=VALUE")
        listing.add_argument("--search", help="substring match on text fields")
        listing.add_argument("--limit", type=int, default=100)
        listing.add_argument("--offset", type=int, default=0)
        listing.set_defaults(handler=handlers["list"], command=f"{entity.cli_name} list")
        for verb in ("show", "update", "delete"):
            parser = verbs.add_parser(verb, help=f"{verb} a {entity.cli_name} by id")
            parser.add_argument("id", type=int)
            if verb == "update":
                _add_field_flags(parser, entity)
            parser.set_defaults(
                handler=handlers[verb], command=f"{entity.cli_name} {verb}"
            )
