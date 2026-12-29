"""Declared fictional example policy DEMO-PAY@1 for Phase 04 deterministic rules.

This fictional policy mirrors ``docs/grc/CONTROL_LIBRARY.md`` and
``docs/runbooks/INVESTIGATE.md`` (``RB-TRANSFER@1``). It establishes a simulated
control environment for synthetic testing and carries no legal or institutional
authority.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, Field, model_validator

from geofintrust.contracts.common import (
    ContractModel,
    EvidenceId,
    PolicyRevision,
    SourceId,
    UtcInstant,
)

RULE_ENGINE_VERSION = "det-rules-v1.0"
_POLICY_REVISION_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]*@[0-9]+$")


def _to_tuple(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return value


class PolicySourceRequirement(ContractModel):
    """Required observable event source and freshness budget under a declared policy."""

    source: SourceId
    role: Literal["identity", "network", "bank", "verification"]
    freshness_budget_seconds: int = Field(ge=0, le=86_400)
    owner_role: str = Field(min_length=2, max_length=64)

    @property
    def freshness_budget(self) -> timedelta:
        return timedelta(seconds=self.freshness_budget_seconds)


class PolicyControlSpec(ContractModel):
    """Declared control metadata bound to a policy revision and clause locator."""

    control_id: EvidenceId
    clause_locator: str = Field(min_length=1, max_length=64)
    owner_role: str = Field(min_length=2, max_length=64)
    test_version: str = Field(min_length=1, max_length=64)
    summary: str = Field(min_length=3, max_length=256)


class PolicyDefinition(ContractModel):
    """Immutable declared policy definition for deterministic rule evaluation."""

    policy_revision: PolicyRevision
    status: Literal["declared_example"] = "declared_example"
    effective_from: UtcInstant
    effective_until: UtcInstant
    scope: str = Field(min_length=3, max_length=256)
    runbook_revision: PolicyRevision
    rule_engine_version: str = Field(min_length=1, max_length=64)
    required_sources: Annotated[
        tuple[PolicySourceRequirement, ...],
        BeforeValidator(_to_tuple),
        Field(min_length=1),
    ]
    controls: Annotated[
        tuple[PolicyControlSpec, ...],
        BeforeValidator(_to_tuple),
        Field(min_length=1),
    ]

    @model_validator(mode="after")
    def _check_window(self) -> PolicyDefinition:
        if self.effective_from >= self.effective_until:
            raise ValueError("effective_from must precede effective_until")
        return self

    def source_requirement(self, source: str) -> PolicySourceRequirement | None:
        for req in self.required_sources:
            if req.source == source:
                return req
        return None


DEMO_PAY_V1 = PolicyDefinition(
    policy_revision="DEMO-PAY@1",
    status="declared_example",
    effective_from=datetime(2026, 10, 1, 0, 0, 0, tzinfo=UTC),
    effective_until=datetime(2027, 1, 1, 0, 0, 0, tzinfo=UTC),
    scope="demo web transfers to new beneficiaries",
    runbook_revision="RB-TRANSFER@1",
    rule_engine_version=RULE_ENGINE_VERSION,
    required_sources=(
        PolicySourceRequirement(
            source="demo-idp",
            role="identity",
            freshness_budget_seconds=300,
            owner_role="identity-risk-lead",
        ),
        PolicySourceRequirement(
            source="demo-edge",
            role="network",
            freshness_budget_seconds=300,
            owner_role="identity-risk-lead",
        ),
        PolicySourceRequirement(
            source="demo-bank",
            role="bank",
            freshness_budget_seconds=300,
            owner_role="payment-operations",
        ),
        PolicySourceRequirement(
            source="demo-verify",
            role="verification",
            freshness_budget_seconds=180,
            owner_role="payment-operations",
        ),
    ),
    controls=(
        PolicyControlSpec(
            control_id="C-VERIFY",
            clause_locator="clause-1",
            owner_role="payment-operations",
            test_version="verify-v1",
            summary=(
                "For an in-scope web transfer to a new beneficiary, require matching "
                "verification before posting (intent, payee, amount, currency)."
            ),
        ),
        PolicyControlSpec(
            control_id="C-REVIEW",
            clause_locator="clause-2",
            owner_role="fraud-lead",
            test_version="review-v1",
            summary=(
                "An open fraud review requires a named reviewer disposition; missing "
                "disposition remains insufficient evidence."
            ),
        ),
        PolicyControlSpec(
            control_id="C-GEO",
            clause_locator="clause-3",
            owner_role="identity-risk-lead",
            test_version="geo-v1",
            summary=(
                "Network-only endpoints cannot establish physical location or physical "
                "travel; missing physical observations remain explicitly unknown."
            ),
        ),
    ),
)

_DECLARED_POLICIES: dict[str, PolicyDefinition] = {
    DEMO_PAY_V1.policy_revision: DEMO_PAY_V1,
}


def validate_policy_revision_format(policy_revision: str) -> str:
    """Validate strict PolicyRevision syntax without silently rewriting values."""
    if not isinstance(policy_revision, str) or not (3 <= len(policy_revision) <= 64):
        raise ValueError("policy_revision must be a valid PolicyRevision string (e.g. DEMO-PAY@1)")
    if not _POLICY_REVISION_RE.fullmatch(policy_revision):
        raise ValueError("policy_revision must match NAME@REVISION format (e.g. DEMO-PAY@1)")
    return policy_revision


def get_declared_policy(policy_revision: str) -> PolicyDefinition | None:
    """Resolve an explicitly declared example policy revision, or None if unmapped."""
    validated = validate_policy_revision_format(policy_revision)
    return _DECLARED_POLICIES.get(validated)
