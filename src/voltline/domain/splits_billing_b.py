"""Split reports: billing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, today_split

credit_note_age_band_split = today_split(
    "credit_note", "age_band", ("age", "issued_on"), "Credit Note records by age band as of a date."
)

refund_status_split = period_split(
    "refund", "status", ("column", "status"), "Refund records by status in a period."
)

refund_method_split = period_split(
    "refund", "method", ("column", "method"), "Refund records by method in a period."
)

refund_reason_split = period_split(
    "refund", "reason", ("column", "reason"), "Refund records by reason in a period."
)

refund_amount_cents_band_split = period_split(
    "refund",
    "amount_cents_band",
    ("band", "amount_cents", ((5000, "under_5000c"), (20000, "5000_to_19999c")), "20000_plus_c"),
    "Refund records by amount cents band in a period.",
)

refund_payment_method_split = period_split(
    "refund",
    "payment_method",
    ("joined", "payment", "method"),
    "Refund records by payment method in a period.",
)
