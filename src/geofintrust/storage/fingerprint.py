"""Deterministic canonical payload fingerprinting for idempotent replay and conflict checks."""

from __future__ import annotations

import hashlib
import json

from geofintrust.contracts.ingestion import ObservableEvent

_DELIVERY_FIELDS = frozenset({"received_at", "available_at"})


def canonical_payload_sha256(record: ObservableEvent) -> str:
    """Compute a stable SHA-256 digest over logical event content.

    Delivery-time metadata (``received_at``, ``available_at``) is intentionally
    excluded so identical retries arriving later match the original logical
    event, whereas any mutation to logical event attributes triggers a conflict.
    """
    payload = record.model_dump(mode="json")
    logical = {k: v for k, v in payload.items() if k not in _DELIVERY_FIELDS}
    encoded = json.dumps(logical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
