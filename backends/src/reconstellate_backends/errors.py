"""Shared exceptions for optional computational backend adapters."""


class BackendUnavailableError(RuntimeError):
    """Raised when an optional native backend is not installed."""


class BackendCancelledError(RuntimeError):
    """Raised at a cooperative checkpoint after cancellation was requested."""
