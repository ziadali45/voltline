"""Split reports: billing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

payment_amount_cents_band_split = period_split(
    "payment",
    "amount_cents_band",
    ("band", "amount_cents", ((1000, "under_1000c"), (10000, "1000_to_9999c")), "10000_plus_c"),
    "Payment records by amount cents band in a period.",
)

payment_customer_status_split = period_split(
    "payment",
    "customer_status",
    ("joined", "customer", "status"),
    "Payment records by customer status in a period.",
)

payment_month_split = period_split(
    "payment", "month", ("month", "received_at"), "Payment records by month in a period."
)

payment_weekday_split = period_split(
    "payment", "weekday", ("weekday", "received_at"), "Payment records by weekday in a period."
)

payment_day_part_split = period_split(
    "payment", "day_part", ("day_part", "received_at"), "Payment records by day part in a period."
)

payment_age_band_split = today_split(
    "payment", "age_band", ("age", "received_at"), "Payment records by age band as of a date."
)
