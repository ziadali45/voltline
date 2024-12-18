"""Split reports: service records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

warranty_claim_amount_cents_band_split = period_split(
    "warranty_claim",
    "amount_cents_band",
    ("band", "amount_cents", ((30000, "under_30000c"), (60000, "30000_to_59999c")), "60000_plus_c"),
    "Warranty Claim records by amount cents band in a period.",
)

warranty_claim_charge_point_status_split = period_split(
    "warranty_claim",
    "charge_point_status",
    ("joined", "charge_point", "status"),
    "Warranty Claim records by charge point status in a period.",
)

warranty_claim_month_split = period_split(
    "warranty_claim",
    "month",
    ("month", "claimed_on"),
    "Warranty Claim records by month in a period.",
)

warranty_claim_weekday_split = period_split(
    "warranty_claim",
    "weekday",
    ("weekday", "claimed_on"),
    "Warranty Claim records by weekday in a period.",
)

warranty_claim_age_band_split = today_split(
    "warranty_claim",
    "age_band",
    ("age", "claimed_on"),
    "Warranty Claim records by age band as of a date.",
)
