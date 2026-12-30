"""Phase 06 synthetic customers, devices and movement simulation package.

SECURITY BOUNDARY:
Evaluation-only ground-truth models live exclusively in ``geofintrust.simulation.truth``
and are intentionally NOT exported here so observable and feature consumers cannot
accidentally import simulator truth, seeds or scenario labels.
"""

from geofintrust.simulation.config import (
    DEFAULT_LOCAL_TIMEZONE,
    DEFAULT_NUM_CUSTOMERS,
    DEFAULT_NUM_DAYS,
    DEFAULT_START_LOCAL_DATE,
    SIMULATION_CONTRACT_VERSION,
    SimulationBudgetExceededError,
    SimulationConfig,
    SimulationLimits,
    local_wall_to_utc,
)
from geofintrust.simulation.engine import (
    EventFingerprintEntry,
    ObservableSimulationOutput,
    SimObservableEvent,
    SimulationEngine,
    SimulationRunSummary,
    compute_ordered_events_sha256,
    run_phase06_simulation,
)
from geofintrust.simulation.scheduler import DiscreteEventScheduler, ScheduledTask
from geofintrust.simulation.seeds import (
    MAX_SEED_VALUE,
    SeedDomain,
    SeededStreamFactory,
    SimulationSeeds,
)
from geofintrust.simulation.zones import (
    LongDistanceDestination,
    LongDistanceMode,
    RegionalIspEndpoint,
    RegionalZone,
    ZoneCatalog,
    ZoneKind,
    build_zone_catalog,
    offset_wgs84_meters,
)

__all__ = [
    "DEFAULT_LOCAL_TIMEZONE",
    "DEFAULT_NUM_CUSTOMERS",
    "DEFAULT_NUM_DAYS",
    "DEFAULT_START_LOCAL_DATE",
    "MAX_SEED_VALUE",
    "SIMULATION_CONTRACT_VERSION",
    "DiscreteEventScheduler",
    "EventFingerprintEntry",
    "LongDistanceDestination",
    "LongDistanceMode",
    "ObservableSimulationOutput",
    "RegionalIspEndpoint",
    "RegionalZone",
    "ScheduledTask",
    "SeedDomain",
    "SeededStreamFactory",
    "SimObservableEvent",
    "SimulationBudgetExceededError",
    "SimulationConfig",
    "SimulationEngine",
    "SimulationLimits",
    "SimulationRunSummary",
    "SimulationSeeds",
    "ZoneCatalog",
    "ZoneKind",
    "build_zone_catalog",
    "compute_ordered_events_sha256",
    "local_wall_to_utc",
    "offset_wgs84_meters",
    "run_phase06_simulation",
]
