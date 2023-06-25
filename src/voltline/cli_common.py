"""Shared CLI registration helpers for operational command modules."""

from __future__ import annotations

import argparse
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import cast

from voltline.errors import ValidationError
from voltline.store import require_actor
from voltline.timeutil import parse_date, parse_ts


@dataclass
class Context:
    """Per-invocation state handed to every command handler."""

    conn: sqlite3.Connection
    actor: str | None
    json_output: bool
    db_path: str

    def require_actor(self) -> str:
        return require_actor(self.actor)


Handler = Callable[[Context, argparse.Namespace], tuple[object, int]]


def group_verbs(
    subparsers: argparse._SubParsersAction, name: str  # type: ignore[type-arg]
) -> argparse._SubParsersAction:  # type: ignore[type-arg]
    """The verb subparsers of an existing entity group (e.g. ``session``)."""
    group = subparsers.choices[name]
    for action in group._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action
    raise RuntimeError(f"group {name} has no verb subparsers")


def add_verb(
    verbs: argparse._SubParsersAction,  # type: ignore[type-arg]
    group: str,
    verb: str,
    help_text: str,
    handler: Handler,
    *,
    with_id: bool = False,
    at: bool = False,
) -> argparse.ArgumentParser:
    """Register a verb; ``with_id``/``at`` add the two recurring arguments."""
    parser = verbs.add_parser(verb, help=help_text)
    parser.set_defaults(handler=handler, command=f"{group} {verb}")
    if with_id:
        parser.add_argument("id", type=int)
    if at:
        parser.add_argument("--at", type=ts_arg, help="timestamp (default: now)")
    return cast(argparse.ArgumentParser, parser)


def add_group(
    subparsers: argparse._SubParsersAction, name: str, help_text: str  # type: ignore[type-arg]
) -> argparse._SubParsersAction:  # type: ignore[type-arg]
    group = subparsers.add_parser(name, help=help_text)
    return cast(
        "argparse._SubParsersAction[argparse.ArgumentParser]",
        group.add_subparsers(dest="verb", required=True),
    )


def ts_arg(text: str) -> datetime:
    try:
        return parse_ts(text)
    except ValidationError as exc:
        raise argparse.ArgumentTypeError(exc.message) from exc


def date_arg(text: str) -> date:
    try:
        return parse_date(text)
    except ValidationError as exc:
        raise argparse.ArgumentTypeError(exc.message) from exc


def add_period(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--from", dest="period_start", type=date_arg, required=True,
                        help="period start date YYYY-MM-DD")
    parser.add_argument("--to", dest="period_end", type=date_arg, required=True,
                        help="period end date YYYY-MM-DD (inclusive)")
