"""Split reports: service records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

inspection_charge_point_status_split = period_split(
    "inspection",
    "charge_point_status",
    ("joined", "charge_point", "status"),
    "Inspection records by charge point status in a period.",
)

inspection_month_split = period_split(
    "inspection", "month", ("month", "scheduled_for"), "Inspection records by month in a period."
)

inspection_weekday_split = period_split(
    "inspection",
    "weekday",
    ("weekday", "scheduled_for"),
    "Inspection records by weekday in a period.",
)

inspection_age_band_split = today_split(
    "inspection",
    "age_band",
    ("age", "scheduled_for"),
    "Inspection records by age band as of a date.",
)

warranty_claim_status_split = period_split(
    "warranty_claim",
    "status",
    ("column", "status"),
    "Warranty Claim records by status in a period.",
)

warranty_claim_vendor_split = period_split(
    "warranty_claim",
    "vendor",
    ("column", "vendor"),
    "Warranty Claim records by vendor in a period.",
)
