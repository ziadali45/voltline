"""Split reports: booking records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

reservation_status_split = declare_report("reservation", ("column", "status"))

reservation_hold_fee_cents_band_split = declare_report(
    "reservation",
    ("band", "hold_fee_cents", ((100, "under_100c"), (1000, "100_to_999c")), "1000_plus_c"),
)

reservation_customer_status_split = declare_report("reservation", ("joined", "customer", "status"))

reservation_month_split = declare_report("reservation", ("month", "starts_at"))

reservation_weekday_split = declare_report("reservation", ("weekday", "starts_at"))

reservation_day_part_split = declare_report("reservation", ("day_part", "starts_at"))
