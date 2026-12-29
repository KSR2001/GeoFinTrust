"""Phase 02 positive and negative verification tests for v1 contracts and truth isolation."""

from __future__ import annotations

import ast
import copy
import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

import geofintrust.contracts as public_contracts
from geofintrust.contracts import (
    AuthenticationEvent,
    ControlAssessmentRecord,
    CrossTenantBoundaryError,
    DecisionRecord,
    EventEnvelope,
    EvidencePointer,
    FeatureConsumerBoundary,
    HistoricalReplayContext,
    IncidentRecord,
    IngestionContext,
    ObservationRecord,
    QueryReceiptRecord,
    TemporalLeakageError,
    TransferIntentEvent,
    TruthLeakageError,
    ingest_historical_replay,
    ingest_record,
)
from geofintrust.contracts.truth import LaterOutcomeRecord, SimulationTruthRecord

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "v1_login_transfer.json"


@pytest.fixture()
def fixtures() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def _ctx(source: str = "demo-bank", tenant: str = "DEMO") -> IngestionContext:
    return IngestionContext(
        tenant_id=tenant,
        authenticated_source=source,
        received_at="2026-11-03T08:12:00Z",
    )


def test_synthetic_v1_fixtures_validate_end_to_end(fixtures: dict) -> None:
    login_res = ingest_record(fixtures["login_event"], _ctx(source="demo-idp"))
    assert login_res.status == "accepted"
    assert isinstance(login_res.record, AuthenticationEvent)

    obs1_res = ingest_record(fixtures["network_obs_muenster"], _ctx(source="demo-edge"))
    obs2_res = ingest_record(fixtures["network_obs_singapore"], _ctx(source="demo-edge"))
    assert obs1_res.status == "accepted" and isinstance(obs1_res.record, ObservationRecord)
    assert obs2_res.status == "accepted" and isinstance(obs2_res.record, ObservationRecord)
    assert obs2_res.record.longitude is None and obs2_res.record.latitude is None
    assert obs2_res.record.physical_position_established is False

    req_res = ingest_record(fixtures["transfer_requested"], _ctx(source="demo-bank"))
    conf_res = ingest_record(fixtures["transfer_confirmed"], _ctx(source="demo-bank"))
    assert req_res.status == "accepted" and isinstance(req_res.record, TransferIntentEvent)
    assert conf_res.status == "accepted" and isinstance(conf_res.record, TransferIntentEvent)
    assert req_res.record.matches_intent(conf_res.record)

    ev_ptr = EvidencePointer.model_validate(fixtures["evidence_pointer"])
    dec_ok = DecisionRecord.model_validate(fixtures["decision_scored"])
    dec_unavail = DecisionRecord.model_validate(fixtures["decision_unavailable"])
    ctrl_insuff = ControlAssessmentRecord.model_validate(
        fixtures["control_assessment_insufficient"]
    )
    ctrl_pass = ControlAssessmentRecord.model_validate(fixtures["control_assessment_pass"])
    incident = IncidentRecord.model_validate(fixtures["incident"])
    receipt = QueryReceiptRecord.model_validate(fixtures["query_receipt"])

    assert ev_ptr.evidence_id == "EV-104"
    assert dec_ok.score_value == pytest.approx(0.42)
    assert dec_unavail.score_status == "unavailable" and dec_unavail.score_value is None
    assert ctrl_insuff.outcome == "INSUFFICIENT_EVIDENCE"
    assert ctrl_pass.outcome == "PASS"
    assert incident.action_status == "none"
    assert receipt.result == "allowed"

    # Frozen immutability check
    with pytest.raises(ValidationError):
        req_res.record.amount_minor = 999  # type: ignore[misc]


@pytest.mark.parametrize("bad_version", [None, "", "0.9", "2.0", 1.0])
def test_unknown_schema_version_quarantined(fixtures: dict, bad_version: object) -> None:
    payload = copy.deepcopy(fixtures["transfer_requested"])
    if bad_version is None:
        payload.pop("schema_version")
    else:
        payload["schema_version"] = bad_version
    res = ingest_record(payload, _ctx(source="demo-bank"))
    assert res.status == "quarantined"
    assert res.record is None
    assert res.quarantine is not None
    assert res.quarantine.reason_code == "UNSUPPORTED_SCHEMA_VERSION"


def test_inconsistent_tenant_and_source_quarantined(fixtures: dict) -> None:
    wrong_tenant = copy.deepcopy(fixtures["transfer_requested"])
    wrong_tenant["tenant_id"] = "OTHER-BANK"
    res_t = ingest_record(wrong_tenant, _ctx(source="demo-bank", tenant="DEMO"))
    assert res_t.status == "quarantined"
    assert res_t.quarantine is not None
    assert res_t.quarantine.reason_code == "TENANT_MISMATCH"

    wrong_source = copy.deepcopy(fixtures["transfer_requested"])
    wrong_source["source"] = "spoofed-source"
    res_s = ingest_record(wrong_source, _ctx(source="demo-bank", tenant="DEMO"))
    assert res_s.status == "quarantined"
    assert res_s.quarantine is not None
    assert res_s.quarantine.reason_code == "SOURCE_MISMATCH"


@pytest.mark.parametrize(
    ("secret_key", "secret_val"),
    [
        ("password", "synthetic-pw-999"),
        ("access_token", "tok-synthetic-abc"),
        ("refresh_token", "ref-synthetic-xyz"),
        ("otp", "482910"),
        ("client_secret", "cs-synthetic-777"),
        ("custom_api_token", "cat-synthetic-111"),
    ],
)
def test_unexpected_secret_fields_quarantined_without_echoing_values(
    fixtures: dict,
    secret_key: str,
    secret_val: str,
) -> None:
    payload = copy.deepcopy(fixtures["login_event"])
    payload[secret_key] = secret_val
    res = ingest_record(payload, _ctx(source="demo-idp"))
    assert res.status == "quarantined"
    assert res.quarantine is not None
    assert res.quarantine.reason_code == "FORBIDDEN_SECRET_FIELD"
    assert secret_val not in res.quarantine.model_dump_json()


@pytest.mark.parametrize(
    "secret_value",
    [
        "Bearer synthetic_token_value_12345",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJTLTAxNyJ9.c3ludGhldGljX3NpZ18xMjM0",
        "-----BEGIN PRIVATE KEY-----\nSYNTHETIC\n-----END PRIVATE KEY-----",
    ],
)
def test_credential_shaped_values_rejected_and_redacted(
    fixtures: dict,
    secret_value: str,
) -> None:
    payload = copy.deepcopy(fixtures["login_event"])
    payload["issuer"] = secret_value
    res = ingest_record(payload, _ctx(source="demo-idp"))
    assert res.status == "quarantined"
    assert res.quarantine is not None
    assert res.quarantine.reason_code == "FORBIDDEN_SECRET_FIELD"
    assert secret_value not in res.quarantine.model_dump_json()


@pytest.mark.parametrize("bad_currency", ["€", "$", "eur", "EURO", "EU", "XXX", "BTC", "", 978])
def test_ambiguous_currencies_quarantined(fixtures: dict, bad_currency: object) -> None:
    payload = copy.deepcopy(fixtures["transfer_requested"])
    payload["currency"] = bad_currency
    res = ingest_record(payload, _ctx(source="demo-bank"))
    assert res.status == "quarantined"
    assert res.quarantine is not None
    assert res.quarantine.reason_code == "AMBIGUOUS_CURRENCY"


@pytest.mark.parametrize("bad_amount", [0, -100, 1250.50, "125000", True, 10**15])
def test_invalid_minor_amounts_quarantined(fixtures: dict, bad_amount: object) -> None:
    payload = copy.deepcopy(fixtures["transfer_requested"])
    payload["amount_minor"] = bad_amount
    res = ingest_record(payload, _ctx(source="demo-bank"))
    assert res.status == "quarantined"
    assert res.quarantine is not None
    assert res.quarantine.reason_code == "SCHEMA_VALIDATION_ERROR"


def test_intent_binding_invalidates_changed_amount_payee_or_currency(fixtures: dict) -> None:
    req = TransferIntentEvent.model_validate(fixtures["transfer_requested"])
    for field, value in (
        ("amount_minor", 125001),
        ("beneficiary_ref", "BEN-99"),
        ("currency", "USD"),
        ("intent_version", 2),
    ):
        changed = copy.deepcopy(fixtures["transfer_confirmed"])
        changed[field] = value
        conf = TransferIntentEvent.model_validate(changed)
        assert not req.matches_intent(conf)


def test_network_endpoint_cannot_assert_physical_travel(fixtures: dict) -> None:
    bad_obs = copy.deepcopy(fixtures["network_obs_singapore"])
    bad_obs["longitude"] = 103.8198
    bad_obs["latitude"] = 1.3521
    bad_obs["physical_position_established"] = True
    res = ingest_record(bad_obs, _ctx(source="demo-edge"))
    assert res.status == "quarantined"
    assert res.quarantine is not None
    assert res.quarantine.reason_code == "SCHEMA_VALIDATION_ERROR"

    half_coord = copy.deepcopy(fixtures["network_obs_singapore"])
    half_coord["longitude"] = 103.8198
    with pytest.raises(ValidationError):
        ObservationRecord.model_validate(half_coord)


def test_decision_unavailable_never_coerces_to_zero_and_control_pass_requires_evidence(
    fixtures: dict,
) -> None:
    bad_dec = copy.deepcopy(fixtures["decision_unavailable"])
    bad_dec["score_value"] = 0.0
    with pytest.raises(ValidationError):
        DecisionRecord.model_validate(bad_dec)

    bad_ctrl_empty = copy.deepcopy(fixtures["control_assessment_pass"])
    bad_ctrl_empty["evidence_ids"] = []
    with pytest.raises(ValidationError):
        ControlAssessmentRecord.model_validate(bad_ctrl_empty)

    bad_ctrl_zero_pop = copy.deepcopy(fixtures["control_assessment_pass"])
    bad_ctrl_zero_pop["population_count"] = 0
    with pytest.raises(ValidationError):
        ControlAssessmentRecord.model_validate(bad_ctrl_zero_pop)


def test_five_time_semantics_and_point_in_time_cutoff(fixtures: dict) -> None:
    # Reject naive or non-UTC timestamps
    for bad_ts in ("2026-11-03T08:03:00", "2026-11-03T09:03:00+01:00"):
        bad = copy.deepcopy(fixtures["transfer_requested"])
        bad["occurred_at"] = bad_ts
        res = ingest_record(bad, _ctx(source="demo-bank"))
        assert res.status == "quarantined"
        assert res.quarantine is not None
        assert res.quarantine.reason_code == "INVALID_TIMESTAMP"

    # Reject naive datetime directly
    with pytest.raises(ValidationError):
        EventEnvelope(
            tenant_id="DEMO",
            source="demo-bank",
            event_id="EV-900",
            event_type="transfer.requested",
            occurred_at=datetime(2026, 11, 3, 8, 0, 0),
            received_at=datetime(2026, 11, 3, 8, 0, 1, tzinfo=UTC),
            available_at=datetime(2026, 11, 3, 8, 0, 1, tzinfo=UTC),
            trace_id="TR-900",
            subject_ref="S-017",
        )

    # Reject occurred_at > received_at and available_at < received_at
    bad_order = copy.deepcopy(fixtures["transfer_requested"])
    bad_order["occurred_at"] = "2026-11-03T08:05:00Z"
    bad_order["received_at"] = "2026-11-03T08:03:00Z"
    with pytest.raises(ValidationError):
        TransferIntentEvent.model_validate(bad_order)

    # Point-in-time cutoff: EV-105 occurred at 08:04Z but became available at 08:10Z
    login = AuthenticationEvent.model_validate(fixtures["login_event"])
    req = TransferIntentEvent.model_validate(fixtures["transfer_requested"])
    late_conf = TransferIntentEvent.model_validate(fixtures["transfer_confirmed"])

    early_boundary = FeatureConsumerBoundary(tenant_id="DEMO", decision_at="2026-11-03T08:07:00Z")
    with pytest.raises(TemporalLeakageError):
        early_boundary.admit(late_conf, strict_temporal=True)

    visible_early = early_boundary.filter_visible([login, req, late_conf], strict_temporal=False)
    assert [r.event_id for r in visible_early] == ["EV-101", "EV-104"]

    # Adding a future event does not alter earlier cutoff output
    future_req = TransferIntentEvent.model_validate(
        {
            **fixtures["transfer_requested"],
            "event_id": "EV-199",
            "occurred_at": "2026-11-03T08:20:00Z",
            "received_at": "2026-11-03T08:20:01Z",
            "available_at": "2026-11-03T08:20:01Z",
            "expires_at": "2026-11-03T08:35:00Z",
        }
    )
    visible_early_again = early_boundary.filter_visible(
        [login, req, late_conf, future_req],
        strict_temporal=False,
    )
    assert [r.event_id for r in visible_early_again] == ["EV-101", "EV-104"]

    # Later cutoff at 08:12Z admits EV-105 while still excluding EV-199
    later_boundary = FeatureConsumerBoundary(tenant_id="DEMO", decision_at="2026-11-03T08:12:00Z")
    visible_later = later_boundary.filter_visible(
        [login, req, late_conf, future_req],
        strict_temporal=False,
    )
    assert [r.event_id for r in visible_later] == ["EV-101", "EV-104", "EV-105"]


def test_feature_consumer_strictly_isolated_from_truth_and_other_tenants(fixtures: dict) -> None:
    truth = SimulationTruthRecord.model_validate(fixtures["evaluation_only_simulation_truth"])
    outcome = LaterOutcomeRecord.model_validate(fixtures["evaluation_only_later_outcome"])
    boundary = FeatureConsumerBoundary(tenant_id="DEMO", decision_at="2026-12-01T00:00:00Z")

    with pytest.raises(TruthLeakageError):
        boundary.admit(truth)
    with pytest.raises(TruthLeakageError):
        boundary.admit(outcome)
    with pytest.raises(TruthLeakageError):
        boundary.admit({"tenant_id": "DEMO", "is_fraud_truth": True, "scenario_name": "leak"})

    # Cross-tenant denial at feature boundary
    other_tenant_req = TransferIntentEvent.model_validate(
        {**fixtures["transfer_requested"], "tenant_id": "OTHER"}
    )
    with pytest.raises(CrossTenantBoundaryError):
        boundary.admit(other_tenant_req)

    # Public contracts namespace must never export evaluation-only truth classes
    assert not hasattr(public_contracts, "SimulationTruthRecord")
    assert not hasattr(public_contracts, "LaterOutcomeRecord")

    # Static AST check: no observable or feature contract module imports truth.py
    contracts_dir = ROOT / "src" / "geofintrust" / "contracts"
    for py_file in sorted(contracts_dir.glob("*.py")):
        if py_file.name == "truth.py":
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "truth" not in alias.name.split("."), f"Forbidden import in {py_file}"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert "truth" not in mod.split("."), f"Forbidden from-import in {py_file}"


def test_oversized_and_malformed_payloads_quarantined(fixtures: dict) -> None:
    oversized = copy.deepcopy(fixtures["login_event"])
    oversized["issuer"] = "x" * 40_000
    res_big = ingest_record(oversized, _ctx(source="demo-idp"))
    assert res_big.status == "quarantined"
    assert res_big.quarantine is not None
    assert res_big.quarantine.reason_code == "PAYLOAD_TOO_LARGE"

    res_bad = ingest_record(["not", "a", "dict"], _ctx(source="demo-idp"))
    assert res_bad.status == "quarantined"
    assert res_bad.quarantine is not None
    assert res_bad.quarantine.reason_code == "MALFORMED_PAYLOAD"

    bad_type = copy.deepcopy(fixtures["login_event"])
    bad_type["event_type"] = "unknown.operation"
    res_type = ingest_record(bad_type, _ctx(source="demo-idp"))
    assert res_type.status == "quarantined"
    assert res_type.quarantine is not None
    assert res_type.quarantine.reason_code == "UNSUPPORTED_EVENT_TYPE"

    # Non-UTC offset datetime rejected directly
    non_utc = datetime(2026, 11, 3, 9, 0, 0, tzinfo=timezone(timedelta(hours=1)))
    with pytest.raises(ValidationError):
        IngestionContext(
            tenant_id="DEMO",
            authenticated_source="demo-bank",
            received_at=non_utc,
        )


def test_gateway_authoritative_received_at_and_governed_available_at(fixtures: dict) -> None:
    """Finding 5 & 6: Live gateway overwrites spoofed timestamps and governs feature availability."""
    spoofed = copy.deepcopy(fixtures["transfer_requested"])
    spoofed["received_at"] = "2020-01-01T00:00:00Z"
    spoofed["available_at"] = "2020-01-01T00:00:00Z"

    ctx = IngestionContext(
        tenant_id="DEMO",
        authenticated_source="demo-bank",
        received_at="2026-11-03T08:12:00Z",
        feature_available_at="2026-11-03T08:12:30Z",
    )
    res = ingest_record(spoofed, ctx)
    assert res.status == "accepted" and res.record is not None
    assert res.record.received_at == datetime(2026, 11, 3, 8, 12, 0, tzinfo=UTC)
    assert res.record.available_at == datetime(2026, 11, 3, 8, 12, 30, tzinfo=UTC)

    # Future occurred_at past gateway clock is quarantined even if caller spoofs future received_at
    future_spoof = copy.deepcopy(fixtures["transfer_requested"])
    future_spoof["occurred_at"] = "2026-11-03T08:15:00Z"
    future_spoof["received_at"] = "2026-11-03T08:16:00Z"
    future_spoof["expires_at"] = "2026-11-03T08:30:00Z"
    res_fut = ingest_record(future_spoof, ctx)
    assert res_fut.status == "quarantined" and res_fut.quarantine is not None
    assert res_fut.quarantine.reason_code == "INVALID_TIMESTAMP"

    # feature_available_at cannot precede gateway received_at
    with pytest.raises(ValidationError):
        IngestionContext(
            tenant_id="DEMO",
            authenticated_source="demo-bank",
            received_at="2026-11-03T08:12:00Z",
            feature_available_at="2026-11-03T08:11:00Z",
        )


def test_trusted_historical_replay_mechanism_and_governed_lag(fixtures: dict) -> None:
    """Finding 6: Historical replay is explicitly separate and validates replay bounds & lag."""
    replay_ctx = HistoricalReplayContext(
        tenant_id="DEMO",
        authenticated_source="demo-bank",
        replay_authority="replay-job-01",
        replay_run_id="RUN-20261103-A",
        replayed_at="2026-11-03T09:00:00Z",
        feature_availability_lag_seconds=30,
    )
    res = ingest_historical_replay(fixtures["transfer_confirmed"], replay_ctx)
    assert res.status == "accepted" and res.record is not None
    # Historical received_at (08:10:00Z) preserved; governed lag pushes available_at to 08:10:30Z
    assert res.record.received_at == datetime(2026, 11, 3, 8, 10, 0, tzinfo=UTC)
    assert res.record.available_at == datetime(2026, 11, 3, 8, 10, 30, tzinfo=UTC)

    # Historical received_at after replayed_at is quarantined
    early_replay = HistoricalReplayContext(
        tenant_id="DEMO",
        authenticated_source="demo-bank",
        replay_authority="replay-job-01",
        replay_run_id="RUN-20261103-B",
        replayed_at="2026-11-03T08:05:00Z",
    )
    res_bad = ingest_historical_replay(fixtures["transfer_confirmed"], early_replay)
    assert res_bad.status == "quarantined" and res_bad.quarantine is not None
    assert res_bad.quarantine.reason_code == "INVALID_TIMESTAMP"

    # Cross-context misuse is blocked by type boundary
    with pytest.raises(TypeError):
        ingest_record(fixtures["transfer_confirmed"], replay_ctx)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        ingest_historical_replay(fixtures["transfer_confirmed"], _ctx())  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "bad_event_type",
    [["auth.login"], {"type": "auth.login"}, 123, True, None, ""],
)
def test_malformed_unhashable_event_type_quarantined_cleanly(
    fixtures: dict,
    bad_event_type: object,
) -> None:
    """Finding 7: Unhashable or non-string event_type never raises uncaught TypeError."""
    payload = copy.deepcopy(fixtures["login_event"])
    payload["event_type"] = bad_event_type
    res = ingest_record(payload, _ctx(source="demo-idp"))
    assert res.status == "quarantined" and res.quarantine is not None
    assert res.quarantine.reason_code == "UNSUPPORTED_EVENT_TYPE"


def test_event_envelope_nested_attrs_deeply_immutable() -> None:
    """Finding 8: EventEnvelope.attrs cannot be mutated in place or via caller dict reference."""
    raw_attrs = {"channel": "web", "attempt": 1}
    env = EventEnvelope(
        tenant_id="DEMO",
        source="demo-bank",
        event_id="EV-801",
        event_type="transfer.requested",
        occurred_at="2026-11-03T08:03:00Z",
        received_at="2026-11-03T08:03:02Z",
        available_at="2026-11-03T08:03:02Z",
        trace_id="TR-801",
        subject_ref="S-017",
        attrs=raw_attrs,
    )
    raw_attrs["channel"] = "tampered_external"
    assert env.attrs["channel"] == "web"
    with pytest.raises(TypeError):
        env.attrs["channel"] = "tampered_inplace"  # type: ignore[index]
    dumped = env.model_dump(mode="json")
    assert dumped["attrs"] == {"channel": "web", "attempt": 1}


def test_quarantine_summaries_exclude_untrusted_field_names_and_values(fixtures: dict) -> None:
    """Finding 9: Untrusted diagnostic keys and values never leak into QuarantineRecord."""
    extra_payload = copy.deepcopy(fixtures["login_event"])
    extra_payload["untrusted_diagnostic_key_999"] = "untrusted_val_777"
    res_extra = ingest_record(extra_payload, _ctx(source="demo-idp"))
    assert res_extra.status == "quarantined" and res_extra.quarantine is not None
    raw_q_extra = res_extra.quarantine.model_dump_json()
    assert "unexpected_field" in res_extra.quarantine.error_summary
    assert "untrusted_diagnostic_key_999" not in raw_q_extra
    assert "untrusted_val_777" not in raw_q_extra

    secret_key_payload = copy.deepcopy(fixtures["login_event"])
    secret_key_payload["leaked_canary_12345_password"] = "canary_val_54321"
    res_sec = ingest_record(secret_key_payload, _ctx(source="demo-idp"))
    assert res_sec.status == "quarantined" and res_sec.quarantine is not None
    raw_q_sec = res_sec.quarantine.model_dump_json()
    assert res_sec.quarantine.event_id_hint is None
    assert "leaked_canary_12345_password" not in raw_q_sec
    assert "canary_val_54321" not in raw_q_sec


def test_governance_timestamp_applicability_evidence_and_score_consistency(fixtures: dict) -> None:
    """Finding 10: Contract-level consistency across Decision, Control, Incident & QueryReceipt."""
    # DecisionRecord: score_kind='none' cannot be available; unavailable cannot carry uncertainty
    bad_none = {**fixtures["decision_scored"], "score_kind": "none"}
    with pytest.raises(ValidationError):
        DecisionRecord.model_validate(bad_none)

    bad_uncert = {**fixtures["decision_unavailable"], "uncertainty": 0.25}
    with pytest.raises(ValidationError):
        DecisionRecord.model_validate(bad_uncert)

    bad_dup_ev = {**fixtures["decision_scored"], "evidence_ids": ["EV-101", "EV-101"]}
    with pytest.raises(ValidationError):
        DecisionRecord.model_validate(bad_dup_ev)

    # ControlAssessmentRecord: assessed_at < period_end, outside policy window, empty FAIL/CONFLICT
    bad_assessed = {
        **fixtures["control_assessment_pass"],
        "assessed_at": "2026-11-03T08:05:00Z",
    }
    with pytest.raises(ValidationError):
        ControlAssessmentRecord.model_validate(bad_assessed)

    outside_window = {
        **fixtures["control_assessment_pass"],
        "period_start": "2027-02-01T00:00:00Z",
        "period_end": "2027-02-02T00:00:00Z",
        "assessed_at": "2027-02-03T00:00:00Z",
    }
    with pytest.raises(ValidationError):
        ControlAssessmentRecord.model_validate(outside_window)
    # NOT_APPLICABLE outside policy window is explicitly valid
    not_app = ControlAssessmentRecord.model_validate(
        {**outside_window, "outcome": "NOT_APPLICABLE", "evidence_ids": []}
    )
    assert not_app.outcome == "NOT_APPLICABLE"

    bad_fail_empty = {**fixtures["control_assessment_insufficient"], "outcome": "FAIL"}
    with pytest.raises(ValidationError):
        ControlAssessmentRecord.model_validate(bad_fail_empty)

    bad_conflict_empty = {**fixtures["control_assessment_insufficient"], "outcome": "CONFLICT"}
    with pytest.raises(ValidationError):
        ControlAssessmentRecord.model_validate(bad_conflict_empty)

    # IncidentRecord: window_end > updated_at rejected
    bad_inc = {**fixtures["incident"], "window_end": "2026-11-03T08:30:00Z"}
    with pytest.raises(ValidationError):
        IncidentRecord.model_validate(bad_inc)

    # QueryReceiptRecord: future as_of > queried_at rejected; denied with returned fields rejected
    bad_qr_time = {**fixtures["query_receipt"], "as_of": "2026-11-03T08:15:00Z"}
    with pytest.raises(ValidationError):
        QueryReceiptRecord.model_validate(bad_qr_time)

    bad_qr_denied = {**fixtures["query_receipt"], "result": "denied"}
    with pytest.raises(ValidationError):
        QueryReceiptRecord.model_validate(bad_qr_denied)

    ok_qr_denied = QueryReceiptRecord.model_validate(
        {**fixtures["query_receipt"], "result": "denied", "returned_field_classes": []}
    )
    assert ok_qr_denied.result == "denied" and ok_qr_denied.returned_field_classes == ()


def test_quarantine_event_id_hint_strict_allowlist_across_all_categories(fixtures: dict) -> None:
    """Item 5: event_id_hint is suppressed on untrusted preflight failures and allowed narrowly."""
    # Categories where event_id_hint MUST be suppressed (None)
    suppressed_cases = [
        ("MALFORMED_PAYLOAD", ["not", "a", "dict"]),
        ("PAYLOAD_TOO_LARGE", {**fixtures["transfer_requested"], "beneficiary_ref": "B" * 40_000}),
        ("FORBIDDEN_SECRET_FIELD", {**fixtures["transfer_requested"], "password": "pw-synthetic"}),
        ("UNSUPPORTED_SCHEMA_VERSION", {**fixtures["transfer_requested"], "schema_version": "2.0"}),
        ("TENANT_MISMATCH", {**fixtures["transfer_requested"], "tenant_id": "OTHER-TENANT"}),
        ("SOURCE_MISMATCH", {**fixtures["transfer_requested"], "source": "spoofed-source"}),
        ("UNSUPPORTED_EVENT_TYPE", {**fixtures["transfer_requested"], "event_type": "unknown.op"}),
        (
            "UNSUPPORTED_EVENT_TYPE",
            {**fixtures["transfer_requested"], "event_type": "unknown.op", "currency": "€"},
        ),
        ("UNSUPPORTED_EVENT_TYPE", {**fixtures["transfer_requested"], "event_type": ["list-type"]}),
    ]
    for expected_reason, payload in suppressed_cases:
        res = ingest_record(payload, _ctx(source="demo-bank"))
        assert res.status == "quarantined" and res.quarantine is not None
        assert res.quarantine.reason_code == expected_reason
        assert res.quarantine.event_id_hint is None, f"hint leaked for {expected_reason}"

    # Categories where safe event_id_hint IS allowed (in-tenant, in-source, v1, secret-free, known type)
    allowed_cases = [
        ("AMBIGUOUS_CURRENCY", {**fixtures["transfer_requested"], "currency": "€"}),
        ("INVALID_TIMESTAMP", {**fixtures["transfer_requested"], "occurred_at": "2026-11-03T08:03:00"}),
        ("SCHEMA_VALIDATION_ERROR", {**fixtures["transfer_requested"], "amount_minor": -5}),
    ]
    for expected_reason, payload in allowed_cases:
        res = ingest_record(payload, _ctx(source="demo-bank"))
        assert res.status == "quarantined" and res.quarantine is not None
        assert res.quarantine.reason_code == expected_reason
        assert res.quarantine.event_id_hint == "EV-104"

    # Even in an allowed category, unsafe event_id characters are suppressed
    unsafe_id_payload = {**fixtures["transfer_requested"], "event_id": "bad id!?", "amount_minor": -5}
    res_unsafe = ingest_record(unsafe_id_payload, _ctx(source="demo-bank"))
    assert res_unsafe.status == "quarantined" and res_unsafe.quarantine is not None
    assert res_unsafe.quarantine.reason_code == "SCHEMA_VALIDATION_ERROR"
    assert res_unsafe.quarantine.event_id_hint is None
