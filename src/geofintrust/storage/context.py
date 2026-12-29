"""Trusted server-issued tenant execution context boundary for repository operations."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from geofintrust.contracts.common import ContractModel, OpaqueRef, TenantId, UtcInstant

RoleScope = Literal["ingest", "reader", "config", "eval"]
ClockFn = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _require_utc(ts: datetime, label: str) -> datetime:
    if not isinstance(ts, datetime) or ts.tzinfo is None or ts.utcoffset() != timedelta(0):
        raise ValueError(f"{label} must be a timezone-aware UTC datetime")
    return ts.astimezone(UTC)


class UnauthorizedContextError(PermissionError):
    """Raised when a repository call presents an unverified, wrong-role or expired context."""


class CrossTenantContextError(PermissionError):
    """Raised when payload/operation tenant scope disagrees with the verified execution context."""


class TenantExecutionContext(ContractModel):
    """Immutable, server-sealed execution capability for tenant-scoped storage access."""

    context_id: str = Field(min_length=6, max_length=64)
    tenant_id: TenantId
    principal_id: OpaqueRef
    role_scope: RoleScope
    purpose: str = Field(min_length=3, max_length=128)
    issued_at: UtcInstant
    expires_at: UtcInstant
    seal: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def _check_window(self) -> TenantExecutionContext:
        if self.expires_at <= self.issued_at:
            raise ValueError("expires_at must be later than issued_at")
        return self


MAX_CONTEXT_TOKEN_BYTES = 4096


def encode_execution_context(ctx: TenantExecutionContext) -> str:
    """Serialize a sealed TenantExecutionContext into a bounded URL-safe token."""
    if not isinstance(ctx, TenantExecutionContext):
        raise TypeError("encode_execution_context requires a TenantExecutionContext")
    raw = ctx.model_dump_json().encode("utf-8")
    token = base64.urlsafe_b64encode(raw).decode("ascii")
    if len(token.encode("ascii")) > MAX_CONTEXT_TOKEN_BYTES:
        raise ValueError("Serialized execution context exceeds maximum token size")
    return token


def decode_execution_context(token: str) -> TenantExecutionContext:
    """Decode a bounded URL-safe token into an unverified TenantExecutionContext.

    Callers MUST verify the decoded context with ``TenantContextAuthority.verify``
    before authorizing any operation.
    """
    if not isinstance(token, str) or not token.strip():
        raise UnauthorizedContextError("Missing execution context token")
    stripped = token.strip()
    if len(stripped.encode("utf-8")) > MAX_CONTEXT_TOKEN_BYTES:
        raise UnauthorizedContextError("Execution context token exceeds size limit")
    try:
        raw = base64.urlsafe_b64decode(stripped.encode("ascii"))
        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise UnauthorizedContextError("Malformed execution context token")
        return TenantExecutionContext.model_validate(parsed)
    except UnauthorizedContextError:
        raise
    except (ValueError, UnicodeError, binascii.Error, ValidationError) as exc:
        raise UnauthorizedContextError("Malformed execution context token") from exc


class TenantContextAuthority:
    """Server-side issuer and verifier for HMAC-SHA256 sealed TenantExecutionContext objects.

    Authorization validity is always evaluated against this authority's trusted current
    execution clock (defaulting to system UTC or an independently injected deterministic
    clock in controlled tests), never against caller-supplied domain timestamps.
    """

    def __init__(
        self,
        signing_key: bytes | None = None,
        *,
        clock: ClockFn | None = None,
    ) -> None:
        key = signing_key if signing_key is not None else secrets.token_bytes(32)
        if not isinstance(key, bytes) or len(key) < 32:
            raise ValueError("signing_key must be at least 32 random bytes")
        if clock is not None and not callable(clock):
            raise TypeError("clock must be a callable returning a UTC datetime")
        self._key = key
        self._clock: ClockFn = clock if clock is not None else _utc_now

    def current_time(self) -> datetime:
        """Return the trusted current UTC execution clock timestamp."""
        return _require_utc(self._clock(), "authorization clock")

    def _compute_seal(
        self,
        *,
        context_id: str,
        tenant_id: str,
        principal_id: str,
        role_scope: RoleScope,
        purpose: str,
        issued_at: datetime,
        expires_at: datetime,
    ) -> str:
        canonical = json.dumps(
            {
                "context_id": context_id,
                "tenant_id": tenant_id,
                "principal_id": principal_id,
                "role_scope": role_scope,
                "purpose": purpose,
                "issued_at": issued_at.astimezone(UTC).isoformat(),
                "expires_at": expires_at.astimezone(UTC).isoformat(),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hmac.new(self._key, canonical, hashlib.sha256).hexdigest()

    def issue(
        self,
        *,
        tenant_id: str,
        principal_id: str,
        role_scope: RoleScope,
        purpose: str,
        issued_at: datetime | None = None,
        ttl_seconds: int = 900,
    ) -> TenantExecutionContext:
        if ttl_seconds <= 0 or ttl_seconds > 86_400:
            raise ValueError("ttl_seconds must be between 1 and 86400")
        now = self.current_time() if issued_at is None else _require_utc(issued_at, "issued_at")
        exp = now + timedelta(seconds=ttl_seconds)
        ctx_id = "CTX-" + uuid.uuid4().hex[:12].upper()
        seal = self._compute_seal(
            context_id=ctx_id,
            tenant_id=tenant_id,
            principal_id=principal_id,
            role_scope=role_scope,
            purpose=purpose,
            issued_at=now,
            expires_at=exp,
        )
        return TenantExecutionContext(
            context_id=ctx_id,
            tenant_id=tenant_id,
            principal_id=principal_id,
            role_scope=role_scope,
            purpose=purpose,
            issued_at=now,
            expires_at=exp,
            seal=seal,
        )

    def verify(
        self,
        ctx: TenantExecutionContext,
        *,
        expected_role: RoleScope,
    ) -> TenantExecutionContext:
        if not isinstance(ctx, TenantExecutionContext):
            raise UnauthorizedContextError("Repository operations require a sealed TenantExecutionContext")
        expected_seal = self._compute_seal(
            context_id=ctx.context_id,
            tenant_id=ctx.tenant_id,
            principal_id=ctx.principal_id,
            role_scope=ctx.role_scope,
            purpose=ctx.purpose,
            issued_at=ctx.issued_at,
            expires_at=ctx.expires_at,
        )
        if not hmac.compare_digest(ctx.seal, expected_seal):
            raise UnauthorizedContextError("Invalid or forged tenant execution context seal")
        if ctx.role_scope != expected_role:
            raise UnauthorizedContextError(
                f"Context role_scope '{ctx.role_scope}' is not authorized for '{expected_role}'"
            )
        check_time = self.current_time()
        if check_time < ctx.issued_at or check_time >= ctx.expires_at:
            raise UnauthorizedContextError("Tenant execution context is expired or not yet active")
        return ctx

    def verify_token(
        self,
        token: str,
        *,
        expected_role: RoleScope,
    ) -> TenantExecutionContext:
        """Decode and verify a serialized execution context token against the trusted clock."""
        ctx = decode_execution_context(token)
        return self.verify(ctx, expected_role=expected_role)
