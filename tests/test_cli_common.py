"""The declarative verb table: dispatch, actor, --at, rows, exit codes."""

from __future__ import annotations

import argparse

import pytest

from conftest import ACTOR
from voltline.cli_common import (
    Context,
    Verb,
    arg,
    reason_verb,
    register_verbs,
    sweep_verb,
    today_verb,
)
from voltline.errors import MissingActorError


def _parser(verbs: tuple[Verb, ...]) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="group", required=True)
    register_verbs(subparsers, verbs, group_help={"thing": "things"})
    return parser


def _run(
    parser: argparse.ArgumentParser, conn: object, argv: list[str], actor: str | None = ACTOR
) -> tuple[object, int]:
    args = parser.parse_args(argv)
    ctx = Context(conn=conn, actor=actor, json_output=False, db_path=":memory:")  # type: ignore[arg-type]
    return args.handler(ctx, args)


def test_verb_dispatch_maps_id_args_at_and_actor(conn: object) -> None:
    seen: dict[str, object] = {}

    def func(
        _conn: object, record_id: int, *, actor: str, count: int, moment: object
    ) -> dict[str, object]:
        seen.update(id=record_id, actor=actor, count=count, moment=moment)
        return {"ok": True}

    parser = _parser(
        (
            Verb(
                "thing",
                "do",
                "do it",
                func,
                with_id=True,
                at=True,
                at_param="moment",
                args=(arg("--count", int, required=True),),
            ),
        )
    )
    payload, code = _run(
        parser, conn, ["thing", "do", "7", "--count", "3", "--at", "2026-12-01T10:00:00Z"]
    )
    assert (payload, code) == ({"ok": True}, 0)
    assert seen["id"] == 7 and seen["count"] == 3 and seen["actor"] == ACTOR
    assert str(seen["moment"]).startswith("2026-12-01 10:00")


def test_actor_verb_refuses_missing_actor(conn: object) -> None:
    def func(_conn: object, *, actor: str) -> dict[str, object]:
        return {"actor": actor}

    parser = _parser((Verb("thing", "do", "do it", func),))
    with pytest.raises(MissingActorError):
        _run(parser, conn, ["thing", "do"], actor=None)


def test_rows_wrap_fixed_positional_and_exit_from(conn: object) -> None:
    def rows(_conn: object, target: str, *, actor: str) -> list[dict[str, object]]:
        return [{"target": target, "actor": actor}]

    def verdict(_conn: object) -> dict[str, object]:
        return {"valid": False}

    parser = _parser(
        (
            Verb("thing", "list", "list", rows, rows=True, fixed_positional=("issued",)),
            Verb("thing", "check", "check", verdict, actor=False, exit_from="valid"),
        )
    )
    payload, code = _run(parser, conn, ["thing", "list"])
    assert payload == {"rows": [{"target": "issued", "actor": ACTOR}], "total": 1}
    assert code == 0
    assert _run(parser, conn, ["thing", "check"], actor=None) == ({"valid": False}, 1)


def test_unregistered_group_and_functionless_verb_fail_loudly() -> None:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="group", required=True)
    with pytest.raises(RuntimeError, match="not registered"):
        register_verbs(subparsers, (Verb("ghost", "do", "do", lambda _c: {}),))
    with pytest.raises(RuntimeError, match="no function"):
        _parser((Verb("thing", "do", "do"),))


def test_sweep_reason_and_today_id_verb_shapes(conn: object) -> None:
    seen: dict[str, object] = {}

    def sweep(_conn: object, today: object, *, actor: str) -> dict[str, object]:
        seen.update(swept_on=str(today), sweep_actor=actor)
        return {"swept": True}

    def reject(_conn: object, record_id: int, *, actor: str, reason: str) -> dict[str, object]:
        seen.update(rejected=record_id, grounds=reason, reject_actor=actor)
        return {"rejected": record_id}

    def summary(_conn: object, record_id: int, today: object) -> dict[str, object]:
        seen.update(summarised=record_id, as_of=str(today))
        return {"id": record_id}

    parser = _parser(
        (
            sweep_verb("thing", "sweep", "sweep things", sweep),
            reason_verb("thing", "reject", "reject a thing", reject),
            today_verb("thing", "summary", "summarise a thing", summary, with_id=True),
        )
    )
    assert _run(parser, conn, ["thing", "sweep", "--today", "2026-12-20"]) == ({"swept": True}, 0)
    assert seen["swept_on"] == "2026-12-20" and seen["sweep_actor"] == ACTOR
    with pytest.raises(MissingActorError):
        _run(parser, conn, ["thing", "sweep", "--today", "2026-12-20"], actor=None)
    assert _run(parser, conn, ["thing", "reject", "9", "--reason", "duplicate entry"]) == (
        {"rejected": 9},
        0,
    )
    assert seen["grounds"] == "duplicate entry"
    assert _run(parser, conn, ["thing", "summary", "4", "--today", "2026-12-21"], actor=None) == (
        {"id": 4},
        0,
    )
    assert seen["as_of"] == "2026-12-21"
