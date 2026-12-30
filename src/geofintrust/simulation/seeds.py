"""Independent, cross-process deterministic PRNG stream management for simulation domains.

SEPARATION GUARANTEE:
- Population synthesis, physical mobility, network/sensor noise, and incident-slot
  selection each own a separate integer seed and derive isolated per-entity PRNG
  streams via SHA-256 (never Python's salted built-in ``hash()``).
- Changing one domain's seed never perturbs earlier or orthogonal domains.
"""

from __future__ import annotations

import hashlib
import random
from typing import Literal

from pydantic import Field

from geofintrust.contracts.common import ContractModel

SeedDomain = Literal[
    "population",
    "mobility",
    "network_noise",
    "incident_selection",
]

MAX_SEED_VALUE = (1 << 63) - 1


class SimulationSeeds(ContractModel):
    """Four independently seeded random streams required by Phase 06."""

    population_seed: int = Field(default=601_001, ge=0, le=MAX_SEED_VALUE)
    mobility_seed: int = Field(default=602_002, ge=0, le=MAX_SEED_VALUE)
    network_noise_seed: int = Field(default=603_003, ge=0, le=MAX_SEED_VALUE)
    incident_selection_seed: int = Field(default=604_004, ge=0, le=MAX_SEED_VALUE)

    def seed_for(self, domain: SeedDomain) -> int:
        if domain == "population":
            return self.population_seed
        if domain == "mobility":
            return self.mobility_seed
        if domain == "network_noise":
            return self.network_noise_seed
        if domain == "incident_selection":
            return self.incident_selection_seed
        raise ValueError(f"Unsupported simulation seed domain: {domain!r}")

    def seed_bundle_id(self) -> str:
        """Stable opaque digest identifying a specific four-seed tuple (evaluation use)."""
        raw = (
            f"pop={self.population_seed}|mob={self.mobility_seed}|"
            f"net={self.network_noise_seed}|inc={self.incident_selection_seed}"
        ).encode()
        digest = hashlib.sha256(raw).hexdigest()[:16]
        return f"SIMSEED-{digest}"


class SeededStreamFactory:
    """Derives isolated, cross-process deterministic ``random.Random`` instances."""

    def __init__(self, seeds: SimulationSeeds) -> None:
        self._seeds = seeds

    @property
    def seeds(self) -> SimulationSeeds:
        return self._seeds

    def stream(self, domain: SeedDomain, *scope_parts: str | int) -> random.Random:
        """Return a fresh deterministic PRNG strictly bound to ``domain`` and ``scope_parts``."""
        base_seed = self._seeds.seed_for(domain)
        key_parts = ["geofintrust.sim.v1", domain, str(base_seed), *(str(p) for p in scope_parts)]
        digest = hashlib.sha256("\x1f".join(key_parts).encode()).digest()
        derived_int = int.from_bytes(digest[:16], "big", signed=False)
        return random.Random(derived_int)
