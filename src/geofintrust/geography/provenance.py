"""Geographical dataset provenance, checksum verification, licensing and temporality."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from geofintrust.contracts.common import ContractModel, ImmutableStrTuple, UtcInstant
from geofintrust.geography.coordinates import WGS84_CRS, BoundingBox

SHA256_RE = r"^[0-9a-f]{64}$"
GEO_MANIFEST_SCHEMA_VERSION = "1.0"


class ProvenanceError(ValueError):
    """Raised when geographical dataset provenance, checksums, or CRS checks fail."""


def require_utc_instant(value: datetime, label: str) -> datetime:
    """Validate that ``value`` is strictly a timezone-aware UTC datetime (offset == 0)."""
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() != timedelta(0)
    ):
        raise ValueError(f"{label} must be a timezone-aware UTC datetime (offset +00:00)")
    return value.astimezone(UTC)


class SourceDatasetRecord(ContractModel):
    """Provenance, licence, CRS and checksum metadata for one official source dataset."""

    source_id: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    source_organisation: str = Field(min_length=2, max_length=128)
    official_source_url: str = Field(min_length=8, max_length=512, pattern=r"^https://\S+$")
    dataset_version_or_publication_date: str = Field(min_length=4, max_length=64)
    source_published_at: UtcInstant
    acquired_at: UtcInstant
    geographic_coverage: str = Field(min_length=4, max_length=256)
    licence_name: str = Field(min_length=2, max_length=128)
    licence_id: str = Field(min_length=2, max_length=64)
    licence_url: str = Field(min_length=8, max_length=512, pattern=r"^https://\S+$")
    attribution_text: str = Field(min_length=4, max_length=256)
    redistribution_conditions: str = Field(min_length=4, max_length=512)
    source_artifact_filename: str = Field(min_length=3, max_length=128)
    source_artifact_bytes: int = Field(gt=0)
    source_artifact_sha256: str = Field(min_length=64, max_length=64, pattern=SHA256_RE)
    original_crs: str = Field(min_length=4, max_length=64)
    destination_crs: Literal["EPSG:4326"] = WGS84_CRS
    axis_order_convention: str = Field(min_length=4, max_length=128)
    transformation_method: str = Field(min_length=4, max_length=256)
    transformation_software_versions: str = Field(min_length=4, max_length=256)

    @model_validator(mode="after")
    def _check_dates(self) -> SourceDatasetRecord:
        if self.source_published_at > self.acquired_at:
            raise ValueError("source_published_at cannot be later than acquired_at")
        return self


class DerivedArtifactRecord(ContractModel):
    """Checksum and feature accounting for one derived redistributable dataset file."""

    artifact_id: str = Field(min_length=2, max_length=64)
    relative_filename: str = Field(min_length=3, max_length=128)
    media_type: str = Field(min_length=3, max_length=64)
    size_bytes: int = Field(gt=0)
    sha256: str = Field(min_length=64, max_length=64, pattern=SHA256_RE)
    source_ids: ImmutableStrTuple = Field(min_length=1)
    licence_ids: ImmutableStrTuple = Field(min_length=1)
    crs: Literal["EPSG:4326"] = WGS84_CRS
    axis_order: Literal["longitude,latitude"] = "longitude,latitude"
    imported_count: int = Field(ge=0)
    rejected_count: int = Field(ge=0)
    skipped_count: int = Field(ge=0)


class RoutingProfileSpec(ContractModel):
    """Declared deterministic routing profile, speed assumptions and explicit limitations."""

    profile_id: str = Field(min_length=3, max_length=64)
    transport_mode: Literal["motor_vehicle"] = "motor_vehicle"
    cost_metric: Literal["road_distance_meters"] = "road_distance_meters"
    allowed_road_classes: ImmutableStrTuple = Field(min_length=1)
    excluded_access_values: ImmutableStrTuple = Field(min_length=1)
    respects_oneway: bool = True
    max_snap_distance_meters: float = Field(gt=0.0, le=10_000.0)
    max_visited_nodes: int = Field(gt=0, le=500_000)
    default_speeds_kph: dict[str, float]
    limitations: ImmutableStrTuple = Field(min_length=1)


class DatasetProvenanceManifest(ContractModel):
    """Complete machine-readable geographical dataset manifest."""

    schema_version: Literal["1.0"] = GEO_MANIFEST_SCHEMA_VERSION
    dataset_id: str = Field(min_length=3, max_length=64, pattern=r"^[A-Z0-9][A-Z0-9_-]*$")
    dataset_version: str = Field(min_length=3, max_length=64)
    dataset_version_id: str = Field(min_length=5, max_length=64)
    data_classification: Literal["public_licensed_reference", "synthetic_test_fixture"]
    source_code_licence_separation_note: str = Field(min_length=16, max_length=512)
    source_published_at: UtcInstant
    acquired_at: UtcInstant
    available_at: UtcInstant
    effective_from: UtcInstant
    effective_until: UtcInstant | None = None
    coverage_bbox: BoundingBox
    original_crs_summary: str = Field(min_length=4, max_length=128)
    destination_crs: Literal["EPSG:4326"] = WGS84_CRS
    axis_order_convention: str = Field(min_length=4, max_length=128)
    sources: tuple[SourceDatasetRecord, ...] = Field(min_length=1)
    derived_artifacts: tuple[DerivedArtifactRecord, ...] = Field(min_length=1)
    filtering_and_simplification_rules: ImmutableStrTuple = Field(min_length=1)
    routing_profile: RoutingProfileSpec
    known_limitations: ImmutableStrTuple = Field(min_length=1)
    reproducible_import_procedure: ImmutableStrTuple = Field(min_length=1)
    derived_bundle_sha256: str = Field(min_length=64, max_length=64, pattern=SHA256_RE)

    @field_validator("sources", "derived_artifacts", mode="before")
    @classmethod
    def _coerce_tuples(cls, value: Any) -> Any:
        if isinstance(value, list):
            return tuple(value)
        return value

    @model_validator(mode="after")
    def _check_manifest_invariants(self) -> DatasetProvenanceManifest:
        if self.source_published_at > self.acquired_at:
            raise ValueError("source_published_at cannot be later than acquired_at")
        if self.acquired_at > self.available_at:
            raise ValueError("acquired_at cannot be later than available_at")
        if self.effective_until is not None and self.effective_until <= self.effective_from:
            raise ValueError("effective_until must be later than effective_from")
        source_ids = {s.source_id for s in self.sources}
        if len(source_ids) != len(self.sources):
            raise ValueError("Duplicate source_id in dataset manifest")
        seen_artifacts: set[str] = set()
        for art in self.derived_artifacts:
            if art.artifact_id in seen_artifacts:
                raise ValueError(f"Duplicate artifact_id in dataset manifest: {art.artifact_id}")
            seen_artifacts.add(art.artifact_id)
            unknown_src = [sid for sid in art.source_ids if sid not in source_ids]
            if unknown_src:
                raise ValueError(f"Artifact {art.artifact_id} cites unknown sources: {unknown_src}")
        expected_bundle_hash = compute_bundle_digest(self.derived_artifacts)
        if self.derived_bundle_sha256 != expected_bundle_hash:
            raise ValueError("derived_bundle_sha256 does not match derived_artifacts checksums")
        return self

    def required_attributions(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(s.attribution_text for s in self.sources))

    def canonical_manifest_sha256(self) -> str:
        payload = json.dumps(
            self.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()


class DatasetTemporalityResolution(ContractModel):
    """Point-in-time geographical dataset coverage resolution with explicit temporal separation."""

    requested_as_of: UtcInstant | None = None
    observation_occurred_at: UtcInstant | None = None
    observation_available_at: UtcInstant | None = None
    dataset_version_id: str | None = None
    source_published_at: UtcInstant | None = None
    acquired_at: UtcInstant | None = None
    dataset_imported_at: UtcInstant | None = None
    dataset_activated_at: UtcInstant | None = None
    dataset_activation_recorded_at: UtcInstant | None = None
    dataset_available_at: UtcInstant | None = None
    dataset_effective_from: UtcInstant | None = None
    dataset_effective_until: UtcInstant | None = None
    reference_temporality: Literal[
        "point_in_time_available",
        "explicit_version_pinned",
        "retrospective_modern_extract",
        "historical_reference_unavailable",
        "no_active_dataset",
    ]
    historical_existence_unproven: bool
    note: str = Field(min_length=4, max_length=512)


def compute_file_sha256(path: Path) -> str:
    """Stream-compute SHA-256 hex digest of a file with bounded memory."""
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(65_536):
            hasher.update(chunk)
    return hasher.hexdigest()


def compute_bundle_digest(artifacts: tuple[DerivedArtifactRecord, ...]) -> str:
    """Compute a deterministic digest across all derived artifact filenames and SHA-256 digests."""
    canonical = json.dumps(
        [
            {"artifact_id": a.artifact_id, "file": a.relative_filename, "sha256": a.sha256}
            for a in sorted(artifacts, key=lambda x: x.artifact_id)
        ],
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def load_and_verify_manifest(bundle_dir: Path) -> DatasetProvenanceManifest:
    """Load ``manifest.json`` from ``bundle_dir`` and verify every derived artifact checksum."""
    manifest_path = bundle_dir / "manifest.json"
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise ProvenanceError(f"Missing or invalid dataset manifest at {manifest_path.name}")
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest = DatasetProvenanceManifest.model_validate(raw)
    except Exception as exc:
        raise ProvenanceError(f"Invalid dataset provenance manifest: {exc}") from exc

    for art in manifest.derived_artifacts:
        rel = Path(art.relative_filename)
        if rel.is_absolute() or ".." in rel.parts:
            raise ProvenanceError(f"Unsafe relative artifact filename: {art.relative_filename}")
        target = bundle_dir / rel
        if not target.is_file() or target.is_symlink():
            raise ProvenanceError(f"Missing derived dataset artifact: {art.relative_filename}")
        actual_size = target.stat().st_size
        if actual_size != art.size_bytes:
            raise ProvenanceError(
                f"Artifact size mismatch for {art.relative_filename}: "
                f"expected {art.size_bytes}, got {actual_size}"
            )
        actual_sha = compute_file_sha256(target)
        if actual_sha != art.sha256:
            raise ProvenanceError(
                f"Checksum mismatch for {art.relative_filename}: "
                f"expected {art.sha256}, got {actual_sha}"
            )
    return manifest


def manifest_ineligibility_reasons(
    manifest: DatasetProvenanceManifest,
    as_of: datetime,
) -> tuple[str, ...]:
    """Return explicit temporal ineligibility reasons for ``manifest`` at UTC cutoff ``as_of``."""
    as_of_utc = require_utc_instant(as_of, "as_of")
    reasons: list[str] = []
    if manifest.source_published_at > as_of_utc:
        reasons.append("source_published_at after cutoff")
    if manifest.acquired_at > as_of_utc:
        reasons.append("acquired_at after cutoff")
    if manifest.available_at > as_of_utc:
        reasons.append("available_at after cutoff")
    if manifest.effective_from > as_of_utc:
        reasons.append("effective_from after cutoff")
    if manifest.effective_until is not None and as_of_utc >= manifest.effective_until:
        reasons.append("outside effective window (effective_until reached)")
    return tuple(reasons)


def build_temporality_resolution(
    manifest: DatasetProvenanceManifest,
    *,
    requested_as_of: datetime | None,
    observation_occurred_at: datetime | None,
    observation_available_at: datetime | None,
    dataset_imported_at: datetime | None = None,
    dataset_activated_at: datetime | None = None,
    dataset_activation_recorded_at: datetime | None = None,
    explicit_pinned: bool = False,
    retrospective_override: bool = False,
    note_override: str | None = None,
) -> DatasetTemporalityResolution:
    """Construct a strict UTC ``DatasetTemporalityResolution`` for a resolved manifest."""
    as_of_utc = require_utc_instant(requested_as_of, "as_of") if requested_as_of is not None else None
    occ_utc = (
        require_utc_instant(observation_occurred_at, "observation_occurred_at")
        if observation_occurred_at is not None
        else None
    )
    avail_utc = (
        require_utc_instant(observation_available_at, "observation_available_at")
        if observation_available_at is not None
        else None
    )
    imp_utc = (
        require_utc_instant(dataset_imported_at, "dataset_imported_at")
        if dataset_imported_at is not None
        else None
    )
    act_utc = (
        require_utc_instant(dataset_activated_at, "dataset_activated_at")
        if dataset_activated_at is not None
        else None
    )
    act_rec_utc = (
        require_utc_instant(dataset_activation_recorded_at, "dataset_activation_recorded_at")
        if dataset_activation_recorded_at is not None
        else None
    )

    obs_predates_dataset = occ_utc is not None and occ_utc < manifest.effective_from
    unproven = retrospective_override or obs_predates_dataset

    if retrospective_override:
        temporality: Literal[
            "point_in_time_available",
            "explicit_version_pinned",
            "retrospective_modern_extract",
            "historical_reference_unavailable",
            "no_active_dataset",
        ] = "retrospective_modern_extract"
        default_note = (
            "Retrospective contextual reference only: no dataset was available at the "
            "requested historical cutoff; newer map data does not prove historical existence."
        )
    elif explicit_pinned:
        temporality = "retrospective_modern_extract" if obs_predates_dataset else "explicit_version_pinned"
        default_note = (
            "Explicitly requested dataset version resolved; observation predates extract effective_from."
            if obs_predates_dataset
            else (
                "Explicitly requested geographical dataset version resolved for version-pinned "
                "inspection (not an assertion of historical operational availability)."
            )
        )
    elif obs_predates_dataset:
        temporality = "retrospective_modern_extract"
        default_note = (
            "Observation occurred prior to extract publication/effective date; "
            "modern map features do not prove historical physical existence."
        )
    else:
        temporality = "point_in_time_available"
        default_note = (
            "Point-in-time geographical dataset available and effective at cutoff."
            if as_of_utc is not None
            else "Explicitly active geographical reference dataset resolved."
        )

    return DatasetTemporalityResolution(
        requested_as_of=as_of_utc,
        observation_occurred_at=occ_utc,
        observation_available_at=avail_utc,
        dataset_version_id=manifest.dataset_version_id,
        source_published_at=manifest.source_published_at,
        acquired_at=manifest.acquired_at,
        dataset_imported_at=imp_utc,
        dataset_activated_at=act_utc,
        dataset_activation_recorded_at=act_rec_utc,
        dataset_available_at=manifest.available_at,
        dataset_effective_from=manifest.effective_from,
        dataset_effective_until=manifest.effective_until,
        reference_temporality=temporality,
        historical_existence_unproven=unproven,
        note=note_override or default_note,
    )


def resolve_dataset_temporality(
    manifests: tuple[DatasetProvenanceManifest, ...],
    *,
    as_of: datetime | None = None,
    observation_occurred_at: datetime | None = None,
    observation_available_at: datetime | None = None,
    allow_retrospective_reference: bool = False,
    active_dataset_version_id: str | None = None,
    explicit_dataset_version_id: str | None = None,
) -> tuple[DatasetProvenanceManifest | None, DatasetTemporalityResolution]:
    """Resolve the authoritative standalone-bundle dataset version strictly with UTC validation.

    - Enforces timezone-aware UTC timestamps (rejecting naive or non-zero-offset inputs).
    - Respects ``explicit_dataset_version_id`` when explicitly requested.
    - Respects ``active_dataset_version_id`` for current (``as_of=None``) and retrospective queries;
      if ``active_dataset_version_id`` is explicitly ``""`` (none active), returns
      ``no_active_dataset`` instead of silently choosing a staged or superseded version.
    """
    as_of_utc = require_utc_instant(as_of, "as_of") if as_of is not None else None
    occ_utc = (
        require_utc_instant(observation_occurred_at, "observation_occurred_at")
        if observation_occurred_at is not None
        else None
    )
    avail_utc = (
        require_utc_instant(observation_available_at, "observation_available_at")
        if observation_available_at is not None
        else None
    )

    by_id = {m.dataset_version_id: m for m in manifests}

    if explicit_dataset_version_id is not None:
        if explicit_dataset_version_id not in by_id:
            raise LookupError(f"Unknown geographical dataset version: {explicit_dataset_version_id}")
        chosen = by_id[explicit_dataset_version_id]
        if as_of_utc is None:
            return chosen, build_temporality_resolution(
                chosen,
                requested_as_of=None,
                observation_occurred_at=occ_utc,
                observation_available_at=avail_utc,
                explicit_pinned=True,
            )

        reasons = manifest_ineligibility_reasons(chosen, as_of_utc)
        if not reasons:
            return chosen, build_temporality_resolution(
                chosen,
                requested_as_of=as_of_utc,
                observation_occurred_at=occ_utc,
                observation_available_at=avail_utc,
            )

        joined = "; ".join(reasons)
        if allow_retrospective_reference:
            return chosen, build_temporality_resolution(
                chosen,
                requested_as_of=as_of_utc,
                observation_occurred_at=occ_utc,
                observation_available_at=avail_utc,
                retrospective_override=True,
                note_override=(
                    f"Retrospective contextual reference only: explicitly requested dataset "
                    f"'{chosen.dataset_version_id}' is ineligible at cutoff {as_of_utc.isoformat()} "
                    f"({joined}); newer map data does not prove historical existence."
                ),
            )

        return None, DatasetTemporalityResolution(
            requested_as_of=as_of_utc,
            observation_occurred_at=occ_utc,
            observation_available_at=avail_utc,
            dataset_version_id=None,
            reference_temporality="historical_reference_unavailable",
            historical_existence_unproven=True,
            note=(
                f"Explicitly requested dataset '{chosen.dataset_version_id}' is ineligible at "
                f"cutoff {as_of_utc.isoformat()} ({joined}); refusing to substitute another dataset."
            ),
        )

    if not manifests:
        return None, DatasetTemporalityResolution(
            requested_as_of=as_of_utc,
            observation_occurred_at=occ_utc,
            observation_available_at=avail_utc,
            reference_temporality="no_active_dataset" if as_of_utc is None else "historical_reference_unavailable",
            historical_existence_unproven=True,
            note="No geographical reference dataset versions are registered.",
        )

    active_manifest: DatasetProvenanceManifest | None
    if active_dataset_version_id is not None:
        active_manifest = by_id.get(active_dataset_version_id) if active_dataset_version_id else None
    else:
        active_manifest = max(
            manifests, key=lambda m: (m.available_at, m.effective_from, m.dataset_version_id)
        )

    if as_of_utc is None:
        if active_manifest is None:
            return None, DatasetTemporalityResolution(
                requested_as_of=None,
                observation_occurred_at=occ_utc,
                observation_available_at=avail_utc,
                reference_temporality="no_active_dataset",
                historical_existence_unproven=True,
                note="No geographical reference dataset version is currently active.",
            )
        return active_manifest, build_temporality_resolution(
            active_manifest,
            requested_as_of=None,
            observation_occurred_at=occ_utc,
            observation_available_at=avail_utc,
        )

    eligible = [m for m in manifests if not manifest_ineligibility_reasons(m, as_of_utc)]
    if eligible:
        chosen = max(eligible, key=lambda m: (m.available_at, m.effective_from, m.dataset_version_id))
        return chosen, build_temporality_resolution(
            chosen,
            requested_as_of=as_of_utc,
            observation_occurred_at=occ_utc,
            observation_available_at=avail_utc,
        )

    if allow_retrospective_reference:
        if active_manifest is None:
            return None, DatasetTemporalityResolution(
                requested_as_of=as_of_utc,
                observation_occurred_at=occ_utc,
                observation_available_at=avail_utc,
                reference_temporality="no_active_dataset",
                historical_existence_unproven=True,
                note="No active geographical dataset is available for retrospective contextualization.",
            )
        return active_manifest, build_temporality_resolution(
            active_manifest,
            requested_as_of=as_of_utc,
            observation_occurred_at=occ_utc,
            observation_available_at=avail_utc,
            retrospective_override=True,
        )

    return None, DatasetTemporalityResolution(
        requested_as_of=as_of_utc,
        observation_occurred_at=occ_utc,
        observation_available_at=avail_utc,
        reference_temporality="historical_reference_unavailable",
        historical_existence_unproven=True,
        note=(
            "Historical geographical coverage unavailable at requested cutoff "
            "(no registered dataset version was available and effective by cutoff)."
        ),
    )
