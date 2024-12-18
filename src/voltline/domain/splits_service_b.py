"""Split reports: service records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

service_contract_month_split = period_split(
    "service_contract",
    "month",
    ("month", "starts_on"),
    "Service Contract records by month in a period.",
)

service_contract_weekday_split = period_split(
    "service_contract",
    "weekday",
    ("weekday", "starts_on"),
    "Service Contract records by weekday in a period.",
)

service_contract_age_band_split = today_split(
    "service_contract",
    "age_band",
    ("age", "starts_on"),
    "Service Contract records by age band as of a date.",
)

inspection_status_split = period_split(
    "inspection", "status", ("column", "status"), "Inspection records by status in a period."
)

inspection_kind_split = period_split(
    "inspection", "kind", ("column", "kind"), "Inspection records by kind in a period."
)

inspection_inspector_split = period_split(
    "inspection",
    "inspector",
    ("column", "inspector"),
    "Inspection records by inspector in a period.",
)
