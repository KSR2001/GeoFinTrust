"""Single-process synthetic bank. No payment transport or external account resolver."""

from __future__ import annotations

import hashlib
from datetime import datetime
from threading import RLock
from typing import Literal

from pydantic import Field, TypeAdapter, model_validator

from geofintrust.contracts.common import (
    ContractModel,
    EvidenceId,
    OpaqueRef,
    PositiveMinorAmount,
    TenantId,
    TraceId,
    UtcInstant,
)
from geofintrust.contracts.events import TransferIntentEvent

Kind = Literal["salary", "transfer", "external_transfer", "bill", "card", "atm"]
State = Literal["requested", "pending", "settled", "refused", "reversed"]
Channel = Literal["web", "mobile", "api", "branch_sim", "card", "atm"]


class LedgerConflict(ValueError):
    """The operation cannot be applied to this synthetic book."""


class Account(ContractModel):
    account_ref: OpaqueRef
    subject_ref: OpaqueRef
    currency: Literal["EUR"] = "EUR"


class Payment(ContractModel):
    """An exact synthetic request. A retry must reproduce every field."""

    tenant_id: TenantId
    intent_ref: OpaqueRef
    intent_version: int = Field(default=1, ge=1, le=1000)
    idempotency_key: OpaqueRef
    subject_ref: OpaqueRef
    account_ref: OpaqueRef
    beneficiary_ref: OpaqueRef
    session_ref: OpaqueRef
    trace_id: TraceId
    kind: Kind
    channel: Channel
    amount_minor: PositiveMinorAmount
    currency: Literal["EUR"] = "EUR"
    requested_at: UtcInstant
    expires_at: UtcInstant

    @model_validator(mode="after")
    def check_request(self) -> Payment:
        if self.expires_at <= self.requested_at:
            raise ValueError("Invalid request window")
        if self.kind in ("salary", "card", "atm"):
            if self.channel != {"salary": "api", "card": "card", "atm": "atm"}[self.kind]:
                raise ValueError("Incompatible channel")
        elif self.channel in ("card", "atm"):
            raise ValueError("Unsupported transfer channel")
        return self


class Entry(ContractModel):
    account_ref: OpaqueRef
    side: Literal["debit", "credit"]
    amount_minor: PositiveMinorAmount
    currency: Literal["EUR"] = "EUR"


class Journal(ContractModel):
    tenant_id: TenantId
    journal_id: EvidenceId
    intent_ref: OpaqueRef
    posted_at: UtcInstant
    entries: tuple[Entry, Entry]
    reversal_of: EvidenceId | None = None

    @model_validator(mode="after")
    def check_pair(self) -> Journal:
        debit, credit = self.entries
        if (
            debit.side != "debit" or credit.side != "credit"
            or debit.account_ref == credit.account_ref
            or debit.currency != credit.currency or debit.amount_minor != credit.amount_minor
        ):
            raise ValueError("Unbalanced or invalid journal")
        return self


class Transition(ContractModel):
    state: State
    at: UtcInstant
    journal: Journal | None = None
    reason: Literal["expired", "insufficient_funds", "declined"] | None = None


class DecisionSnapshot(ContractModel):
    """The financial facts supplied to the offline decision at request time."""

    payment: Payment
    new_beneficiary: bool
    available_at: UtcInstant


class Receipt(ContractModel):
    payment: Payment
    new_beneficiary: bool
    history: tuple[Transition, ...]

    @property
    def state(self) -> State:
        return self.history[-1].state

    def decision_at(self, *, tenant_id: str, cutoff: datetime) -> DecisionSnapshot:
        """Return only request-time information, independent of subsequent outcomes."""
        if tenant_id != self.payment.tenant_id:
            raise LedgerConflict("Wrong decision scope")
        instant = TypeAdapter(UtcInstant).validate_python(cutoff, strict=True)
        if instant < self.payment.requested_at:
            raise LedgerConflict("Request is outside the decision cutoff")
        return DecisionSnapshot(
            payment=self.payment,
            new_beneficiary=self.new_beneficiary,
            available_at=self.payment.requested_at,
        )

    def transfer_events(self) -> tuple[TransferIntentEvent, ...]:
        """Project compatible v1 evidence. Pending stays internal to the book."""
        req = self.payment
        if req.kind not in ("transfer", "external_transfer", "bill"):
            return ()
        data = req.model_dump(exclude={"requested_at", "kind", "expires_at"})
        types = {
            "requested": "transfer.requested", "settled": "transfer.posted",
            "refused": "transfer.refused", "reversed": "transfer.reversed",
        }
        result = []
        for step in self.history:
            if step.state == "pending":
                continue
            result.append(TransferIntentEvent(
                **data,
                source="sim-ledger",
                event_id=_reference("EV", req, step.state),
                event_type=types[step.state],
                occurred_at=step.at,
                received_at=step.at,
                available_at=step.at,
                expires_at=req.expires_at,
                new_beneficiary=self.new_beneficiary,
            ))
        return tuple(result)


def _reference(prefix: str, req: Payment, state: State) -> str:
    logical = f"ledger-07|{req.tenant_id}|{req.intent_ref}|{state}"
    return prefix + "-" + hashlib.sha256(logical.encode()).hexdigest()[:32].upper()


_CLEARING = {
    "salary": "CLEAR-PAYROLL",
    "bill": "CLEAR-BILL",
    "external_transfer": "CLEAR-TRANSFER",
    "card": "CLEAR-CARD",
    "atm": "CLEAR-CASH",
}


class SyntheticLedger:
    """One trusted offline scenario per tenant-scoped book, serialized by a local lock.

    Customer deposits are liabilities. A credit increases the customer balance.
    Signed clearing balances represent the external side of each transaction.
    """

    def __init__(self, tenant_id: str, accounts: tuple[Account, ...], *, max_requests: int = 50_000):
        tenant_id = TypeAdapter(TenantId).validate_python(tenant_id, strict=True)
        if type(max_requests) is not int or not 1 <= max_requests <= 250_000:
            raise ValueError("Invalid request budget")
        if not 1 <= len(accounts) <= 10_000:
            raise ValueError("Invalid account count")
        self._owners: dict[str, str] = {}
        for account in accounts:
            acct = Account.model_validate(account.model_dump())
            if acct.account_ref in self._owners or acct.account_ref.startswith("CLEAR-"):
                raise LedgerConflict("Duplicate or reserved account")
            self._owners[acct.account_ref] = acct.subject_ref
        self._tenant = tenant_id
        self._limit = max_requests
        self._lock = RLock()
        self._balances = dict.fromkeys((*self._owners, *_CLEARING.values()), 0)
        self._by_key: dict[str, Receipt] = {}
        self._intents: set[str] = set()
        self._known: set[tuple[str, str]] = set()
        self._journals: list[Journal] = []
        self._clock: datetime | None = None

    @property
    def balances(self) -> dict[str, int]:
        with self._lock:
            return self._balances.copy()

    def balance(self, account_ref: str) -> int:
        with self._lock:
            return self._balances[account_ref]

    @property
    def journals(self) -> tuple[Journal, ...]:
        with self._lock:
            return tuple(self._journals)

    @property
    def receipts(self) -> tuple[Receipt, ...]:
        with self._lock:
            return tuple(self._by_key.values())

    def _check_time(self, at: datetime) -> None:
        if self._clock is not None and at < self._clock:
            raise LedgerConflict("Cannot backdate a new ledger transition")

    def request(self, payment: Payment) -> Receipt:
        req = Payment.model_validate(payment.model_dump())
        with self._lock:
            if req.tenant_id != self._tenant or self._owners.get(req.account_ref) != req.subject_ref:
                raise LedgerConflict("Invalid tenant or account owner")
            prior = self._by_key.get(req.idempotency_key)
            if prior is not None:
                if prior.payment != req:
                    raise LedgerConflict("Conflicting retry")
                return prior
            if req.intent_ref in self._intents:
                raise LedgerConflict("Intent already bound to another request")
            if len(self._by_key) >= self._limit:
                raise LedgerConflict("Ledger request budget exhausted")
            self._check_time(req.requested_at)
            if req.kind == "transfer":
                if req.beneficiary_ref not in self._owners or req.beneficiary_ref == req.account_ref:
                    raise LedgerConflict("Invalid internal destination")
            elif req.beneficiary_ref in self._balances or req.beneficiary_ref.startswith("CLEAR-"):
                raise LedgerConflict("External counterparty must be separate from ledger accounts")
            receipt = Receipt(
                payment=req,
                new_beneficiary=req.kind != "salary" and (req.account_ref, req.beneficiary_ref) not in self._known,
                history=(Transition(state="requested", at=req.requested_at),),
            )
            self._by_key[req.idempotency_key] = receipt
            self._intents.add(req.intent_ref)
            self._clock = req.requested_at
            return receipt

    def advance(
        self, payment: Payment, target: Literal["pending", "settled", "refused", "reversed"], at: datetime
    ) -> Receipt:
        """Apply one target state. A replay returns the current immutable receipt."""
        req = Payment.model_validate(payment.model_dump())
        if target not in ("pending", "settled", "refused", "reversed"):
            raise LedgerConflict("Unsupported payment target")
        step = Transition(state=target, at=at)
        with self._lock:
            old = self._by_key.get(req.idempotency_key)
            if old is None or old.payment != req:
                raise LedgerConflict("Unknown or changed payment")
            if any(item.state == target for item in old.history):
                return old
            if old.state == "refused" and (
                target == "settled"
                or (target == "pending" and old.history[-1].reason == "expired")
            ):
                return old
            allowed = {
                "requested": ("pending", "refused"),
                "pending": ("settled", "refused"),
                "settled": ("reversed",),
            }
            if target not in allowed.get(old.state, ()):
                raise LedgerConflict("Invalid payment transition")
            self._check_time(step.at)
            if target == "refused":
                step = Transition(state="refused", at=step.at, reason="declined")
            elif target != "reversed" and step.at >= req.expires_at:
                step = Transition(state="refused", at=step.at, reason="expired")
            elif target in ("settled", "reversed"):
                step = self._posting(old, step)

            result = Receipt(payment=req, new_beneficiary=old.new_beneficiary, history=(*old.history, step))
            if step.journal is not None:
                debit, credit = step.journal.entries
                self._balances[debit.account_ref] -= debit.amount_minor
                self._balances[credit.account_ref] += credit.amount_minor
                self._journals.append(step.journal)
                if step.state == "settled" and req.kind != "salary":
                    self._known.add((req.account_ref, req.beneficiary_ref))
            self._by_key[req.idempotency_key] = result
            self._clock = step.at
            return result

    def _posting(self, old: Receipt, step: Transition) -> Transition:
        req = old.payment
        original = old.history[-1].journal
        if step.state == "reversed":
            if original is None:
                raise LedgerConflict("Missing original journal")
            debit, credit = original.entries[1].account_ref, original.entries[0].account_ref
        elif req.kind == "salary":
            debit, credit = _CLEARING["salary"], req.account_ref
        else:
            debit, credit = req.account_ref, _CLEARING.get(req.kind, req.beneficiary_ref)
        if debit in self._owners and self._balances[debit] < req.amount_minor:
            if step.state == "reversed":
                raise LedgerConflict("Insufficient funds to reverse")
            return Transition(state="refused", at=step.at, reason="insufficient_funds")
        journal = Journal(
            tenant_id=req.tenant_id, journal_id=_reference("J", req, step.state),
            intent_ref=req.intent_ref, posted_at=step.at,
            entries=(
                Entry(account_ref=debit, side="debit", amount_minor=req.amount_minor),
                Entry(account_ref=credit, side="credit", amount_minor=req.amount_minor),
            ),
            reversal_of=original.journal_id if original else None,
        )
        return Transition(state=step.state, at=step.at, journal=journal)
