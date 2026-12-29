"""Common v1 contract primitives, strict UTC/currency validators and secret guards."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
)
from pydantic_core import PydanticCustomError

SCHEMA_VERSION_V1 = "1.0"
MAX_PAYLOAD_BYTES = 32_768
MAX_MINOR_AMOUNT = 10**14

ALLOWED_CURRENCIES: frozenset[str] = frozenset(
    {
        "AUD",
        "CAD",
        "CHF",
        "DKK",
        "EUR",
        "GBP",
        "JPY",
        "NOK",
        "PLN",
        "SEK",
        "SGD",
        "USD",
    }
)

FORBIDDEN_SECRET_KEYS: frozenset[str] = frozenset(
    {
        "access_token",
        "api_key",
        "apikey",
        "auth_header",
        "auth_token",
        "authorization",
        "bearer",
        "bearer_token",
        "card_number",
        "client_secret",
        "cookie",
        "cvc",
        "cvv",
        "id_token",
        "otp",
        "pan",
        "passcode",
        "passwd",
        "password",
        "pin",
        "private_key",
        "raw_prompt",
        "raw_response",
        "raw_token",
        "refresh_token",
        "secret",
        "secret_key",
        "session_secret",
        "session_token",
        "token",
        "totp",
    }
)

_UTC_ISO_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)$"
)
_JWT_VALUE_RE = re.compile(r"^eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}$")
_BEARER_VALUE_RE = re.compile(r"^\s*Bearer\s+\S{8,}", re.IGNORECASE)
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")


class SecretFieldError(ValueError):
    """Raised when a secret key or credential-shaped value appears in a contract payload."""


def _parse_utc_instant(value: Any) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("Timestamp must be timezone-aware UTC")
        return value.astimezone(UTC)
    if isinstance(value, str):
        if not _UTC_ISO_RE.fullmatch(value):
            raise ValueError("Timestamp string must be strict ISO-8601 UTC (Z or +00:00)")
        normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
        return datetime.fromisoformat(normalized).astimezone(UTC)
    raise ValueError("Timestamp must be a UTC datetime or ISO-8601 UTC string")


def _validate_currency(value: Any) -> str:
    if not isinstance(value, str) or value not in ALLOWED_CURRENCIES:
        raise ValueError("Ambiguous or unsupported currency code; require explicit ISO-4217 code")
    return value


def _normalize_key(key: str) -> str:
    return re.sub(r"[\s-]+", "_", key.strip().lower())


def assert_no_secret_fields(payload: Any) -> None:
    """Recursively reject forbidden secret keys and credential-shaped strings.

    Never echoes untrusted keys or secret values in raised exceptions.
    """
    if isinstance(payload, Mapping):
        for raw_key, val in payload.items():
            key = _normalize_key(str(raw_key))
            if key in FORBIDDEN_SECRET_KEYS or key.endswith(("_secret", "_password", "_token")):
                raise SecretFieldError("Forbidden secret field name detected")
            assert_no_secret_fields(val)
    elif isinstance(payload, (list, tuple, set)):
        for item in payload:
            assert_no_secret_fields(item)
    elif isinstance(payload, str) and (
        _JWT_VALUE_RE.fullmatch(payload.strip())
        or _BEARER_VALUE_RE.match(payload)
        or _PRIVATE_KEY_RE.search(payload)
    ):
        raise SecretFieldError("Credential-shaped value detected")


def freeze_scalar_attrs(value: Any) -> MappingProxyType[str, str | int | float | bool | None]:
    """Validate and deeply freeze an event attribute mapping via MappingProxyType."""
    if not isinstance(value, Mapping):
        raise PydanticCustomError("mapping_type", "attrs must be a mapping")
    if len(value) > 32:
        raise ValueError("attrs cannot exceed 32 entries")
    copied: dict[str, str | int | float | bool | None] = {}
    for k, v in value.items():
        if not isinstance(k, str) or not (1 <= len(k) <= 64):
            raise ValueError("attrs keys must be non-empty strings up to 64 characters")
        if v is not None and not isinstance(v, (str, int, float, bool)):
            raise ValueError("attrs values must be immutable scalar values")
        copied[k] = v
    return MappingProxyType(copied)


def serialize_attr_map(value: Mapping[str, Any]) -> dict[str, Any]:
    return dict(value)


def is_visible_at_cutoff(
    occurred_at: datetime,
    available_at: datetime,
    decision_at: datetime,
) -> bool:
    """Point-in-time visibility predicate: event occurred and was available by cutoff."""
    return occurred_at <= decision_at and available_at <= decision_at


def _to_immutable_tuple(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return value


UtcInstant = Annotated[datetime, BeforeValidator(_parse_utc_instant)]
CurrencyCode = Annotated[str, AfterValidator(_validate_currency)]
PositiveMinorAmount = Annotated[int, Field(gt=0, le=MAX_MINOR_AMOUNT)]

TenantId = Annotated[str, Field(min_length=2, max_length=64, pattern=r"^[A-Z0-9][A-Z0-9_-]*$")]
SourceId = Annotated[str, Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9._-]*$")]
OpaqueRef = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")]
EvidenceId = Annotated[str, Field(min_length=2, max_length=64, pattern=r"^[A-Z0-9][A-Z0-9_-]*$")]
TraceId = Annotated[str, Field(min_length=2, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")]
PolicyRevision = Annotated[str, Field(min_length=3, max_length=64, pattern=r"^[A-Z0-9][A-Z0-9_-]*@[0-9]+$")]
ImmutableEvidenceIds = Annotated[tuple[EvidenceId, ...], BeforeValidator(_to_immutable_tuple)]
ImmutableStrTuple = Annotated[tuple[str, ...], BeforeValidator(_to_immutable_tuple)]
ImmutableScalarAttrs = Annotated[
    MappingProxyType,
    BeforeValidator(freeze_scalar_attrs),
    PlainSerializer(serialize_attr_map, return_type=dict[str, Any]),
]


class ContractModel(BaseModel):
    """Strict, immutable base model for all GeoFinTrust v1 contracts."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        arbitrary_types_allowed=True,
    )
