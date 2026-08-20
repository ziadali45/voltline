"""Uniform CLI verbs: stock, issue, return, inspect."""

from __future__ import annotations

from voltline.cli_common import (
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
    today_verb,
)
from voltline.domain import uniform_ops
from voltline.specs_uniform import ITEM_KINDS

UNIFORM_VERBS: tuple[Verb, ...] = (
    Verb(
        "ppe-item",
        "stock",
        "add PPE stock",
        uniform_ops.stock_item,
        args=(
            arg("--kind", required=True, choices=ITEM_KINDS),
            arg("--size", required=True),
            arg("--quantity", int, required=True),
            arg("--expires-on", date_arg),
        ),
    ),
    Verb(
        "ppe-item",
        "issue",
        "issue PPE to staff",
        uniform_ops.issue_ppe,
        with_id=True,
        args=(arg("--staff-name", required=True), arg("--issued-on", date_arg, required=True)),
    ),
    Verb(
        "ppe-issue",
        "return",
        "return issued PPE",
        uniform_ops.return_ppe,
        with_id=True,
        args=(
            arg("--returned-on", date_arg, required=True),
            arg("--lost", bool_arg, default=False),
        ),
    ),
    Verb(
        "ppe-issue",
        "inspect",
        "inspect issued PPE",
        uniform_ops.inspect_ppe,
        with_id=True,
        args=(
            arg("--inspector", required=True),
            arg("--inspected-on", date_arg, required=True),
            arg("--passed", bool_arg, default=True),
            arg("--notes"),
        ),
    ),
    today_verb("ppe-item", "expired-stock", "PPE stock past expiry", uniform_ops.expired_stock),
    period_verb("ppe-issue", "report", "PPE in a period", uniform_ops.uniform_report),
)
