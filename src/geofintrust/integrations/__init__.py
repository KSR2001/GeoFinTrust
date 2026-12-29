"""Read-only HTTP integration surface for the Phase 04 vertical slice."""

from geofintrust.integrations.http_app import CONTEXT_HEADER, create_read_only_app

__all__ = [
    "CONTEXT_HEADER",
    "create_read_only_app",
]
