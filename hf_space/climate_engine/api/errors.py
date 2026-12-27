"""Shared scientific data availability exception (Hard Rule 4)."""

from __future__ import annotations


class ScientificDataUnavailableError(RuntimeError):
    """Raised when required upstream or vault scientific inputs are unavailable.

    Callers at the HTTP boundary should convert this to HTTP 503 with an
    actionable message rather than substituting silent numeric defaults.
    """


class UpstreamRateLimitError(ScientificDataUnavailableError):
    """Raised when an upstream scientific API returns HTTP 429 rate limiting.

    Subclasses ScientificDataUnavailableError for backward compatibility while
    allowing HTTP routers to respond with 429 + Retry-After instead of 503.
    """

    def __init__(
        self,
        message: str,
        retry_after_s: int = 45,
        client_fetch: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.retry_after_s = max(5, int(retry_after_s))
        self.client_fetch = client_fetch
