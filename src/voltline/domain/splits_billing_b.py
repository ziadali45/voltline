"""Split reports: billing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

credit_note_age_band_split = declare_report("credit_note", ("age", "issued_on"))

refund_status_split = declare_report("refund", ("column", "status"))

refund_method_split = declare_report("refund", ("column", "method"))

refund_reason_split = declare_report("refund", ("column", "reason"))

refund_amount_cents_band_split = declare_report(
    "refund",
    ("band", "amount_cents", ((5000, "under_5000c"), (20000, "5000_to_19999c")), "20000_plus_c"),
)

refund_payment_method_split = declare_report("refund", ("joined", "payment", "method"))
