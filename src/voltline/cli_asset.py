"""Fixed asset CLI verbs: depreciation, impairment, disposal."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import asset_ops

ASSET_VERBS: tuple[Verb, ...] = (
    Verb(
        "fixed-asset",
        "register",
        "capitalise a fixed asset",
        asset_ops.register_asset,
        args=(
            arg("--asset-tag", required=True),
            arg("--description", required=True),
            arg("--cost-cents", int, required=True),
            arg("--life-months", int, required=True),
            arg("--in-service-on", date_arg, required=True),
            arg("--residual-cents", int, default=0),
            arg("--site-id", int),
        ),
    ),
    Verb(
        "fixed-asset",
        "depreciate",
        "post one month of depreciation",
        asset_ops.post_depreciation,
        with_id=True,
        args=(arg("--period-month", date_arg, required=True),),
    ),
    Verb(
        "fixed-asset",
        "impair",
        "write an asset down",
        asset_ops.impair_asset,
        with_id=True,
        args=(arg("--write-down-cents", int, required=True),),
    ),
    Verb(
        "fixed-asset",
        "dispose",
        "dispose of an asset for proceeds",
        asset_ops.dispose_asset,
        with_id=True,
        args=(
            arg("--disposed-on", date_arg, required=True),
            arg("--proceeds-cents", int, required=True),
            arg("--buyer"),
        ),
    ),
    Verb(
        "fixed-asset",
        "summary",
        "book value and life consumed",
        asset_ops.asset_summary,
        with_id=True,
        actor=False,
    ),
    Verb(
        "fixed-asset",
        "register-summary",
        "register cost, accumulated and book value",
        asset_ops.register_summary,
        actor=False,
    ),
    period_verb(
        "depreciation-run",
        "report",
        "depreciation and disposals in a period",
        asset_ops.asset_report,
    ),
    period_verb(
        "depreciation-run", "trend", "asset trend vs previous period", asset_ops.asset_trend
    ),
)
