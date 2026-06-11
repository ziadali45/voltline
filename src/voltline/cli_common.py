"""Shared CLI registration: one declarative verb table per module.

Operational commands are data, not hand-written handler scaffolding:
each :class:`Verb` names its group, domain function and arguments,
and :func:`register_verbs` derives the parser and the dispatch
closure (actor requirement, ``--at`` mapping, rows wrapping) once,
so that behaviour cannot drift between verbs.
"""

from __future__ import annotations

import argparse
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from inspect import signature
from typing import cast

from voltline.errors import ValidationError
from voltline.store import require_actor
from voltline.timeutil import now_utc, parse_date, parse_ts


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


def bool_arg(text: str) -> bool:
    """Parse an explicit true/false flag value; anything else refuses."""
    lowered = text.lower()
    if lowered in {"true", "yes", "1"}:
        return True
    if lowered in {"false", "no", "0"}:
        return False
    raise argparse.ArgumentTypeError(f"expected true/false, got {text!r}")


def date_arg(text: str) -> date:
    try:
        return parse_date(text)
    except ValidationError as exc:
        raise argparse.ArgumentTypeError(exc.message) from exc


@dataclass(frozen=True)
class Arg:
    """One CLI argument and where its value goes in the domain call."""

    flag: str
    type: Callable[[str], object] | None = None
    required: bool = False
    default: object = None
    choices: tuple[str, ...] | None = None
    dest: str | None = None
    # Domain keyword name; defaults to dest. "" parses but never passes
    # (custom handlers read it); positional passes after conn/id instead.
    param: str | None = None
    positional: bool = False
    help: str | None = None
    metavar: str | None = None

    @property
    def dest_name(self) -> str:
        return self.dest or self.flag.lstrip("-").replace("-", "_")


def arg(flag: str, type_: Callable[[str], object] | None = None, **kw: object) -> Arg:
    """Compact Arg constructor for verb tables."""
    return Arg(flag, type_, **kw)  # type: ignore[arg-type]


# Shared insight argument shapes, declared once for both verb tables.
PERIOD_ARGS = (arg("--from", date_arg, required=True, dest="period_start",
                   positional=True), arg("--to", date_arg, required=True, dest="period_end",
                   positional=True))
LIMIT_ARGS = (arg("--limit", int, default=20),)
TODAY_ARGS = (arg("--today", date_arg, required=True, positional=True),)

# Shared operational argument shapes: the required ids and windows
# several verb tables spell identically, declared once so a flag
# cannot drift between the verbs that take it.
CUSTOMER_ID_ARG = arg("--customer-id", int, required=True)
CONNECTOR_ID_ARG = arg("--connector-id", int, required=True)
CHARGE_POINT_ID_ARG = arg("--charge-point-id", int, required=True)
IDLE_MINUTES_ARG = arg("--idle-minutes", int, default=0)
AMOUNT_CENTS_ARG = arg("--amount-cents", int, required=True)
TODAY_DATE_ARG = arg("--today", date_arg, required=True)
TARIFF_ID_ARG = arg("--tariff-id", int, required=True)
START_METER_ARG = arg("--start-meter-mwh", int, required=True)
SITE_ID_ARG = arg("--site-id", int, required=True)
STARTS_ON_ARG = arg("--starts-on", date_arg, required=True)
REASON_ARG = arg("--reason", required=True)
AT_ARG = arg("--at", ts_arg)
SESSION_START_ARGS = (CONNECTOR_ID_ARG, TARIFF_ID_ARG, START_METER_ARG)
WINDOW_ARGS = (arg("--starts-at", ts_arg, required=True),
               arg("--ends-at", ts_arg, required=True))

# The register/report field shapes the operational verb tables
# spell identically (required name/label/location text, required
# lifecycle dates, required cent amounts), declared once here.
NAME_ARG = arg("--name", required=True)
LABEL_ARG = arg("--label", required=True)
LOCATION_ARG = arg("--location", required=True)
TITLE_ARG = arg("--title", required=True)
DESCRIPTION_ARG = arg("--description", required=True)
CODE_ARG = arg("--code", required=True)
OWNER_ARG = arg("--owner", required=True)
STAFF_NAME_ARG = arg("--staff-name", required=True)
NOTES_ARG = arg("--notes")
INSTALLED_ON_ARG = arg("--installed-on", date_arg, required=True)
ENDS_ON_ARG = arg("--ends-on", date_arg, required=True)
ON_ARG = arg("--on", date_arg, required=True)
DUE_ON_ARG = arg("--due-on", date_arg, required=True)
PAID_ON_ARG = arg("--paid-on", date_arg, required=True)
ISSUED_ON_ARG = arg("--issued-on", date_arg, required=True)
EXPIRES_ON_ARG = arg("--expires-on", date_arg, required=True)
PERIOD_START_ARG = arg("--period-start", date_arg, required=True)
PERIOD_END_ARG = arg("--period-end", date_arg, required=True)
COST_CENTS_ARG = arg("--cost-cents", int, required=True)
SCORE_ARG = arg("--score", int, required=True)
WITHIN_DAYS_ARG = arg("--within-days", int, default=14)


@dataclass(frozen=True)
class Verb:
    """One operational command: group, name, domain function, arguments.

    ``with_id`` adds the positional record id (passed after ``conn``,
    or as ``id_param`` keyword); ``at`` adds ``--at`` (passed as
    ``at_param``, substituting now when ``at_now``); ``actor`` verbs
    require ``--actor`` and pass it unless ``pass_actor`` is false.
    ``handler`` overrides dispatch for the few verbs that transform
    input or output; their arguments still come from the table.
    """

    group: str
    name: str
    help: str
    func: Callable[..., object] | None = None
    args: tuple[Arg, ...] = ()
    with_id: bool = False
    at: bool = False
    actor: bool = True
    pass_actor: bool = True
    id_param: str | None = None
    at_param: str | None = None
    at_now: bool = False
    fixed: tuple[tuple[str, object], ...] = ()
    fixed_positional: tuple[object, ...] = ()
    rows: bool = False
    exit_from: str | None = None
    handler: Handler | None = None


def period_verb(group: str, name: str, help_text: str,
                func: Callable[..., object], *, with_id: bool = False,
                extra: tuple[Arg, ...] = ()) -> Verb:
    """A read-only period report verb (--from/--to, no actor).

    Most insight verbs share exactly this shape; naming it once keeps
    the tables declarative and stops the argument shape drifting.
    """
    return Verb(group, name, help_text, func, with_id=with_id,
                actor=False, args=(*PERIOD_ARGS, *extra))


def period_limit_verb(group: str, name: str, help_text: str,
                      func: Callable[..., object], *, limit: int = 20,
                      limit_help: str | None = None) -> Verb:
    """A period report verb bounded by --limit (top-N read models)."""
    return period_verb(
        group, name, help_text, func, extra=(arg("--limit", int, default=limit, help=limit_help),))


def record_verb(group: str, name: str, help_text: str,
                func: Callable[..., object]) -> Verb:
    """A read-only verb over one record id, with no other arguments."""
    return Verb(group, name, help_text, func, with_id=True, actor=False)


def limit_verb(group: str, name: str, help_text: str,
               func: Callable[..., object], *, with_id: bool = False) -> Verb:
    """A read-only list verb bounded by the shared --limit argument."""
    return Verb(group, name, help_text, func, with_id=with_id, actor=False, args=LIMIT_ARGS)


def today_verb(group: str, name: str, help_text: str,
               func: Callable[..., object], *,
               extra: tuple[Arg, ...] = (), with_id: bool = False) -> Verb:
    """A read-only aging verb anchored on an explicit --today date."""
    return Verb(group, name, help_text, func, actor=False, with_id=with_id,
                args=(*TODAY_ARGS, *extra))


def sweep_verb(group: str, name: str, help_text: str,
               func: Callable[..., object], *, extra: tuple[Arg, ...] = ()) -> Verb:
    """A mutating date sweep: actor required, --today positional.

    Expiry and overdue sweeps share this shape and differ from
    today_verb only in writing, so the actor requirement lives
    here rather than being restated (or forgotten) per table.
    """
    return Verb(group, name, help_text, func,
                args=(*TODAY_ARGS, *extra))


def reason_verb(group: str, name: str, help_text: str,
                func: Callable[..., object]) -> Verb:
    """A lifecycle verb over one record that must state its reason."""
    return Verb(group, name, help_text, func, with_id=True,
                args=(REASON_ARG,))


def today_limit_verb(group: str, name: str, help_text: str,
                     func: Callable[..., object], *, limit: int = 20,
                     limit_help: str | None = None) -> Verb:
    """A today-anchored report verb bounded by --limit."""
    return today_verb(
        group, name, help_text, func, extra=(arg("--limit", int, default=limit, help=limit_help),))


ReportFunction = Callable[..., object]


def report_verb(group: str, name: str, func: ReportFunction) -> Verb:
    """The verb shape a report function signature declares.

    Split and cross reports come in three shapes — period
    (``start``/``end``), report date (``today``) and snapshot
    (connection only) — and carry their help text as the first
    docstring line. Deriving both here keeps the verb tables to
    one entry per report and stops help or argument shape
    drifting from the function they expose.
    """
    help_text = (func.__doc__ or name).splitlines()[0].rstrip(".")
    parameters = signature(func).parameters
    if "today" in parameters:
        return today_verb(group, name, help_text, func)
    if "start" in parameters:
        return period_verb(group, name, help_text, func)
    return Verb(group, name, help_text, func, actor=False)


def report_verbs(
        entries: tuple[tuple[str, str, ReportFunction], ...]) -> tuple[Verb, ...]:
    """A verb table from (group, name, report function) entries."""
    return tuple(report_verb(group, name, func) for group, name, func in entries)


def _verb_handler(verb: Verb) -> Handler:
    if verb.handler is not None:
        return verb.handler
    func = verb.func
    if func is None:
        raise RuntimeError(f"verb {verb.group} {verb.name} has no function or handler")

    def handler(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        positional: list[object] = [ctx.conn]
        kwargs: dict[str, object] = {}
        if verb.with_id:
            if verb.id_param:
                kwargs[verb.id_param] = args.id
            else:
                positional.append(args.id)
        positional.extend(verb.fixed_positional)
        for spec in verb.args:
            value = getattr(args, spec.dest_name)
            if spec.positional:
                positional.append(value)
            elif spec.param != "":
                kwargs[spec.param or spec.dest_name] = value
        if verb.at and verb.at_param:
            kwargs[verb.at_param] = (args.at or now_utc()) if verb.at_now else args.at
        if verb.actor:
            actor = ctx.require_actor()
            if verb.pass_actor:
                kwargs["actor"] = actor
        kwargs.update(dict(verb.fixed))
        result = func(*positional, **kwargs)
        if verb.rows:
            rows = cast("list[object]", result)
            return {"rows": rows, "total": len(rows)}, 0
        if verb.exit_from:
            verdict = cast("dict[str, object]", result)
            return result, 0 if verdict[verb.exit_from] else 1
        return result, 0

    return handler


def _add_arg(parser: argparse.ArgumentParser, spec: Arg) -> None:
    options: dict[str, object] = {}
    if spec.type is not None:
        options["type"] = spec.type
    if spec.choices is not None:
        options["choices"] = list(spec.choices)
    if spec.help is not None:
        options["help"] = spec.help
    if spec.metavar is not None:
        options["metavar"] = spec.metavar
    if spec.flag.startswith("-"):
        if spec.required:
            options["required"] = True
        elif spec.default is not None:
            options["default"] = spec.default
        if spec.dest is not None:
            options["dest"] = spec.dest
    parser.add_argument(spec.flag, **options)  # type: ignore[arg-type]


def register_verbs(
    subparsers: argparse._SubParsersAction,  # type: ignore[type-arg]
    verbs: tuple[Verb, ...],
    *,
    group_help: dict[str, str] | None = None,
) -> None:
    """Register a verb table; unknown groups are created from group_help."""
    cache: dict[str, argparse._SubParsersAction] = {}  # type: ignore[type-arg]
    for verb in verbs:
        if verb.group not in cache:
            if verb.group in subparsers.choices:
                cache[verb.group] = group_verbs(subparsers, verb.group)
            elif group_help and verb.group in group_help:
                cache[verb.group] = add_group(subparsers, verb.group, group_help[verb.group])
            else:
                raise RuntimeError(f"verb group {verb.group!r} is not registered")
        parser = add_verb(
            cache[verb.group], verb.group, verb.name, verb.help,
            _verb_handler(verb), with_id=verb.with_id, at=verb.at,
        )
        for spec in verb.args:
            _add_arg(parser, spec)
