"""Split reports: energy records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split

renewable_certificate_status_split = period_split(
    "renewable_certificate",
    "status",
    ("column", "status"),
    "Renewable Certificate records by status in a period.",
)

renewable_certificate_source_split = period_split(
    "renewable_certificate",
    "source",
    ("column", "source"),
    "Renewable Certificate records by source in a period.",
)

renewable_certificate_registry_split = period_split(
    "renewable_certificate",
    "registry",
    ("column", "registry"),
    "Renewable Certificate records by registry in a period.",
)

renewable_certificate_energy_mwh_band_split = period_split(
    "renewable_certificate",
    "energy_mwh_band",
    (
        "band",
        "energy_mwh",
        ((100000000, "under_100kwh"), (500000000, "100_to_499kwh")),
        "500_plus_kwh",
    ),
    "Renewable Certificate records by energy mwh band in a period.",
)

renewable_certificate_site_status_split = period_split(
    "renewable_certificate",
    "site_status",
    ("joined", "site", "status"),
    "Renewable Certificate records by site status in a period.",
)

renewable_certificate_month_split = period_split(
    "renewable_certificate",
    "month",
    ("month", "period_start"),
    "Renewable Certificate records by month in a period.",
)
