"""Brand CLI verbs: marks, domains and licences."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb, today_verb
from voltline.domain import brand_ops

BRAND_VERBS: tuple[Verb, ...] = (
    Verb(
        "trademark",
        "file",
        "file a trade mark",
        brand_ops.file_trademark,
        args=(
            arg("--mark", required=True),
            arg("--jurisdiction", required=True),
            arg("--classes", required=True),
            arg("--filed-on", date_arg, required=True),
            arg("--expires-on", date_arg, required=True),
        ),
    ),
    Verb("trademark", "register", "mark registered", brand_ops.register_mark, with_id=True),
    Verb(
        "trademark",
        "renew",
        "renew a mark",
        brand_ops.renew_mark,
        with_id=True,
        args=(arg("--years", int, default=10),),
    ),
    Verb(
        "domain-registration",
        "register-domain",
        "record a domain",
        brand_ops.register_domain,
        args=(
            arg("--domain", required=True),
            arg("--registrar", required=True),
            arg("--registered-on", date_arg, required=True),
            arg("--expires-on", date_arg, required=True),
            arg("--renewal-cents", int, default=0),
        ),
    ),
    Verb(
        "domain-registration",
        "renew",
        "renew a domain",
        brand_ops.renew_domain,
        with_id=True,
        args=(arg("--years", int, default=1),),
    ),
    Verb(
        "licence-agreement",
        "licence",
        "draft a licence",
        brand_ops.licence_brand,
        args=(
            arg("--licensee", required=True),
            arg("--starts-on", date_arg, required=True),
            arg("--ends-on", date_arg, required=True),
            arg("--royalty-bps", int, default=0),
            arg("--trademark-id", int),
        ),
    ),
    Verb(
        "licence-agreement",
        "activate",
        "activate a licence",
        brand_ops.activate_licence,
        with_id=True,
    ),
    today_verb(
        "trademark",
        "renewals-due",
        "marks and domains expiring soon",
        brand_ops.renewals_due,
        extra=(arg("--within-days", int, default=90),),
    ),
    period_verb("trademark", "report", "expiries in a period", brand_ops.brand_report),
    period_verb("trademark", "trend", "brand trend vs previous period", brand_ops.brand_trend),
)
