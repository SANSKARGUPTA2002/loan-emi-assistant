"""Exception types raised by the mock back-end and the tool layer.

Every failure the assistant can report to the user maps to one of these
classes, so the dialogue manager never has to guess what went wrong.
"""
from __future__ import annotations


class BackendError(Exception):
    """Base class for all mock-service failures."""

    code = "backend_error"


class ServiceUnavailable(BackendError):
    """The (mock) service did not respond. Nothing was changed."""

    code = "service_unavailable"


class RecordNotFound(BackendError):
    """A lookup found no matching record (e.g. unknown application ID)."""

    code = "record_not_found"


class InvalidRequest(BackendError):
    """The request violated a business rule or argument contract."""

    code = "invalid_request"


class ConfirmationRequired(BackendError):
    """A write tool was called without the user's explicit confirmation."""

    code = "confirmation_required"
