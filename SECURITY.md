# Security

## Model

Voltline is a local operations tool. The database file is the trust
boundary: anyone who can write it can change records, so protect it
with filesystem permissions (created `0600` on POSIX; on Windows use
NTFS ACLs — POSIX mode bits do not exist there and Voltline does not
pretend otherwise). Backups and exports get the same `0600` treatment
on POSIX.

## Actors are attribution, not authentication

Every mutation requires a non-blank `--actor` and writes it to the
audit trail in the same transaction. The actor string is **attribution
for audit**, not proof of identity: Voltline does not authenticate CLI
users. Run it under OS accounts you trust, and treat the audit trail as
"who the operator said they were". API keys (below) are the credential
surface for integrations.

## API keys

Keys are generated with `secrets.token_urlsafe(32)` (256 bits of
entropy), shown exactly once at issue, and stored only as SHA-256
hashes. The digest is unsalted by design: salting and stretching
defend low-entropy passwords, and a random 256-bit token has no
dictionary to defend against — the digest itself is the lookup
index. The hash column is a hidden spec field: it is never rendered
by record commands, never included in JSON exports, and never
written to the audit trail. Verification honours expiry and scopes
(`read`, `charge`, `reserve`, `admin`; admin implies the rest), and
keys can be revoked. There is no way to recover a lost secret —
revoke and reissue.

## Input handling

- All SQL values are bound parameters; identifiers pass a closed
  allowlist derived from the entity specs (`schema.ident`).
- Validation is spec-driven and loud: unknown, hidden and protected
  fields, out-of-range numbers, bad enums, naive timestamps and
  fractional cents are refused with typed errors. Nothing is clamped,
  zeroed or silently skipped.
- LIKE searches escape `%`, `_` and `\`.
- Transfer import validates against a JSON Schema derived from the
  specs and refuses hidden/operation-owned fields by name.
- Restore verifies integrity, schema version and foreign keys before
  replacing anything, and refuses corrupt backups.

## Secrets and egress

No secrets are stored in the repository or database besides API key
hashes. `SENTRY_DSN` is read from the environment only; without it,
error tracking is off and nothing is sent anywhere. There is no
telemetry or network client. See docs/DATA.md for the full egress list.

## Reporting

Report suspected vulnerabilities privately to the maintainers with a
reproduction against a scratch database. Do not include production
databases, backups or API key secrets in reports.
