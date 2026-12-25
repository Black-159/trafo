"""Domain errors. Services raise these; only main.py knows their HTTP status."""

from sqlalchemy.exc import IntegrityError


class DomainError(Exception):
    status_code = 400

    def __init__(self, message: str, values: dict | None = None, **extra: object) -> None:
        """`values` fill the {placeholders} in `message`. The field page translates it first.

        `extra` goes into the JSON answer.
        """
        self.template, self.values = message, values or {}
        self.message = message.format(**values) if values else message
        self.extra = extra
        super().__init__(self.message)


class Unauthorized(DomainError):
    status_code = 401


class NotFound(DomainError):
    status_code = 404


class Conflict(DomainError):
    status_code = 409


class Invalid(DomainError):
    status_code = 422


class TooManyAttempts(DomainError):
    status_code = 429


def violated_constraint(error: IntegrityError) -> str | None:
    diag = getattr(error.orig, "diag", None)
    return getattr(diag, "constraint_name", None)
