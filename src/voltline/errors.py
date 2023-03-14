"""Typed errors with stable codes and a documented exit-code contract.

Exit codes: 0 answered, 1 negative/partial answer, 2 unusable input or
environment. Every error raised across the CLI boundary is a
:class:`VoltlineError`; unexpected exceptions are bugs and propagate to
the top-level handler, which reports them as exit 2 with error tracking.
"""

from __future__ import annotations


class VoltlineError(Exception):
    """Base class carrying a stable machine-readable code."""

    code = "voltline_error"
    exit_code = 2

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code

    def as_dict(self) -> dict[str, str]:
        return {"error": self.code, "message": self.message}


class ValidationError(VoltlineError):
    """Input failed validation; nothing was written."""

    code = "validation_error"
    exit_code = 2


class UnknownFieldError(ValidationError):
    code = "unknown_field"


class ProtectedFieldError(ValidationError):
    """Operation-owned fields may not be set by callers or imports."""

    code = "protected_field"


class HiddenFieldError(ValidationError):
    code = "hidden_field"


class MissingActorError(ValidationError):
    code = "missing_actor"


class NotFoundError(VoltlineError):
    """The requested record does not exist."""

    code = "not_found"
    exit_code = 1


class ConflictError(VoltlineError):
    """The request conflicts with current state (overlap, duplicate)."""

    code = "conflict"
    exit_code = 1


class StateError(VoltlineError):
    """A state transition is not allowed from the current status."""

    code = "invalid_state"
    exit_code = 1


class ReferenceError_(VoltlineError):
    """A referenced record does not exist or is not usable."""

    code = "bad_reference"
    exit_code = 1


class EnvironmentError_(VoltlineError):
    """The environment is unusable: unreadable file, corrupt database."""

    code = "environment_error"
    exit_code = 2


class PartialError(VoltlineError):
    """Some rows applied, some failed; the answer is partial, not success."""

    code = "partial_failure"
    exit_code = 1
