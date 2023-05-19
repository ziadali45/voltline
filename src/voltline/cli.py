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
import sys

from voltline import __version__
from voltline.cli_common import Context, Handler
from voltline.cli_entities import register_entity_commands
from voltline.cli_finance import register_finance_commands
from voltline.cli_ops import register_ops_commands
from voltline.cli_platform import register_platform_commands
from voltline.errors import PartialError, VoltlineError
from voltline.observability import (
    capture_exception,
    configure_logging,
    get_logger,
    init_error_tracking,
    record_command,
)
from voltline.render import render_json, render_payload
from voltline.store import connect, initialise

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

    register_entity_commands(subparsers)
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
        # Expected, typed failures are answers, not log-worthy events;
        # debug keeps --json stderr a single parseable error object.
        logger.debug("command_failed", command=command, code=exc.code)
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
