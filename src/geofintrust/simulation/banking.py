"""Phase 07 offline orchestration. Only v1 transfer evidence crosses into ingestion."""

from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta
from typing import ClassVar

from pydantic import Field

from geofintrust.contracts.common import ContractModel, OpaqueRef, UtcInstant
from geofintrust.contracts.events import AuthenticationEvent, TransferIntentEvent
from geofintrust.ledger_demo import Account, Journal, Payment, Receipt, SyntheticLedger
from geofintrust.simulation.engine import ObservableSimulationOutput, SimulationEngine
from geofintrust.simulation.truth import SimulationTruthBundle, banking_handoff_digest


class Inquiry(ContractModel):
    """Private point-in-time balance shown in the synthetic session."""

    _evaluation_only: ClassVar[bool] = True
    session_ref: OpaqueRef
    account_ref: OpaqueRef
    at: UtcInstant
    balance_minor: int
    currency: str = "EUR"


class BankingRun(ContractModel):
    """Offline evaluation snapshot. Export only transfer_events for v1 replay."""

    _evaluation_only: ClassVar[bool] = True
    activity_seed: int = Field(ge=0, le=2**63 - 1)
    observation_input_digest: str = Field(min_length=64, max_length=64)
    accounts: tuple[Account, ...]
    receipts: tuple[Receipt, ...]
    journals: tuple[Journal, ...]
    inquiries: tuple[Inquiry, ...]
    closing_balances: tuple[tuple[str, int], ...]
    transfer_events: tuple[TransferIntentEvent, ...]


class BankingConfig(ContractModel):
    activity_seed: int = Field(default=707_007, ge=0, le=2**63 - 1)
    max_requests: int = Field(default=50_000, ge=1, le=250_000)


def _key(scope: str, ref: str) -> str:
    return hashlib.sha256(f"banking-v1|{scope}|{ref}".encode()).hexdigest()[:32].upper()


def validate_handoff(observed: ObservableSimulationOutput, truth: SimulationTruthBundle) -> None:
    """Fail closed before deriving bookings or evaluating private observations."""
    tenant = observed.tenant_id
    manifest = truth.private_manifest
    if (
        tenant != manifest.tenant_id or observed.config_id != manifest.config_id
        or observed.dataset_version_id != manifest.dataset_version_id
        or observed.local_timezone != manifest.local_timezone
    ):
        raise ValueError("Mismatched simulation scope")
    if manifest.banking_handoff_sha256 != banking_handoff_digest(
        observed, truth.profiles, truth.sessions, truth.activity_slots, truth.truth_records,
    ):
        raise ValueError("Phase 06A banking handoff mismatch")

    sessions = {s.session_ref: s for s in truth.sessions}
    records = {r.truth_id: r for r in truth.truth_records}
    if (
        len(sessions) != len(truth.sessions) or len(records) != len(truth.truth_records)
        or len(sessions) != len(truth.activity_slots)
        or len({s.session_truth_id for s in truth.activity_slots}) != len(sessions)
    ):
        raise ValueError("Ambiguous session or evaluation reference")
    for slot in truth.activity_slots:
        sess = sessions.pop(slot.session_ref, None)
        row = records.get(slot.session_truth_id)
        if (
            sess is None or row is None or row.tenant_id != tenant or slot.tenant_id != tenant
            or row.subject_ref != sess.subject_ref or slot.subject_ref != sess.subject_ref
            or slot.activity_kind != sess.activity_kind or slot.trace_id != sess.trace_id
            or slot.device_ref != sess.device_ref or slot.occurred_at_utc != sess.occurred_at_utc
            or slot.true_municipality != sess.true_municipality
            or row.simulator_clock != sess.occurred_at_utc
            or row.true_longitude != sess.true_coord.longitude or row.true_latitude != sess.true_coord.latitude
        ):
            raise ValueError("Invalid banking slot, session or evaluation reference")


def _observation_binding(
    observed: ObservableSimulationOutput, activity_seed: int, accounts: tuple[Account, ...],
    receipts: tuple[Receipt, ...],
) -> str:
    """Content binding for the offline handoff, independent of the incident plan."""
    digest = hashlib.sha256(_key(observed.ordered_events_sha256, str(activity_seed)).encode())
    for batch in (accounts, receipts):
        for row in batch:
            digest.update(row.model_dump_json().encode())
            digest.update(b"\n")
    return digest.hexdigest()


def validate_banking_run(
    observed: ObservableSimulationOutput, truth: SimulationTruthBundle, run: BankingRun,
) -> None:
    """Reject missing, substituted or out-of-run receipts before sensor synthesis."""
    if len(run.receipts) > 250_000 or len(run.accounts) > 10_000:
        raise ValueError("Oversized banking run")
    validate_handoff(observed, truth)
    owners = {acct.account_ref: acct.subject_ref for acct in run.accounts}
    if (
        len(owners) != len(run.accounts)
        or set(owners.values()) != {p.subject_ref for p in truth.profiles}
        or run.observation_input_digest != _observation_binding(
            observed, run.activity_seed, run.accounts, run.receipts,
        )
    ):
        raise ValueError("Inconsistent banking observation handoff")
    # Re-derive just the planned requests from the validated simulation.
    # A caller-controlled checksum alone cannot prove ownership or intent.
    accounts, planned, _ = _plan(observed, truth, BankingConfig(activity_seed=run.activity_seed, max_requests=250_000))
    if accounts != run.accounts or len(planned) != len(run.receipts):
        raise ValueError("Incomplete banking input")
    by_intent = {p.intent_ref: p for p in planned}
    for receipt in run.receipts:
        req = receipt.payment
        if by_intent.pop(req.intent_ref, None) != req:
            raise ValueError("Receipt does not match the session and payment plan")


def _plan(
    observed: ObservableSimulationOutput, truth: SimulationTruthBundle, cfg: BankingConfig,
) -> tuple[tuple[Account, ...], list[Payment], list[tuple[datetime, str, str]]]:
    """Build the expected immutable requests separately from ledger execution."""
    tenant = observed.tenant_id
    # Separate opaque scenario identity from the per-account payroll draw.
    scope = _key(observed.config_id, str(cfg.activity_seed))
    salary_scope = _key(scope, observed.ordered_events_sha256)
    subjects = sorted(p.subject_ref for p in truth.profiles)
    if len(set(subjects)) != len(subjects):
        raise ValueError("Duplicate account owner")
    accounts = tuple(Account(account_ref=f"AC-{subject}", subject_ref=subject) for subject in subjects)
    by_subject = {account.subject_ref: account.account_ref for account in accounts}
    devices = {
        (p.subject_ref, d.device_ref): d.device_kind for p in truth.profiles for d in p.enrolled_devices
    }
    logins = {
        e.session_ref: e for e in observed.events
        if isinstance(e, AuthenticationEvent) and e.event_type == "auth.login" and e.result == "succeeded"
    }
    if len(logins) != len(truth.activity_slots) or len(logins) != observed.summary.auth_login_events:
        raise ValueError("Incomplete simulation handoff")
    start, end = observed.window_start_utc, observed.window_end_utc
    if start >= end:
        raise ValueError("Invalid banking window")
    planned: list[Payment] = []
    reads: list[tuple[datetime, str, str]] = []

    # Opening payday is a synthetic background credit independent of login activity.
    for account in accounts:
        key = _key(salary_scope, account.account_ref)
        rng = random.Random(_key(scope, account.account_ref))
        planned.append(Payment(
            tenant_id=tenant, subject_ref=account.subject_ref, account_ref=account.account_ref,
            intent_ref="INT-" + key, idempotency_key="REQ-" + key,
            trace_id="TR-PAY-" + key, session_ref="BATCH-" + key,
            kind="salary", channel="api", beneficiary_ref=f"EMPLOYER-{rng.randrange(8)}",
            amount_minor=rng.randint(70_000, 460_000), currency="EUR",
            requested_at=start, expires_at=start + timedelta(minutes=5),
        ))

    if len(logins) != len({slot.slot_id for slot in truth.activity_slots}):
        raise ValueError("Duplicate activity slot")
    for slot in truth.activity_slots:
        login = logins.pop(slot.session_ref, None)
        if (
            login is None or login.tenant_id != tenant or slot.tenant_id != tenant
            or login.subject_ref != slot.subject_ref or login.trace_id != slot.trace_id
            or login.observed_device_ref != slot.device_ref or login.occurred_at != slot.occurred_at_utc
        ):
            raise ValueError("Activity outside validated session scope")
        if slot.subject_ref not in by_subject or (slot.subject_ref, slot.device_ref) not in devices:
            raise ValueError("Unregistered banking activity")
        account_ref = by_subject[slot.subject_ref]
        at = login.available_at
        if login.occurred_at < start or login.occurred_at >= end:
            raise ValueError("Activity before simulation start")
        if at >= end:
            continue
        if slot.activity_kind in ("balance_check", "salary_check"):
            reads.append((at, slot.session_ref, account_ref))
            continue
        if len(planned) >= cfg.max_requests:
            raise ValueError("Banking request budget exceeded")
        key = _key(scope, slot.slot_id)
        rng = random.Random(key)
        mode = devices[slot.subject_ref, slot.device_ref]
        channel = "web" if mode == "desktop_web" else "mobile"
        if slot.activity_kind == "card_purchase":
            kind, channel = "card", "card"
            payee = f"MERCHANT-{rng.randrange(12):02d}"
            amount = rng.randint(150, 18_000)
        elif slot.activity_kind == "atm_cash":
            kind, channel = "atm", "atm"
            payee = f"ATM-{rng.randrange(6):02d}"
            amount = rng.randint(1, 10) * 2_000
        elif slot.activity_kind == "bill_payment":
            kind = "bill"
            payee = f"BILLER-{rng.randrange(4):02d}"
            amount = rng.randint(2_000, 45_000)
        elif slot.activity_kind == "p2p_transfer":
            amount = rng.randint(100, 90_000)
            if len(accounts) > 1 and rng.random() < 0.75:
                kind = "transfer"
                idx = rng.randrange(len(accounts) - 1)
                payee = accounts[idx].account_ref
                if payee == account_ref:
                    payee = accounts[-1].account_ref
            else:
                kind = "external_transfer"
                payee = f"PAYEE-{rng.randrange(10):02d}"
        else:
            raise ValueError("Unsupported banking activity")
        planned.append(Payment(
            tenant_id=tenant, subject_ref=slot.subject_ref, account_ref=account_ref,
            intent_ref="INT-" + key, idempotency_key="REQ-" + key,
            trace_id=slot.trace_id, session_ref=slot.session_ref,
            kind=kind, channel=channel, beneficiary_ref=payee,
            amount_minor=amount, requested_at=at, expires_at=at + timedelta(minutes=5),
        ))

    return accounts, planned, reads


def simulate_banking(
    observed: ObservableSimulationOutput, truth: SimulationTruthBundle,
    config: BankingConfig | None = None,
) -> BankingRun:
    """Consume the matching Phase 06A run, scheduling synthetic decisions in UTC order."""
    cfg = config or BankingConfig()
    if len(truth.profiles) > cfg.max_requests or len(truth.activity_slots) > 250_000:
        raise ValueError("Banking activity budget exceeded")
    validate_handoff(observed, truth)
    accounts, planned, reads = _plan(observed, truth, cfg)
    ledger = SyntheticLedger(observed.tenant_id, accounts, max_requests=cfg.max_requests)
    end = observed.window_end_utc

    # Stable tie order for concurrent requests. A read at the same instant sees
    # only settlements from earlier instants. Balance checks create no postings.
    timeline: list[tuple[datetime, int, str, str, Payment | str]] = []
    for req in planned:
        timeline.append((req.requested_at, 1, req.intent_ref, "request", req))
        settle_at = req.requested_at + timedelta(seconds=2)
        if settle_at < end:
            timeline.append((settle_at, 2, req.intent_ref, "settled", req))
            if req.kind == "card" and random.Random(req.intent_ref).random() < 0.08:
                reverse_at = settle_at + timedelta(seconds=60)
                if reverse_at < end:
                    timeline.append((reverse_at, 3, req.intent_ref, "reversed", req))
    for when, session, ref in reads:
        timeline.append((when, 0, session, "read", ref))

    inquiries = []
    for when, _priority, reference, action, item in sorted(timeline, key=lambda row: row[:3]):
        if isinstance(item, str):
            inquiry = Inquiry(session_ref=reference, account_ref=item, at=when, balance_minor=ledger.balance(item))
            inquiries.append(inquiry)
        elif action == "request":
            ledger.request(item)
            ledger.advance(item, "pending", when)
        elif action == "settled":
            ledger.advance(item, "settled", when)
        else:
            # Only settled card purchases can be refunded.
            if ledger.request(item).state == "settled":
                ledger.advance(item, "reversed", when)

    receipts = ledger.receipts
    events = tuple(sorted(
        (ev for receipt in receipts for ev in receipt.transfer_events()),
        key=lambda ev: (ev.occurred_at, ev.available_at, ev.event_id),
    ))
    return BankingRun(
        activity_seed=cfg.activity_seed,
        observation_input_digest=_observation_binding(observed, cfg.activity_seed, accounts, receipts),
        accounts=accounts, receipts=receipts, journals=ledger.journals,
        inquiries=tuple(inquiries), closing_balances=tuple(sorted(ledger.balances.items())),
        transfer_events=events,
    )


def run_phase07_simulation(engine: SimulationEngine, config: BankingConfig | None = None) -> BankingRun:
    """Run the authorized offline simulator and build its isolated financial book."""
    return simulate_banking(*engine.run_with_truth(), config=config)
