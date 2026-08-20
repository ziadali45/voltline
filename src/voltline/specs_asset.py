"""Fixed asset specs: register, depreciation runs, disposals.

An asset depreciates straight-line over its useful life to a
residual value; each monthly run posts one charge per asset,
and disposal records proceeds against the remaining book value.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref_to, status, text

ASSET_STATUSES = ("in_service", "impaired", "disposed")
RUN_STATUSES = ("posted", "reversed")
DISPOSAL_STATUSES = ("recorded", "reversed")

FIXED_ASSET = entity(
    "fixed_asset",
    "fixed_assets",
    "A capitalised asset depreciating straight-line to residual.",
    ref_to("site", required=False),
    status(ASSET_STATUSES, "in_service"),
    text("asset_tag", required=True, unique=True, max_length=40),
    text("description", required=True, max_length=200),
    cents("cost_cents", required=True, minimum=1, protected=True),
    cents("residual_cents", default=0, minimum=0, protected=True),
    integer("life_months", required=True, minimum=1),
    day("in_service_on", required=True, indexed=True),
    cents("accumulated_cents", default=0, minimum=0, protected=True),
    integer("months_posted", default=0, minimum=0, protected=True),
)

DEPRECIATION_RUN = entity(
    "depreciation_run",
    "depreciation_runs",
    "One monthly depreciation charge against an asset.",
    ref_to("fixed_asset"),
    status(RUN_STATUSES, "posted"),
    day("period_month", required=True, indexed=True),
    cents("charge_cents", required=True, minimum=0, protected=True),
    cents("book_value_cents", required=True, minimum=0, protected=True),
    unique_together=(("fixed_asset_id", "period_month"),),
)

ASSET_DISPOSAL = entity(
    "asset_disposal",
    "asset_disposals",
    "Disposal of an asset for proceeds against book value.",
    ref_to("fixed_asset"),
    status(DISPOSAL_STATUSES, "recorded"),
    day("disposed_on", required=True, indexed=True),
    cents("proceeds_cents", required=True, minimum=0, protected=True),
    cents("book_value_cents", required=True, minimum=0, protected=True),
    cents("gain_loss_cents", required=True, protected=True),
    text("buyer", max_length=160),
)

ASSET_ENTITIES = (FIXED_ASSET, DEPRECIATION_RUN, ASSET_DISPOSAL)
