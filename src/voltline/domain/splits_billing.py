"""Split reports: billing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

credit_note_status_split = declare_report("credit_note", ("column", "status"))

credit_note_reason_split = declare_report("credit_note", ("column", "reason"))

credit_note_amount_cents_band_split = declare_report(
    "credit_note",
    ("band", "amount_cents", ((5000, "under_5000c"), (20000, "5000_to_19999c")), "20000_plus_c"),
)

credit_note_customer_status_split = declare_report("credit_note", ("joined", "customer", "status"))

credit_note_month_split = declare_report("credit_note", ("month", "issued_on"))

credit_note_weekday_split = declare_report("credit_note", ("weekday", "issued_on"))
