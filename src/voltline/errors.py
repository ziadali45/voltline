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


class UnknownFieldError(ValidationError):
    code = "unknown_field"


class ProtectedFieldError(ValidationError):
    """Operation-owned fields may not be set by callers or imports."""

    code = "protected_field"


class HiddenFieldError(ValidationError):
    code = "hidden_field"


class MissingActorError(ValidationError):
    code = "missing_actor"


class NegativeAnswerError(VoltlineError):
    """The request was understood; the answer is no (exit 1)."""

    exit_code = 1


class NotFoundError(NegativeAnswerError):
    """The requested record does not exist."""

    code = "not_found"


class ConflictError(NegativeAnswerError):
    """The request conflicts with current state (overlap, duplicate)."""

    code = "conflict"


class StateError(NegativeAnswerError):
    """A state transition is not allowed from the current status."""

    code = "invalid_state"


class ReferenceError_(NegativeAnswerError):
    """A referenced record does not exist or is not usable."""

    code = "bad_reference"


class EnvironmentError_(VoltlineError):
    """The environment is unusable: unreadable file, corrupt database."""

    code = "environment_error"


class PartialError(NegativeAnswerError):
    """Some rows applied, some failed; the answer is partial, not success."""

    code = "partial_failure"
