"""Command-line interface: parse, dispatch, format. Nothing else.

Entity record commands are generated from the specs (one table-driven
scaffolding for all 21 entities); operational commands live in
``cli_ops`` and ``cli_finance`` and call the domain layer. Handlers
return ``(payload, exit_code)``; rendering and error mapping happen
once, here, so the exit-code contract cannot drift per handler.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from collections.abc import Callable

from voltline import __version__
from voltline.cli_common import Context, Handler
from voltline.cli_finance import register_finance_commands
from voltline.cli_ops import register_ops_commands
from voltline.cli_platform import register_platform_commands
from voltline.errors import PartialError, StateError, ValidationError, VoltlineError
from voltline.observability import (
    capture_exception,
    configure_logging,
    get_logger,
    init_error_tracking,
    record_command,
)
from voltline.queries import list_records
from voltline.render import render_json, render_payload
from voltline.spec import Entity, Field
from voltline.specs import ENTITIES
from voltline.store import (
    connect,
    create_record,
    delete_record,
    get_record,
    initialise,
    update_record,
)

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


def _register_entity_commands(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="voltline",
        description="EV charging network operations: sites, sessions, tariffs,"
        " roaming, faults, settlement and load management.",
    )
    parser.add_argument("--version", action="version", version=f"voltline {__version__}")
    parser.add_argument(
        "--db",
        default=os.environ.get("VOLTLINE_DB", "voltline.db"),
        help="SQLite database path (default: $VOLTLINE_DB or voltline.db)",
    )
    parser.add_argument(
        "--actor",
        default=os.environ.get("VOLTLINE_ACTOR"),
        help="who is performing mutations; required for writes (or $VOLTLINE_ACTOR)",
    )
    parser.add_argument("--json", action="store_true", help="machine-readable JSON output")
    parser.add_argument(
        "--log-json", action="store_true", help="structured JSON logs on stderr"
    )
    subparsers = parser.add_subparsers(dest="command_group", required=True)

    init = subparsers.add_parser("init", help="create/initialise the database")
    init.set_defaults(handler=_cmd_init, command="init")
    version = subparsers.add_parser("version", help="print the Voltline version")
    version.set_defaults(handler=_cmd_version, command="version")

    _register_entity_commands(subparsers)
    register_ops_commands(subparsers)
    register_finance_commands(subparsers)
    register_platform_commands(subparsers)
    return parser


def _cmd_init(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
    initialise(ctx.conn)
    return {"database": ctx.db_path, "initialised": True, "version": __version__}, 0


def _cmd_version(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
    return {"version": __version__}, 0


def leaf_commands(parser: argparse.ArgumentParser) -> list[str]:
    """All leaf command paths, for docs/count pinning tests."""
    found: list[str] = []

    def walk(current: argparse.ArgumentParser, prefix: str) -> None:
        actions = [
            action
            for action in current._actions  # noqa: SLF001 - argparse has no public API
            if isinstance(action, argparse._SubParsersAction)
        ]
        if not actions:
            if prefix:
                found.append(prefix)
            return
        for action in actions:
            for name, sub in action.choices.items():
                walk(sub, f"{prefix} {name}".strip())

    walk(parser, "")
    return sorted(found)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(json_logs=bool(args.log_json))
    init_error_tracking()
    logger = get_logger()
    command = str(getattr(args, "command", "unknown"))
    conn = connect(args.db)
    try:
        initialise(conn)
        ctx = Context(
            conn=conn, actor=args.actor, json_output=bool(args.json), db_path=str(args.db)
        )
        handler: Handler = args.handler
        payload, exit_code = handler(ctx, args)
    except PartialError as exc:
        result = getattr(exc, "result", None)
        if result is not None:
            print(render_json(result) if args.json else render_payload(result))
        print(
            render_json(exc.as_dict()) if args.json else f"error[{exc.code}]: {exc.message}",
            file=sys.stderr,
        )
        record_command(command, "partial")
        return exc.exit_code
    except VoltlineError as exc:
        print(
            render_json(exc.as_dict()) if args.json else f"error[{exc.code}]: {exc.message}",
            file=sys.stderr,
        )
        record_command(command, "error")
        logger.warning("command_failed", command=command, code=exc.code)
        return exc.exit_code
    except BrokenPipeError:
        return 1
    except Exception as exc:  # top-level guard: bugs are exit 2, never tracebacks
        capture_exception(exc)
        logger.exception("command_crashed", command=command)
        if os.environ.get("VOLTLINE_DEBUG") == "1":
            raise
        message = {"error": "internal_error", "message": f"{type(exc).__name__}: {exc}"}
        print(render_json(message) if args.json else f"error[internal_error]: {exc}",
              file=sys.stderr)
        record_command(command, "crash")
        return 2
    finally:
        conn.close()
    record_command(command, "ok" if exit_code == 0 else "negative")
    if isinstance(payload, str):
        print(payload)
    else:
        print(render_json(payload) if args.json else render_payload(payload))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
