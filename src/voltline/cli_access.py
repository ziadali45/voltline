"""Access CLI verbs: credentials, grants and authorization."""

from __future__ import annotations

from voltline.cli_common import (
    CUSTOMER_ID_ARG,
    SITE_ID_ARG,
    STARTS_ON_ARG,
    TODAY_DATE_ARG,
    Verb,
    arg,
    date_arg,
    ts_arg,
)
from voltline.domain import access_ops
from voltline.specs_access import CREDENTIAL_KINDS

ACCESS_VERBS: tuple[Verb, ...] = (
    Verb(
        "access-credential",
        "issue",
        "issue a driver access credential",
        access_ops.issue_credential,
        args=(
            CUSTOMER_ID_ARG,
            arg("--identifier", required=True),
            arg("--kind", required=True, choices=CREDENTIAL_KINDS),
            arg("--expires-on", date_arg, required=True),
            TODAY_DATE_ARG,
            arg("--label"),
        ),
    ),
    Verb(
        "access-credential",
        "block",
        "block an active access credential",
        access_ops.block_credential,
        with_id=True,
    ),
    Verb(
        "access-credential",
        "unblock",
        "unblock an unexpired credential",
        access_ops.unblock_credential,
        with_id=True,
        args=(TODAY_DATE_ARG,),
    ),
    Verb(
        "access-credential",
        "revoke",
        "revoke a credential and its grants",
        access_ops.revoke_credential,
        with_id=True,
    ),
    Verb(
        "access-credential",
        "sweep-expired",
        "expire credentials past expiry",
        access_ops.sweep_expired_credentials,
        args=(TODAY_DATE_ARG,),
    ),
    Verb(
        "access-credential",
        "summary",
        "grant and attempt totals for a credential",
        access_ops.credential_summary,
        with_id=True,
        actor=False,
    ),
    Verb(
        "access-grant",
        "grant",
        "grant a credential access to a site",
        access_ops.grant_site_access,
        args=(
            arg("--access-credential-id", int, required=True),
            SITE_ID_ARG,
            STARTS_ON_ARG,
            arg("--ends-on", date_arg),
            arg("--granted-by"),
        ),
    ),
    Verb(
        "access-grant",
        "suspend",
        "suspend a site access grant",
        access_ops.suspend_access_grant,
        with_id=True,
    ),
    Verb(
        "access-grant",
        "reinstate",
        "reinstate a suspended access grant",
        access_ops.reinstate_access_grant,
        with_id=True,
    ),
    Verb(
        "access-grant",
        "revoke",
        "revoke a site access grant",
        access_ops.revoke_access_grant,
        with_id=True,
    ),
    Verb(
        "access-attempt",
        "authorize",
        "decide and record an access attempt",
        access_ops.authorize_access,
        args=(
            arg("--access-credential-id", int, required=True),
            arg("--charge-point-id", int, required=True),
            arg("--attempted-at", ts_arg, required=True),
        ),
    ),
)
