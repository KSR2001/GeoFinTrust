"""Bounded read-only operator CLI emitting the exact HTTP JSON contract.

SECURITY BOUNDARY:
- Accepts only fixed read-only subcommands (``case show``, ``feeds status``, ``finding resolve``).
- Never accepts arbitrary SQL, filesystem paths, external URLs, or secrets via CLI flags.
- Credentials and sealed execution contexts come from environment variables or trusted
  in-process injection, and every call passes through ``TenantContextAuthority.verify``
  and ``CaseReadService`` (``gft_reader_role`` + fail-closed PostgreSQL RLS).
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from collections.abc import Sequence
from contextlib import redirect_stderr
from typing import TextIO

from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

from geofintrust.cases.models import CaseTraceBinding
from geofintrust.cases.service import (
    CaseNotFoundError,
    CaseReadService,
    CaseTraceRegistry,
    FindingNotFoundError,
)
from geofintrust.policies.demo_pay import DEMO_PAY_V1
from geofintrust.storage.context import (
    TenantContextAuthority,
    TenantExecutionContext,
    UnauthorizedContextError,
)
from geofintrust.storage.repository import ReaderRepository

EXIT_OK = 0
EXIT_INVALID_INPUT = 2
EXIT_UNAUTHORIZED = 3
EXIT_NOT_FOUND = 4


def build_parser() -> argparse.ArgumentParser:
    """Build a strictly bounded read-only argument parser."""
    parser = argparse.ArgumentParser(
        prog="geofintrust-cli",
        description="Read-only synthetic GeoFinTrust operator CLI (Phase 04 vertical slice).",
    )
    sub = parser.add_subparsers(dest="resource", required=True)

    case_p = sub.add_parser("case", help="Read-only case commands")
    case_sub = case_p.add_subparsers(dest="action", required=True)
    case_show = case_sub.add_parser("show", help="Show a scoped point-in-time case summary")
    case_show.add_argument("case_id", help="Case identifier (e.g. GF-017)")
    case_show.add_argument("--as-of", dest="as_of", default=None, help="UTC cutoff ISO-8601 instant")
    case_show.add_argument(
        "--policy",
        dest="policy_revision",
        default=DEMO_PAY_V1.policy_revision,
        help="Declared policy revision (default: DEMO-PAY@1)",
    )
    case_show.add_argument(
        "--trace-id",
        dest="trace_id",
        default=None,
        help="Optional expected trace identifier verified against server-owned case bindings",
    )
    case_show.add_argument("--format", dest="fmt", choices=("json",), default="json")

    feeds_p = sub.add_parser("feeds", help="Read-only feed completeness commands")
    feeds_sub = feeds_p.add_subparsers(dest="action", required=True)
    feeds_status = feeds_sub.add_parser("status", help="Show historical source completeness watermarks")
    feeds_status.add_argument(
        "--source",
        dest="sources",
        action="append",
        default=None,
        help="Optional repeatable source filter",
    )
    feeds_status.add_argument("--as-of", dest="as_of", default=None, help="UTC cutoff ISO-8601 instant")
    feeds_status.add_argument(
        "--policy",
        dest="policy_revision",
        default=DEMO_PAY_V1.policy_revision,
        help="Declared policy revision (default: DEMO-PAY@1)",
    )
    feeds_status.add_argument("--format", dest="fmt", choices=("json",), default="json")

    finding_p = sub.add_parser("finding", help="Read-only quality finding commands")
    finding_sub = finding_p.add_subparsers(dest="action", required=True)
    finding_resolve = finding_sub.add_parser(
        "resolve",
        help="Resolve a canonical or consolidated historical quality finding ID",
    )
    finding_resolve.add_argument("finding_id", help="Canonical or historical quality finding ID")
    finding_resolve.add_argument("--format", dest="fmt", choices=("json",), default="json")

    return parser


def _emit_json(stream: TextIO, payload: dict[str, object]) -> None:
    stream.write(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def _load_runtime_from_env() -> tuple[CaseReadService, TenantContextAuthority, str, object]:
    db_url = os.environ.get("GFT_READER_DATABASE_URL", "").strip()
    key_hex = os.environ.get("GFT_CONTEXT_SIGNING_KEY_HEX", "").strip()
    token = os.environ.get("GFT_EXECUTION_CONTEXT", "").strip()
    if not db_url:
        raise UnauthorizedContextError("Missing GFT_READER_DATABASE_URL for read-only CLI")
    if not key_hex:
        raise UnauthorizedContextError("Missing GFT_CONTEXT_SIGNING_KEY_HEX for read-only CLI")
    try:
        key_bytes = bytes.fromhex(key_hex)
    except ValueError as exc:
        raise UnauthorizedContextError("Malformed GFT_CONTEXT_SIGNING_KEY_HEX") from exc
    if len(key_bytes) < 32:
        raise UnauthorizedContextError("Signing key must be at least 32 bytes")
    if not token:
        raise UnauthorizedContextError("Missing GFT_EXECUTION_CONTEXT for read-only CLI")

    bindings_raw = os.environ.get("GFT_CASE_TRACE_BINDINGS_JSON", "").strip()
    registry = CaseTraceRegistry()
    if bindings_raw:
        try:
            parsed = json.loads(bindings_raw)
            if not isinstance(parsed, list):
                raise TypeError("GFT_CASE_TRACE_BINDINGS_JSON must be a JSON array")
            registry = CaseTraceRegistry([CaseTraceBinding.model_validate(item) for item in parsed])
        except Exception as exc:
            raise UnauthorizedContextError("Malformed GFT_CASE_TRACE_BINDINGS_JSON") from exc

    authority = TenantContextAuthority(signing_key=key_bytes)
    engine = create_engine(db_url)
    reader = ReaderRepository(engine, authority)
    service = CaseReadService(reader, authority, case_trace_registry=registry)
    return service, authority, token, engine


def run_cli(
    argv: Sequence[str],
    *,
    service: CaseReadService | None = None,
    authority: TenantContextAuthority | None = None,
    exec_ctx: TenantExecutionContext | None = None,
    context_token: str | None = None,
    workload_id: str = "WL-READ-SERVICE",
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Execute one bounded read-only CLI command and write canonical JSON."""
    out = stdout if stdout is not None else sys.stdout
    err = stderr if stderr is not None else sys.stderr

    parser = build_parser()
    parse_err = io.StringIO()
    try:
        with redirect_stderr(parse_err):
            args = parser.parse_args(list(argv))
    except SystemExit as exc:
        code = int(exc.code) if isinstance(exc.code, int) else EXIT_INVALID_INPUT
        if code == 0:
            return EXIT_OK
        _emit_json(
            err,
            {
                "error": "invalid_arguments",
                "detail": "Invalid or unsupported read-only CLI arguments",
            },
        )
        return EXIT_INVALID_INPUT

    owned_engine = None
    try:
        active_service = service
        active_authority = authority
        active_token = context_token
        if active_service is None or active_authority is None:
            active_service, active_authority, env_token, owned_engine = _load_runtime_from_env()
            if active_token is None and exec_ctx is None:
                active_token = env_token

        if exec_ctx is not None:
            verified_ctx = active_authority.verify(exec_ctx, expected_role="reader")
        elif active_token is not None:
            verified_ctx = active_authority.verify_token(active_token, expected_role="reader")
        else:
            raise UnauthorizedContextError("Missing execution context")

        if args.resource == "case" and args.action == "show":
            result = active_service.get_case(
                verified_ctx,
                case_id=args.case_id,
                as_of=args.as_of,
                policy_revision=args.policy_revision,
                trace_id=args.trace_id,
                workload_id=workload_id,
            )
            _emit_json(out, result.model_dump(mode="json"))
            return EXIT_OK

        if args.resource == "feeds" and args.action == "status":
            result_feeds = active_service.get_feed_health(
                verified_ctx,
                sources=args.sources,
                as_of=args.as_of,
                policy_revision=args.policy_revision,
            )
            _emit_json(out, result_feeds.model_dump(mode="json"))
            return EXIT_OK

        if args.resource == "finding" and args.action == "resolve":
            result_finding = active_service.resolve_quality_finding(
                verified_ctx,
                finding_id=args.finding_id,
            )
            _emit_json(out, result_finding.model_dump(mode="json"))
            return EXIT_OK

        _emit_json(err, {"error": "invalid_arguments", "detail": "Unsupported subcommand"})
        return EXIT_INVALID_INPUT

    except UnauthorizedContextError as exc:
        if "not authorized for" in str(exc):
            _emit_json(
                err,
                {
                    "error": "forbidden",
                    "detail": "Execution context is not authorized for read-only access",
                },
            )
        else:
            _emit_json(
                err,
                {
                    "error": "unauthorized",
                    "detail": "Valid reader execution context required",
                },
            )
        return EXIT_UNAUTHORIZED
    except CaseNotFoundError:
        _emit_json(
            err,
            {
                "error": "case_unavailable",
                "detail": "Case not found or not accessible in authorized scope",
            },
        )
        return EXIT_NOT_FOUND
    except FindingNotFoundError:
        _emit_json(
            err,
            {
                "error": "finding_unavailable",
                "detail": "Quality finding not found or not accessible in authorized scope",
            },
        )
        return EXIT_NOT_FOUND
    except ValueError as exc:
        _emit_json(err, {"error": "invalid_request", "detail": str(exc)})
        return EXIT_INVALID_INPUT
    except SQLAlchemyError:
        _emit_json(
            err,
            {
                "error": "storage_unavailable",
                "detail": "Read-only storage query unavailable",
            },
        )
        return 5
    finally:
        if owned_engine is not None and hasattr(owned_engine, "dispose"):
            owned_engine.dispose()
