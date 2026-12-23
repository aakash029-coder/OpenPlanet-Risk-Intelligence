"""Shared scientific data availability exception (Hard Rule 4)."""

from __future__ import annotations


class ScientificDataUnavailableError(RuntimeError):
    """Raised when required upstream or vault scientific inputs are unavailable.

    Callers at the HTTP boundary should convert this to HTTP 503 with an
    actionable message rather than substituting silent numeric defaults.
    """
