"""Split reports: billing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split

credit_note_status_split = period_split(
    "credit_note", "status", ("column", "status"), "Credit Note records by status in a period."
)

credit_note_reason_split = period_split(
    "credit_note", "reason", ("column", "reason"), "Credit Note records by reason in a period."
)

credit_note_amount_cents_band_split = period_split(
    "credit_note",
    "amount_cents_band",
    ("band", "amount_cents", ((5000, "under_5000c"), (20000, "5000_to_19999c")), "20000_plus_c"),
    "Credit Note records by amount cents band in a period.",
)

credit_note_customer_status_split = period_split(
    "credit_note",
    "customer_status",
    ("joined", "customer", "status"),
    "Credit Note records by customer status in a period.",
)

credit_note_month_split = period_split(
    "credit_note", "month", ("month", "issued_on"), "Credit Note records by month in a period."
)

credit_note_weekday_split = period_split(
    "credit_note",
    "weekday",
    ("weekday", "issued_on"),
    "Credit Note records by weekday in a period.",
)
