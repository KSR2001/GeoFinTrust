"""Scoped, local-only FastAPI HTTP interface for Phase 17 inference (Acceptance Test T08).

SECURITY BOUNDARY:
- Requires a verified ``TenantExecutionContext`` token (``reader`` role) on every
  ``/v1/inference/*`` endpoint BEFORE request body validation (401/403 always precedes 422);
  raw tenant query/header parameters are never trusted.
- Disables external interactive docs (``docs_url=None``, ``redoc_url=None``) and sets
  ``Cache-Control: no-store`` on ALL responses (including error responses).
- Rejects non-finite JSON values, incompatible feature schema versions (HTTP 422 at the
  request contract boundary), and forbidden secret fields without echoing values.
- Never silently coerces unavailable or corrupt states to HTTP 200 low-risk; returns HTTP 503
  with the explicit ``unavailable_fail_closed`` ``InferencePredictionReceipt``.
- Imports zero PyTorch, NumPy, pickle, or SQLAlchemy modules at package import time.
"""

import json
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import Field, model_validator

from geofintrust.contracts.common import (
    ContractModel,
    OpaqueRef,
    SecretFieldError,
    assert_no_secret_fields,
)
from geofintrust.features.models import PointInTimeFeatureVector
from geofintrust.inference.loader import (
    _reject_duplicate_keys,
    _reject_non_finite_json,
)
from geofintrust.inference.models import (
    InferencePredictionReceipt,
    InferenceServiceHealth,
)
from geofintrust.inference.service import LocalInferenceService

if TYPE_CHECKING:
    from geofintrust.storage.context import TenantContextAuthority

CONTEXT_HEADER = "X-GFT-Execution-Context"
DEGRADED_REASON_REGEX = r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$"


# One flat feature vector is a few KiB, even with all optional fields present.
_MAX_SCORE_BODY_BYTES = 64 * 1024


class ScoreFeatureRequest(ContractModel):
    """Scoped single-event feature scoring request."""

    feature_vector: PointInTimeFeatureVector
    trace_id: OpaqueRef | None = None
    feed_degraded: bool = False
    degraded_reason: str | None = Field(default=None, pattern=DEGRADED_REASON_REGEX)

    @model_validator(mode="after")
    def _check_hygiene(self) -> "ScoreFeatureRequest":
        try:
            assert_no_secret_fields(self.model_dump(mode="json"))
        except SecretFieldError as exc:
            raise ValueError("Forbidden secret-like field rejected") from exc
        return self


def create_local_inference_app(
    service: LocalInferenceService,
    authority: "TenantContextAuthority",
) -> FastAPI:
    """Create a local-only, fail-closed FastAPI application over ``LocalInferenceService``."""
    app = FastAPI(
        title="GeoFinTrust Local Inference Worker (Synthetic Lab)",
        version="0.1.0.dev0",
        docs_url=None,
        redoc_url=None,
    )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request,
        _exc: RequestValidationError,
    ) -> JSONResponse:
        # Never echo untrusted input values (may contain NaN or secret-like strings)
        return JSONResponse(
            status_code=422,
            content={
                "detail": {
                    "error": "invalid_request",
                    "detail": "Request failed schema, finite-value, or hygiene validation",
                }
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.middleware("http")
    async def enforce_context_and_no_store(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if request.url.path.startswith("/v1/inference/"):
            token = request.headers.get(CONTEXT_HEADER)
            if token is None or len(request.headers.getlist(CONTEXT_HEADER)) != 1:
                return JSONResponse(
                    status_code=401,
                    content={
                        "detail": {
                            "error": "unauthorized",
                            "detail": "Valid reader execution context required",
                        }
                    },
                    headers={"Cache-Control": "no-store"},
                )
            try:
                exec_ctx = authority.verify_token(token, expected_role="reader")
            except Exception as exc:
                if type(exc).__name__ == "UnauthorizedContextError":
                    if "not authorized for" in str(exc):
                        return JSONResponse(
                            status_code=403,
                            content={
                                "detail": {
                                    "error": "forbidden",
                                    "detail": "Execution context is not authorized for inference access",
                                }
                            },
                            headers={"Cache-Control": "no-store"},
                        )
                    return JSONResponse(
                        status_code=401,
                        content={
                            "detail": {
                                "error": "unauthorized",
                                "detail": "Valid reader execution context required",
                            }
                        },
                        headers={"Cache-Control": "no-store"},
                    )
                raise
            request.state.exec_ctx = exec_ctx

        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/v1/inference/health", response_model=InferenceServiceHealth)
    def get_health(_request: Request) -> JSONResponse:
        status_obj = service.health()
        http_code = 200 if status_obj.status in ("ready", "degraded") else 503
        return JSONResponse(
            status_code=http_code,
            content=status_obj.model_dump(mode="json"),
        )

    async def read_bounded_score(request: Request) -> ScoreFeatureRequest:
        # Context middleware runs first. Count actual bytes, including chunked requests.
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > _MAX_SCORE_BODY_BYTES:
                raise HTTPException(status_code=413, detail="Score request exceeds size limit")
            raw.extend(chunk)
        try:
            payload = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_reject_duplicate_keys,
                parse_constant=_reject_non_finite_json,
            )
            return ScoreFeatureRequest.model_validate(payload)
        except (ValueError, RecursionError, OverflowError) as exc:
            raise RequestValidationError([]) from exc

    @app.post("/v1/inference/score", response_model=InferencePredictionReceipt)
    def score_feature(
        request: Request,
        body: Annotated[ScoreFeatureRequest, Depends(read_bounded_score)],
    ) -> JSONResponse:
        exec_ctx: Any = getattr(request.state, "exec_ctx", None)
        if exec_ctx is None:
            raise HTTPException(
                status_code=401,
                detail={
                    "error": "unauthorized",
                    "detail": "Valid reader execution context required",
                },
            )
        if body.feature_vector.tenant_id != exec_ctx.tenant_id:
            raise HTTPException(
                status_code=403,
                detail={
                    "error": "tenant_scope_mismatch",
                    "detail": "Feature vector tenant_id does not match authorized execution context",
                },
            )
        receipt = service.score_feature_vector(
            body.feature_vector,
            expected_tenant_id=exec_ctx.tenant_id,
            trace_id=body.trace_id,
            feed_degraded=body.feed_degraded,
            degraded_reason=body.degraded_reason,
        )
        http_code = 503 if receipt.score_status == "unavailable" else 200
        return JSONResponse(
            status_code=http_code,
            content=receipt.model_dump(mode="json"),
        )

    return app


__all__ = [
    "CONTEXT_HEADER",
    "ScoreFeatureRequest",
    "create_local_inference_app",
]
