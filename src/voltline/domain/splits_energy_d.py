"""Split reports: energy records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

renewable_certificate_status_split = declare_report("renewable_certificate", ("column", "status"))

renewable_certificate_source_split = declare_report("renewable_certificate", ("column", "source"))

renewable_certificate_registry_split = declare_report(
    "renewable_certificate", ("column", "registry")
)

renewable_certificate_energy_mwh_band_split = declare_report(
    "renewable_certificate",
    (
        "band",
        "energy_mwh",
        ((100000000, "under_100kwh"), (500000000, "100_to_499kwh")),
        "500_plus_kwh",
    ),
)

renewable_certificate_site_status_split = declare_report(
    "renewable_certificate", ("joined", "site", "status")
)

renewable_certificate_month_split = declare_report(
    "renewable_certificate", ("month", "period_start")
)
