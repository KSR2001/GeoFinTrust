"""Read-only Phase 10 investigation dashboard FastAPI router and standalone offline renderer.

OFFLINE & SECURITY GUARANTEES:
- Strictly read-only (`GET` endpoints only; wired solely to ``DashboardService`` / ``gft_reader_role``).
- Every case, queue, replay, and export endpoint verifies a sealed ``X-GFT-Execution-Context``
  header for the ``reader`` role and returns ``Cache-Control: no-store``.
- Enforces strict offline CSP (``default-src 'none'; script-src 'self'; style-src 'self'; ...``),
  zero third-party tile servers, zero external CDNs, zero remote fonts, and disabled API docs.
- Supports both authenticated HTTP serving and self-contained offline HTML export.
"""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy.exc import SQLAlchemyError

from geofintrust.cases.service import CaseNotFoundError, CaseReadService
from geofintrust.dashboard.models import (
    SYNTHETIC_DATA_BANNER,
    DashboardCaseQueueItem,
    DashboardReplayBundle,
    DashboardSnapshotState,
    MinimalCaseExport,
)
from geofintrust.dashboard.service import DashboardService, queue_item_for_case
from geofintrust.geography.repository import (
    DatasetVersionNotFoundError,
    NoActiveDatasetError,
)
from geofintrust.geography.service import GeographyService
from geofintrust.geography.viewer import STRICT_OFFLINE_CSP, create_geography_router
from geofintrust.integrations.http_app import CONTEXT_HEADER, create_read_only_app
from geofintrust.policies.demo_pay import DEMO_PAY_V1
from geofintrust.storage.context import (
    TenantContextAuthority,
    TenantExecutionContext,
    UnauthorizedContextError,
)

DASHBOARD_ASSETS_DIR = Path(__file__).resolve().parent / "assets"

_DASHBOARD_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>GeoFinTrust Phase 10 — Map, Timeline &amp; Investigation Demonstration</title>
  {style_tag}
</head>
<body data-gft-dashboard-ready="false">
  <div class="gft-synthetic-banner" role="status" aria-live="polite" id="gft-synthetic-banner">
    """ + SYNTHETIC_DATA_BANNER + """
  </div>

  <header class="gft-header">
    <div class="gft-title-group">
      <h1>GeoFinTrust Phase 10 · Map, Timeline &amp; Case Investigation</h1>
      <p class="gft-subtitle">Two-cutoff replay (T05) · Deterministic rules (DEMO-PAY@1) · Coarse role-filtered local geography</p>
    </div>
    <div class="gft-badges">
      <span class="gft-badge gft-badge-offline" id="gft-offline-status">Local assets only · 0 external tiles</span>
      <span class="gft-badge gft-badge-policy" id="gft-policy-status" role="status" hidden></span>
      <span class="gft-badge gft-badge-synthetic">Synthetic Data Only</span>
      <span class="gft-badge gft-badge-readonly" id="gft-mode-badge">Read-Only · Actions: none</span>
    </div>
  </header>

  <main class="gft-layout">
    <!-- Left Sidebar: Case Queue, Permissions, Layers & Visual Legend -->
    <aside class="gft-card" aria-label="Case queue, permissions and map legend">
      <h2>Case Queue</h2>
      <div class="gft-sort-row">
        <label for="gft-case-sort">Sort by</label>
        <select id="gft-case-sort" class="gft-select" aria-label="Sort cases by">
          <option value="time">Time (newest first)</option>
          <option value="severity">Severity (highest first)</option>
          <option value="evidence_quality">Evidence Quality (lowest first)</option>
        </select>
      </div>
      <div class="gft-case-list" id="gft-case-list" role="list" aria-label="Synthetic investigation cases"></div>

      <h3>User Permissions &amp; Session</h3>
      <div class="gft-status-box" id="gft-permissions-box" role="status">Checking reader access…</div>
      <button type="button" class="gft-btn gft-btn-danger" id="btn-logout-clear">
        Log Out &amp; Clear View State
      </button>

      <h3>Map Layers</h3>
      <div class="gft-layer-toggles">
        <label><input type="checkbox" id="toggle-boundaries" checked> Administrative Boundaries (NRW DVG2)</label>
        <label><input type="checkbox" id="toggle-roads" checked> Regional Road Graph (OSM ODbL)</label>
        <label><input type="checkbox" id="toggle-places" checked> Public Places (OSM ODbL)</label>
        <label><input type="checkbox" id="toggle-physical" checked> Physical Observations &amp; Uncertainty</label>
        <label><input type="checkbox" id="toggle-network" checked> Network Endpoints (Ref Only)</label>
        <label><input type="checkbox" id="toggle-relations" checked> Dashed Observation Relations</label>
      </div>

      <h3>Visual Legend (Shape &amp; Text)</h3>
      <div class="gft-legend">
        <div class="gft-legend-item"><span class="gft-swatch gft-swatch-circle"></span> Physical observation estimate (coarse circle)</div>
        <div class="gft-legend-item"><span class="gft-swatch gft-swatch-uncertainty"></span> Physical uncertainty radius (dashed ring)</div>
        <div class="gft-legend-item"><span class="gft-swatch gft-swatch-diamond"></span> Network endpoint (diamond — NOT physical presence)</div>
        <div class="gft-legend-item"><span class="gft-swatch gft-swatch-dashed"></span> Dashed relation (NEVER an observed customer flight)</div>
        <div class="gft-legend-item"><span class="gft-swatch gft-swatch-place"></span> Public landmark reference</div>
      </div>
    </aside>

    <!-- Center Stage: Map, Table Alternative & Replay Time Slider -->
    <section class="gft-center-column" aria-label="Interactive offline map and timeline replay">
      <div class="gft-map-stage">
        <div class="gft-map-toolbar">
          <span id="gft-map-meta">Loading local geographical context…</span>
          <div class="gft-toolbar-actions">
            <button type="button" class="gft-btn" id="btn-toggle-table" aria-pressed="false">
              Table Alternative
            </button>
            <button type="button" class="gft-btn" id="btn-zoom-in" aria-label="Zoom in">+</button>
            <button type="button" class="gft-btn" id="btn-zoom-out" aria-label="Zoom out">-</button>
            <button type="button" class="gft-btn" id="btn-zoom-reset" aria-label="Reset zoom">Reset</button>
          </div>
        </div>
        <div class="gft-svg-wrap" id="gft-svg-wrap">
          <svg id="gft-map-svg" viewBox="0 0 900 560" role="img" tabindex="0" aria-label="Coarse offline map of Münster-Dortmund corridor and case observations"></svg>
          <div class="gft-attribution-bar" id="gft-attribution-bar">Attribution loading…</div>
        </div>
        <div class="gft-table-alt" id="gft-map-table-wrap" hidden>
          <h3>Accessible Map Feature Table</h3>
          <table class="gft-table" aria-label="Tabular alternative for plotted map features">
            <thead>
              <tr><th>Evidence ID</th><th>Type</th><th>Label</th><th>Coarse Lat, Lon</th><th>Confidence / Radius</th><th>Physical?</th></tr>
            </thead>
            <tbody id="gft-map-table-body"></tbody>
          </table>
        </div>
      </div>

      <!-- International Network Inset -->
      <div class="gft-card gft-inset-card" aria-label="International network reference inset">
        <h3>International Network Endpoints (Reference Inset — Not Physical Travel)</h3>
        <div id="gft-international-inset" class="gft-status-box">None observed at this cutoff.</div>
      </div>

      <!-- T05 Two-Cutoff Replay Controls & Time Slider -->
      <div class="gft-card" aria-label="Case timeline replay controls">
        <div class="gft-replay-header">
          <h2>Timeline Replay &amp; Time Slider (T05)</h2>
          <span class="gft-cutoff-pill" id="gft-cutoff-display">Cutoff: —</span>
        </div>
        <div class="gft-replay-controls">
          <button type="button" class="gft-btn" id="btn-replay-play" aria-pressed="false">Play</button>
          <button type="button" class="gft-btn" id="btn-replay-pause">Pause</button>
          <button type="button" class="gft-btn" id="btn-replay-prev">Prev</button>
          <button type="button" class="gft-btn" id="btn-replay-next">Next</button>
          <button type="button" class="gft-btn gft-btn-accent" id="btn-snap-1">Snapshot 1</button>
          <button type="button" class="gft-btn gft-btn-accent" id="btn-snap-2">Snapshot 2</button>
        </div>
        <div class="gft-slider-wrap">
          <label for="gft-time-slider" class="gft-slider-label">Point-in-time cutoff</label>
          <input type="range" id="gft-time-slider" min="0" max="1" step="1" value="0" aria-label="Replay cutoff time slider">
        </div>
        <div class="gft-status-box" id="gft-diff-summary-box">Snapshot comparison loading…</div>

        <h3>Explicit Source Completeness Watermarks</h3>
        <table class="gft-table" aria-label="Per-source completeness watermarks at active cutoff">
          <thead>
            <tr><th>Source</th><th>Status</th><th>Complete Through (UTC)</th><th>Confirmed At</th><th>Covers Cutoff?</th></tr>
          </thead>
          <tbody id="gft-watermarks-body"></tbody>
        </table>
      </div>
    </section>

    <!-- Right Inspector: Chronological Evidence, Transfer, VPN, Controls & Export -->
    <aside class="gft-card" aria-label="Case inspector, evidence timeline and runbook">
      <div class="gft-inspector-top">
        <h2 id="gft-case-title">Case Inspector</h2>
        <button type="button" class="gft-btn gft-btn-accent" id="btn-export-case">
          Export Minimal Case
        </button>
      </div>

      <h3>Chronological Evidence List (Select Event)</h3>
      <div class="gft-event-list" id="gft-event-list" role="listbox" aria-label="Chronological evidence events"></div>

      <h3>Selected Evidence &amp; Transfer Inspector</h3>
      <div class="gft-status-box" id="gft-selected-event-box">Select any event or transfer from the list above.</div>

      <h3>Why a Customer May Be Using a VPN</h3>
      <div class="gft-status-box gft-vpn-box" id="gft-vpn-context-box">Loading uncertainty guidance…</div>

      <h3>Controls &amp; Unresolved Gaps</h3>
      <div id="gft-controls-list" class="gft-stack"></div>
      <div id="gft-gaps-list" class="gft-stack"></div>

      <h3>Missing / Unestablished Geographic Evidence</h3>
      <div class="gft-status-box gft-status-missing" id="gft-missing-geo-box">Loading…</div>

      <h3>Linked Runbook &amp; Next Steps</h3>
      <div class="gft-status-box" id="gft-runbook-box">Loading…</div>

      <h3>Inference Sources (Deterministic Only)</h3>
      <div class="gft-stack" id="gft-inference-sources-box"></div>

      <div id="gft-export-preview-wrap" hidden>
        <h3>Minimal Case Export Receipt</h3>
        <pre class="gft-export-pre" id="gft-export-preview"></pre>
      </div>
    </aside>
  </main>

  <footer class="gft-footer">
    <span>GeoFinTrust Phase 10 · Offline Analyst Demonstration · Apache-2.0 source code · Regional geography licences preserved</span>
    <span>Zero external tiles · Zero external CDNs · Synthetic data only · Human owners retain consequential decisions</span>
  </footer>

  {embedded_payload_tag}
  {script_tag}
</body>
</html>
"""


def render_dashboard_html() -> str:
    """Render the local-asset HTML shell served at ``GET /v1/dashboard``."""
    return _DASHBOARD_HTML_TEMPLATE.format(
        style_tag='<link rel="stylesheet" href="/v1/dashboard/assets/dashboard.css">',
        embedded_payload_tag="",
        script_tag='<script src="/v1/dashboard/assets/dashboard.js" defer></script>',
    )


def render_standalone_dashboard_html(
    *,
    base_map: dict,
    replay_bundle: DashboardReplayBundle,
    case_queue: Sequence[DashboardCaseQueueItem] = (),
    minimal_export: MinimalCaseExport | None = None,
) -> str:
    """Render a self-contained single-file offline HTML demonstration (zero external assets)."""
    if minimal_export is not None and not any(
        minimal_export.tenant_id == step.tenant_id
        and minimal_export.case_id == step.case_id
        and minimal_export.trace_id == step.trace_id
        and minimal_export.as_of == step.as_of
        and minimal_export.exported_by_principal == step.permissions.principal_id
        and minimal_export.evidence_ids == tuple(item.evidence_id for item in step.timeline_items)
        for step in replay_bundle.slider_steps
    ):
        raise ValueError("Export must match an authorized replay step")
    css_text = (DASHBOARD_ASSETS_DIR / "dashboard.css").read_text(encoding="utf-8")
    js_text = (DASHBOARD_ASSETS_DIR / "dashboard.js").read_text(encoding="utf-8")
    # A queue fetched at the end of the demo cannot describe an earlier case state.
    # Derive the active row from the same authorized snapshot as the inspector.
    queue = [
        item
        for item in case_queue
        if item.case_id != replay_bundle.case_id and item.as_of <= replay_bundle.snapshot_2.as_of
    ]
    queue.extend(queue_item_for_case(step.case) for step in replay_bundle.slider_steps)
    payload = {
        "mode": "embedded_offline",
        "base_map": base_map,
        "case_queue": [item.model_dump(mode="json") for item in queue],
        "replay_bundle": replay_bundle.model_dump(mode="json"),
        "minimal_export": (
            minimal_export.model_dump(mode="json") if minimal_export is not None else None
        ),
    }
    safe_json = json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
    return _DASHBOARD_HTML_TEMPLATE.format(
        style_tag=f"<style>\n{css_text}\n</style>",
        embedded_payload_tag=(
            f'<script id="gft-embedded-dashboard" type="application/json">{safe_json}</script>'
        ),
        script_tag=f"<script>\n{js_text}\n</script>",
    )


def create_dashboard_router(
    dashboard_service: DashboardService,
    authority: TenantContextAuthority,
    *,
    default_case_ids: Sequence[str] = (),
) -> APIRouter:
    """Create strictly read-only Phase 10 dashboard, T05 replay, and minimal export routes."""
    router = APIRouter(prefix="/v1/dashboard", tags=["dashboard"])
    no_store_headers = {
        "Cache-Control": "no-store",
        "Pragma": "no-cache",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    }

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
                        "detail": "Execution context is not authorized for read-only dashboard access",
                    },
                ) from exc
            raise HTTPException(
                status_code=401,
                detail={
                    "error": "unauthorized",
                    "detail": "Valid reader execution context required",
                },
            ) from exc

    @router.get("", response_class=HTMLResponse)
    def get_dashboard_page() -> HTMLResponse:
        return HTMLResponse(
            content=render_dashboard_html(),
            headers={
                "Content-Security-Policy": STRICT_OFFLINE_CSP,
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
            },
        )

    @router.get("/assets/dashboard.css")
    def get_dashboard_css() -> Response:
        return Response(
            content=(DASHBOARD_ASSETS_DIR / "dashboard.css").read_text(encoding="utf-8"),
            media_type="text/css; charset=utf-8",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @router.get("/assets/dashboard.js")
    def get_dashboard_js() -> Response:
        return Response(
            content=(DASHBOARD_ASSETS_DIR / "dashboard.js").read_text(encoding="utf-8"),
            media_type="application/javascript; charset=utf-8",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @router.get("/map-base")
    def get_map_base(
        dataset_version_id: str | None = Query(default=None),
    ) -> JSONResponse:
        try:
            ctx = dashboard_service.build_base_map_context(dataset_version_id=dataset_version_id)
        except NoActiveDatasetError as exc:
            raise HTTPException(
                status_code=503, detail={"error": "no_active_dataset", "detail": str(exc)}
            ) from exc
        except DatasetVersionNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={"error": "dataset_version_not_found", "detail": str(exc)},
            ) from exc
        return JSONResponse(content=ctx, headers={"X-Content-Type-Options": "nosniff"})

    @router.get("/cases")
    def list_dashboard_cases(
        exec_ctx: Annotated[TenantExecutionContext, Depends(require_reader_context)],
        case_id: Annotated[list[str] | None, Query()] = None,
        as_of: str | None = Query(default=None),
        policy_revision: str = Query(default=DEMO_PAY_V1.policy_revision),
        sort_by: Literal["time", "severity", "evidence_quality"] = Query(default="time"),
    ) -> JSONResponse:
        requested = tuple(case_id) if case_id else tuple(default_case_ids)
        try:
            items = dashboard_service.list_cases(
                exec_ctx,
                case_ids=requested,
                as_of=as_of,
                policy_revision=policy_revision,
                sort_by=sort_by,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail={"error": "invalid_request", "detail": str(exc)}
            ) from exc
        except CaseNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "case_unavailable",
                    "detail": "Case not found or not accessible in authorized scope",
                },
            ) from exc
        except SQLAlchemyError as exc:
            raise HTTPException(
                status_code=503,
                detail={"error": "storage_unavailable", "detail": "Read-only storage unavailable"},
            ) from exc
        return JSONResponse(
            content={
                "mode": "synthetic",
                "sort_by": sort_by,
                "count": len(items),
                "cases": [item.model_dump(mode="json") for item in items],
            },
            headers=no_store_headers,
        )

    @router.get("/cases/{case_id}/snapshot", response_model=DashboardSnapshotState)
    def get_dashboard_snapshot(
        case_id: str,
        exec_ctx: Annotated[TenantExecutionContext, Depends(require_reader_context)],
        as_of: str | None = Query(default=None),
        policy_revision: str = Query(default=DEMO_PAY_V1.policy_revision),
        trace_id: str | None = Query(default=None),
    ) -> JSONResponse:
        try:
            snap = dashboard_service.get_case_snapshot(
                exec_ctx,
                case_id=case_id,
                as_of=as_of,
                policy_revision=policy_revision,
                trace_id=trace_id,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail={"error": "invalid_request", "detail": str(exc)}
            ) from exc
        except CaseNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "case_unavailable",
                    "detail": "Case not found or not accessible in authorized scope",
                },
            ) from exc
        except SQLAlchemyError as exc:
            raise HTTPException(
                status_code=503,
                detail={"error": "storage_unavailable", "detail": "Read-only storage unavailable"},
            ) from exc
        return JSONResponse(content=snap.model_dump(mode="json"), headers=no_store_headers)

    @router.get("/cases/{case_id}/replay", response_model=DashboardReplayBundle)
    def get_dashboard_replay(
        case_id: str,
        exec_ctx: Annotated[TenantExecutionContext, Depends(require_reader_context)],
        snapshot_1_as_of: str = Query(...),
        snapshot_2_as_of: str = Query(...),
        policy_revision: str = Query(default=DEMO_PAY_V1.policy_revision),
        trace_id: str | None = Query(default=None),
    ) -> JSONResponse:
        try:
            bundle = dashboard_service.get_case_replay(
                exec_ctx,
                case_id=case_id,
                snapshot_1_as_of=snapshot_1_as_of,
                snapshot_2_as_of=snapshot_2_as_of,
                policy_revision=policy_revision,
                trace_id=trace_id,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail={"error": "invalid_request", "detail": str(exc)}
            ) from exc
        except CaseNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "case_unavailable",
                    "detail": "Case not found or not accessible in authorized scope",
                },
            ) from exc
        except SQLAlchemyError as exc:
            raise HTTPException(
                status_code=503,
                detail={"error": "storage_unavailable", "detail": "Read-only storage unavailable"},
            ) from exc
        return JSONResponse(content=bundle.model_dump(mode="json"), headers=no_store_headers)

    @router.get("/cases/{case_id}/export", response_model=MinimalCaseExport)
    def export_dashboard_minimal_case(
        case_id: str,
        exec_ctx: Annotated[TenantExecutionContext, Depends(require_reader_context)],
        as_of: str | None = Query(default=None),
        policy_revision: str = Query(default=DEMO_PAY_V1.policy_revision),
        trace_id: str | None = Query(default=None),
    ) -> JSONResponse:
        try:
            exported = dashboard_service.export_minimal_case(
                exec_ctx,
                case_id=case_id,
                as_of=as_of,
                policy_revision=policy_revision,
                trace_id=trace_id,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail={"error": "invalid_request", "detail": str(exc)}
            ) from exc
        except CaseNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "case_unavailable",
                    "detail": "Case not found or not accessible in authorized scope",
                },
            ) from exc
        except SQLAlchemyError as exc:
            raise HTTPException(
                status_code=503,
                detail={"error": "storage_unavailable", "detail": "Read-only storage unavailable"},
            ) from exc
        return JSONResponse(
            content=exported.model_dump(mode="json"),
            headers={
                **no_store_headers,
                "Content-Disposition": f'attachment; filename="{exported.case_id}-minimal-export.json"',
            },
        )

    return router


def create_dashboard_app(
    case_service: CaseReadService,
    dashboard_service: DashboardService,
    geo_service: GeographyService,
    authority: TenantContextAuthority,
    *,
    default_case_ids: Sequence[str] = (),
    workload_id: str = "WL-PHASE10-DASHBOARD",
) -> FastAPI:
    """Create the unified read-only Phase 10 FastAPI application (Cases + Geography + Dashboard)."""
    app = create_read_only_app(case_service, authority, workload_id=workload_id)
    app.title = "GeoFinTrust Phase 10 — Offline Investigation Dashboard"
    app.include_router(create_geography_router(geo_service))
    app.include_router(
        create_dashboard_router(
            dashboard_service,
            authority,
            default_case_ids=default_case_ids,
        )
    )
    return app
