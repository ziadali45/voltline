"""Split reports: booking records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split

reservation_status_split = period_split(
    "reservation", "status", ("column", "status"), "Reservation records by status in a period."
)

reservation_hold_fee_cents_band_split = period_split(
    "reservation",
    "hold_fee_cents_band",
    ("band", "hold_fee_cents", ((100, "under_100c"), (1000, "100_to_999c")), "1000_plus_c"),
    "Reservation records by hold fee cents band in a period.",
)

reservation_customer_status_split = period_split(
    "reservation",
    "customer_status",
    ("joined", "customer", "status"),
    "Reservation records by customer status in a period.",
)

reservation_month_split = period_split(
    "reservation", "month", ("month", "starts_at"), "Reservation records by month in a period."
)

reservation_weekday_split = period_split(
    "reservation",
    "weekday",
    ("weekday", "starts_at"),
    "Reservation records by weekday in a period.",
)

reservation_day_part_split = period_split(
    "reservation",
    "day_part",
    ("day_part", "starts_at"),
    "Reservation records by day part in a period.",
)
