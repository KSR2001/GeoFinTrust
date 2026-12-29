"""Read-only FastAPI HTTP service sharing the exact CLI JSON contract and auth boundary.

SECURITY BOUNDARY:
- Strictly read-only (GET endpoints only; wired solely to ``CaseReadService`` / ``gft_reader_role``).
- Every request verifies a sealed ``TenantExecutionContext`` token against the server's
  trusted ``TenantContextAuthority`` clock; raw tenant headers/params are never accepted.
- External interactive doc CDNs are disabled (``docs_url=None``, ``redoc_url=None``) so
  the service causes zero unauthorized outbound requests.
- Cross-tenant and missing resource denials share an identical non-disclosing 404 shape.
"""

from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from geofintrust.cases.models import (
    CaseResponse,
    FeedHealthResponse,
    ResolvedQualityFindingResponse,
)
from geofintrust.cases.service import (
    CaseNotFoundError,
    CaseReadService,
    FindingNotFoundError,
)
from geofintrust.policies.demo_pay import DEMO_PAY_V1
from geofintrust.storage.context import (
    TenantContextAuthority,
    TenantExecutionContext,
    UnauthorizedContextError,
)

CONTEXT_HEADER = "X-GFT-Execution-Context"


def create_read_only_app(
    service: CaseReadService,
    authority: TenantContextAuthority,
    *,
    workload_id: str = "WL-READ-SERVICE",
) -> FastAPI:
    """Create a strictly read-only FastAPI application over ``CaseReadService``."""
    app = FastAPI(
        title="GeoFinTrust Read-Only Case Service",
        version="0.1.0.dev0",
        docs_url=None,
        redoc_url=None,
    )

    def require_reader_context(
        x_gft_execution_context: Annotated[
            str | None,
            Header(alias=CONTEXT_HEADER),
        ] = None,
    ) -> TenantExecutionContext:
        if x_gft_execution_context is None:
            raise HTTPException(
                status_code=401,
                detail={
                    "error": "unauthorized",
                    "detail": "Valid reader execution context required",
                },
            )
        try:
            return authority.verify_token(x_gft_execution_context, expected_role="reader")
        except UnauthorizedContextError as exc:
            if "not authorized for" in str(exc):
                raise HTTPException(
                    status_code=403,
                    detail={
                        "error": "forbidden",
                        "detail": "Execution context is not authorized for read-only access",
                    },
                ) from exc
            raise HTTPException(
                status_code=401,
                detail={
                    "error": "unauthorized",
                    "detail": "Valid reader execution context required",
                },
            ) from exc

    @app.get("/v1/cases/{case_id}", response_model=CaseResponse)
    def get_case(
        case_id: str,
        exec_ctx: Annotated[TenantExecutionContext, Depends(require_reader_context)],
        as_of: str | None = Query(default=None),
        policy_revision: str = Query(default=DEMO_PAY_V1.policy_revision),
        trace_id: str | None = Query(default=None),
    ) -> JSONResponse:
        try:
            result = service.get_case(
                exec_ctx,
                case_id=case_id,
                as_of=as_of,
                policy_revision=policy_revision,
                trace_id=trace_id,
                workload_id=workload_id,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={"error": "invalid_request", "detail": str(exc)},
            ) from exc
        except CaseNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "case_unavailable",
                    "detail": "Case not found or not accessible in authorized scope",
                },
            ) from exc
        except UnauthorizedContextError as exc:
            raise HTTPException(
                status_code=401,
                detail={
                    "error": "unauthorized",
                    "detail": "Valid reader execution context required",
                },
            ) from exc
        except SQLAlchemyError as exc:
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "storage_unavailable",
                    "detail": "Read-only storage query unavailable",
                },
            ) from exc
        return JSONResponse(content=result.model_dump(mode="json"))

    @app.get("/v1/health/feeds", response_model=FeedHealthResponse)
    def get_feed_health(
        exec_ctx: Annotated[TenantExecutionContext, Depends(require_reader_context)],
        source: Annotated[list[str] | None, Query()] = None,
        as_of: str | None = Query(default=None),
        policy_revision: str = Query(default=DEMO_PAY_V1.policy_revision),
    ) -> JSONResponse:
        try:
            result = service.get_feed_health(
                exec_ctx,
                sources=source,
                as_of=as_of,
                policy_revision=policy_revision,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={"error": "invalid_request", "detail": str(exc)},
            ) from exc
        except UnauthorizedContextError as exc:
            raise HTTPException(
                status_code=401,
                detail={
                    "error": "unauthorized",
                    "detail": "Valid reader execution context required",
                },
            ) from exc
        except SQLAlchemyError as exc:
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "storage_unavailable",
                    "detail": "Read-only storage query unavailable",
                },
            ) from exc
        return JSONResponse(content=result.model_dump(mode="json"))

    @app.get("/v1/quality-findings/{finding_id}", response_model=ResolvedQualityFindingResponse)
    def resolve_quality_finding(
        finding_id: str,
        exec_ctx: Annotated[TenantExecutionContext, Depends(require_reader_context)],
    ) -> JSONResponse:
        try:
            result = service.resolve_quality_finding(exec_ctx, finding_id=finding_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={"error": "invalid_request", "detail": str(exc)},
            ) from exc
        except FindingNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "finding_unavailable",
                    "detail": "Quality finding not found or not accessible in authorized scope",
                },
            ) from exc
        except UnauthorizedContextError as exc:
            raise HTTPException(
                status_code=401,
                detail={
                    "error": "unauthorized",
                    "detail": "Valid reader execution context required",
                },
            ) from exc
        except SQLAlchemyError as exc:
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "storage_unavailable",
                    "detail": "Read-only storage query unavailable",
                },
            ) from exc
        return JSONResponse(content=result.model_dump(mode="json"))

    return app
