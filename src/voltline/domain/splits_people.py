"""Split reports: people records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

customer_status_split = period_split(
    "customer", "status", ("column", "status"), "Customer records by status in a period."
)

customer_name_split = period_split(
    "customer", "name", ("column", "name"), "Customer records by name in a period."
)

customer_credit_limit_cents_band_split = period_split(
    "customer",
    "credit_limit_cents_band",
    (
        "band",
        "credit_limit_cents",
        ((10000, "under_10000c"), (100000, "10000_to_99999c")),
        "100000_plus_c",
    ),
    "Customer records by credit limit cents band in a period.",
)

customer_month_split = period_split(
    "customer", "month", ("month", "joined_on"), "Customer records by month in a period."
)

customer_weekday_split = period_split(
    "customer", "weekday", ("weekday", "joined_on"), "Customer records by weekday in a period."
)

customer_age_band_split = today_split(
    "customer", "age_band", ("age", "joined_on"), "Customer records by age band as of a date."
)
