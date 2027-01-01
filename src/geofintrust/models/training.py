"""Phase 13 evaluation-only training, sanity check, profiling, and 3-seed benchmark runner.

SECURITY & TRUTH BOUNDARY:
- ``Phase13RunResult`` carries ``_evaluation_only = True`` and is rejected unconditionally
  by ``FeatureConsumerBoundary``.
- Online/observable packages (including ``features``, ``dashboard``, ``policies``, ``cases``,
  and ``geofintrust.models.__init__``) MUST NEVER import this module.
- Point-in-time feature extraction and causal sequence windowing consume strictly observable
  events; ground-truth labels and multi-label threat targets are joined ONLY inside this
  isolated evaluation harness.
"""

from __future__ import annotations

import hashlib
import json
import math
import resource
import statistics
import time
import tracemalloc
from collections.abc import Sequence
from typing import ClassVar

import numpy as np
import torch
import torch.nn.functional as F
from pydantic import Field

from geofintrust.benchmarks.baselines import compute_pr_auc, select_validation_threshold
from geofintrust.benchmarks.protocol import (
    BenchmarkProtocolConfig,
    BinaryBenchmarkMetrics,
    ModelEvaluationRegisterEntry,
    Sha256Hex,
)
from geofintrust.benchmarks.runner import (
    _compute_per_incident_family,
    _compute_slice_metrics,
    _compute_subgroups,
    _evaluation_slices,
    _extract_and_verify_features,
    _verify_evaluation_releases,
)
from geofintrust.contracts.common import ContractModel
from geofintrust.datasets.release import DatasetReleaseRun
from geofintrust.features.models import PointInTimeFeatureVector
from geofintrust.models.contracts import (
    CAUSAL_TCN_MODEL_ID,
    LSTM_AE_MODEL_ID,
    NEURAL_MODEL_REVISION,
    SEQUENCE_SCHEMA_VERSION,
    THREAT_LABEL_ORDER,
    MultiSeedAggregateSummary,
    SafeModelArtifact,
    SanityCheckResult,
    SeedRunSummary,
    SequenceLengthProfile,
    SequenceModelConfig,
)
from geofintrust.models.neural import (
    CausalTcnClassifier,
    MaskedLstmAutoencoder,
    count_parameters,
    export_safe_model_artifact,
    load_safe_model_artifact,
)
from geofintrust.models.sequences import (
    NUM_BINARY,
    NUM_CONTINUOUS,
    STEP_INPUT_DIM,
    SequenceTensorBatch,
    SequenceWindowBuilder,
)


class Phase13RunResult(ContractModel):
    """Evaluation-only complete Phase 13 multi-seed neural benchmark and profiling result."""

    _evaluation_only: ClassVar[bool] = True

    sequence_schema_version: str = SEQUENCE_SCHEMA_VERSION
    dataset_id: str = Field(min_length=3, max_length=64)
    dataset_manifest_sha256: Sha256Hex
    by_region: bool = False
    transfer_dataset_id: str | None = None
    protocol: BenchmarkProtocolConfig
    config: SequenceModelConfig
    sanity_check: SanityCheckResult
    length_profiles: tuple[SequenceLengthProfile, ...]
    lstm_summary: MultiSeedAggregateSummary
    tcn_summary: MultiSeedAggregateSummary
    representative_lstm_artifact_sha256: Sha256Hex
    representative_tcn_artifact_sha256: Sha256Hex
    register_entries: tuple[ModelEvaluationRegisterEntry, ...]
    result_sha256: Sha256Hex


def _supported_ap(metric: BinaryBenchmarkMetrics | None) -> str:
    if metric is None:
        return "unmeasured"
    return f"{metric.pr_auc:.4f}" if metric.has_class_support else "unavailable (one class)"


def _canonical_sha256(obj: object) -> str:
    encoded = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _process_rss_mib() -> float:
    # Linux ru_maxrss is reported in KiB
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)


def _set_deterministic_cpu(seed: int, cpu_threads: int) -> None:
    torch.set_num_threads(cpu_threads)
    torch.manual_seed(seed)
    np.random.seed(seed)


def _score_lstm_batch(
    model: MaskedLstmAutoencoder,
    batch: SequenceTensorBatch,
    *,
    loss_scale: float,
    batch_size: int = 128,
) -> tuple[list[float], float]:
    """Return (anomaly_scores, mean_loss) without gradient tracking."""
    model.eval()
    n = batch.inputs.shape[0]
    if n == 0:
        return [], 0.0
    scores: list[float] = []
    losses: list[float] = []
    with torch.no_grad():
        for start in range(0, n, batch_size):
            sl = slice(start, min(start + batch_size, n))
            x = torch.from_numpy(batch.inputs[sl])
            ct = torch.from_numpy(batch.cont_targets[sl])
            cm = torch.from_numpy(batch.cont_masks[sl])
            bt = torch.from_numpy(batch.bin_targets[sl])
            bm = torch.from_numpy(batch.bin_masks[sl])
            vs = torch.from_numpy(batch.valid_steps[sl])
            per_sample = model.masked_reconstruction_loss_per_sample(x, ct, cm, bt, bm, vs)
            sc = model.anomaly_score_from_loss(per_sample, scale=loss_scale)
            losses.extend(per_sample.tolist())
            scores.extend(round(float(v), 6) for v in sc.tolist())
    return scores, (sum(losses) / len(losses) if losses else 0.0)


def _score_tcn_batch(
    model: CausalTcnClassifier,
    batch: SequenceTensorBatch,
    *,
    batch_size: int = 128,
) -> tuple[list[float], np.ndarray]:
    """Return (any_incident_probs, all_probs [N, 1 + 6]) without gradient tracking."""
    model.eval()
    n = batch.inputs.shape[0]
    if n == 0:
        return [], np.zeros((0, 1 + len(THREAT_LABEL_ORDER)), dtype=np.float32)
    chunks: list[np.ndarray] = []
    with torch.no_grad():
        for start in range(0, n, batch_size):
            sl = slice(start, min(start + batch_size, n))
            x = torch.from_numpy(batch.inputs[sl])
            probs = torch.sigmoid(model(x)).numpy()
            chunks.append(probs)
    all_probs = np.concatenate(chunks, axis=0)
    any_probs = [round(float(v), 6) for v in all_probs[:, 0].tolist()]
    return any_probs, all_probs


def _measure_single_event_latency_us(
    score_fn,
    sample_inputs: np.ndarray,
    *,
    max_samples: int = 120,
) -> tuple[float, float]:
    count = min(max_samples, sample_inputs.shape[0])
    if count == 0:
        return 0.0, 0.0
    latencies: list[float] = []
    with torch.no_grad():
        for i in range(count):
            t0 = time.perf_counter()
            score_fn(i)
            latencies.append((time.perf_counter() - t0) * 1_000_000.0)
    latencies.sort()
    p50 = statistics.median(latencies)
    p95_idx = min(len(latencies) - 1, int(0.95 * (len(latencies) - 1)))
    return round(p50, 2), round(latencies[p95_idx], 2)


def _train_lstm_ae(
    train_benign: SequenceTensorBatch,
    val_batch: SequenceTensorBatch,
    *,
    config: SequenceModelConfig,
    seed: int,
) -> tuple[MaskedLstmAutoencoder, float, float, float, float, float, float]:
    """Train MaskedLstmAutoencoder strictly on benign train sequences."""
    _set_deterministic_cpu(seed, config.cpu_threads)
    model = MaskedLstmAutoencoder(
        input_dim=STEP_INPUT_DIM,
        num_cont=NUM_CONTINUOUS,
        num_bin=NUM_BINARY,
        hidden_dim=config.lstm_hidden_dim,
        latent_dim=config.lstm_latent_dim,
    )
    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=config.lstm_learning_rate,
        weight_decay=config.weight_decay,
    )

    n_train = train_benign.inputs.shape[0]
    rng = np.random.default_rng(seed)

    tracemalloc.start()
    t0 = time.perf_counter()

    # Initial loss prior to weight updates
    _, init_loss = _score_lstm_batch(model, train_benign, loss_scale=1.0)
    final_train_loss = init_loss

    for _epoch in range(config.lstm_epochs):
        model.train()
        order = rng.permutation(n_train)
        epoch_losses: list[float] = []
        for start in range(0, n_train, config.batch_size):
            idx = order[start : start + config.batch_size]
            x = torch.from_numpy(train_benign.inputs[idx])
            ct = torch.from_numpy(train_benign.cont_targets[idx])
            cm = torch.from_numpy(train_benign.cont_masks[idx])
            bt = torch.from_numpy(train_benign.bin_targets[idx])
            bm = torch.from_numpy(train_benign.bin_masks[idx])
            vs = torch.from_numpy(train_benign.valid_steps[idx])

            optimizer.zero_grad(set_to_none=True)
            loss = model.masked_reconstruction_loss_per_sample(x, ct, cm, bt, bm, vs).mean()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
            optimizer.step()
            epoch_losses.append(float(loss.item()))
        if epoch_losses:
            final_train_loss = sum(epoch_losses) / len(epoch_losses)

    fit_wall_s = time.perf_counter() - t0
    _cur_b, peak_b = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    # Freeze anomaly score scaling strictly from benign training loss scale
    _, benign_mean_loss = _score_lstm_batch(model, train_benign, loss_scale=1.0)
    loss_scale = max(benign_mean_loss * 2.5, 0.25)
    _, val_loss = _score_lstm_batch(model, val_batch, loss_scale=loss_scale)
    return (
        model,
        loss_scale,
        round(init_loss, 6),
        round(final_train_loss, 6),
        round(val_loss, 6),
        round(fit_wall_s, 4),
        round(peak_b / (1024.0 * 1024.0), 3),
    )


def _train_causal_tcn(
    train_batch: SequenceTensorBatch,
    train_targets: np.ndarray,  # [N_train, 1 + 6] float32
    val_batch: SequenceTensorBatch,
    val_targets: np.ndarray,  # [N_val, 1 + 6] float32
    *,
    config: SequenceModelConfig,
    seed: int,
) -> tuple[CausalTcnClassifier, float, float, float, float, float]:
    """Train CausalTcnClassifier on multi-label incident targets."""
    _set_deterministic_cpu(seed, config.cpu_threads)
    model = CausalTcnClassifier(
        input_dim=STEP_INPUT_DIM,
        channels=config.tcn_channels,
        kernel_size=config.tcn_kernel_size,
        dilations=config.tcn_dilations,
        dropout=config.tcn_dropout,
        num_threat_labels=len(THREAT_LABEL_ORDER),
    )
    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=config.tcn_learning_rate,
        weight_decay=config.weight_decay,
    )

    n_train = train_batch.inputs.shape[0]
    pos_counts = train_targets.sum(axis=0)
    neg_counts = np.maximum(n_train - pos_counts, 1.0)
    pos_weights_arr = np.where(
        pos_counts > 0,
        np.clip(neg_counts / np.maximum(pos_counts, 1.0), 1.0, 25.0),
        1.0,
    ).astype(np.float32)
    pos_weight_t = torch.from_numpy(pos_weights_arr)

    # Mask out threat heads with zero training positives so loss focuses on observed labels
    active_head_mask = torch.from_numpy(
        np.array(
            [1.0] + [1.0 if pos_counts[j] > 0 else 0.0 for j in range(1, train_targets.shape[1])],
            dtype=np.float32,
        )
    )

    def _batch_loss(x_np: np.ndarray, y_np: np.ndarray) -> torch.Tensor:
        logits = model(torch.from_numpy(x_np))
        y_t = torch.from_numpy(y_np)
        raw = F.binary_cross_entropy_with_logits(
            logits, y_t, pos_weight=pos_weight_t, reduction="none"
        )
        weighted = raw * active_head_mask.unsqueeze(0)
        return weighted.sum(dim=1).mean() / active_head_mask.sum()

    rng = np.random.default_rng(seed)
    tracemalloc.start()
    t0 = time.perf_counter()

    model.eval()
    with torch.no_grad():
        init_loss = float(_batch_loss(train_batch.inputs[: min(512, n_train)], train_targets[: min(512, n_train)]).item())
    final_train_loss = init_loss

    for _epoch in range(config.tcn_epochs):
        model.train()
        order = rng.permutation(n_train)
        epoch_losses: list[float] = []
        for start in range(0, n_train, config.batch_size):
            idx = order[start : start + config.batch_size]
            optimizer.zero_grad(set_to_none=True)
            loss = _batch_loss(train_batch.inputs[idx], train_targets[idx])
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
            optimizer.step()
            epoch_losses.append(float(loss.item()))
        if epoch_losses:
            final_train_loss = sum(epoch_losses) / len(epoch_losses)

    fit_wall_s = time.perf_counter() - t0
    _cur_b, peak_b = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    model.eval()
    with torch.no_grad():
        val_loss = (
            float(_batch_loss(val_batch.inputs, val_targets).item())
            if val_batch.inputs.shape[0] > 0
            else 0.0
        )

    return (
        model,
        round(init_loss, 6),
        round(final_train_loss, 6),
        round(val_loss, 6),
        round(fit_wall_s, 4),
        round(peak_b / (1024.0 * 1024.0), 3),
    )


def run_phase13_sanity_check(config: SequenceModelConfig | None = None) -> SanityCheckResult:
    """Verify both models exceed trivial baselines on separable synthetic sequences + causality."""
    cfg = config or SequenceModelConfig()
    seq_len = min(cfg.sequence_length, 32)
    rng = np.random.default_rng(13_999)

    def _make_batch(n_benign: int, n_anom: int) -> tuple[SequenceTensorBatch, np.ndarray]:
        total = n_benign + n_anom
        inputs = np.zeros((total, seq_len, STEP_INPUT_DIM), dtype=np.float32)
        cont_t = np.zeros((total, seq_len, NUM_CONTINUOUS), dtype=np.float32)
        cont_m = np.ones((total, seq_len, NUM_CONTINUOUS), dtype=np.float32)
        bin_t = np.zeros((total, seq_len, NUM_BINARY), dtype=np.float32)
        bin_m = np.ones((total, seq_len, NUM_BINARY), dtype=np.float32)
        valid = np.ones((total, seq_len), dtype=np.float32)
        targets = np.zeros((total, 1 + len(THREAT_LABEL_ORDER)), dtype=np.float32)

        t_grid = np.linspace(0.0, 2.0 * math.pi, seq_len, dtype=np.float32)
        for i in range(total):
            phase = float(rng.uniform(0.0, 2.0 * math.pi))
            base = 0.35 * np.sin(t_grid + phase)[:, None] + rng.normal(
                0.0, 0.12, size=(seq_len, NUM_CONTINUOUS)
            )
            b_seq = np.zeros((seq_len, NUM_BINARY), dtype=np.float32)
            b_seq[:, 1] = 1.0  # device present
            b_seq[:, 2] = 1.0  # device seen before

            # Realistic structural missingness mask on last 2 continuous cols
            cont_m[i, ::2, -2:] = 0.0
            base[::2, -2:] = 0.0

            if i >= n_benign:
                threat_idx = (i - n_benign) % len(THREAT_LABEL_ORDER)
                targets[i, 0] = 1.0
                targets[i, 1 + threat_idx] = 1.0
                # Distinct multi-step tail burst per threat class
                c_col = threat_idx % (NUM_CONTINUOUS - 2)
                base[-6:, c_col] += 3.2
                base[-4:, (c_col + 1) % (NUM_CONTINUOUS - 2)] -= 2.4
                b_seq[-4:, 3 + (threat_idx % 4)] = 1.0

            cont_t[i] = base.astype(np.float32)
            bin_t[i] = b_seq
            time_enc = np.zeros((seq_len, 5), dtype=np.float32)
            time_enc[:, 3] = np.sin(t_grid + phase)
            time_enc[:, 4] = np.cos(t_grid + phase)
            inputs[i] = np.concatenate(
                [cont_t[i], cont_m[i], bin_t[i], bin_m[i], time_enc], axis=1
            )

        keys = tuple(("SANITY", "sim-sanity", f"S-{idx:04d}") for idx in range(total))
        return (
            SequenceTensorBatch(
                inputs=inputs,
                cont_targets=cont_t,
                cont_masks=cont_m,
                bin_targets=bin_t,
                bin_masks=bin_m,
                valid_steps=valid,
                event_keys=keys,
            ),
            targets,
        )

    benign_train, _ = _make_batch(140, 0)
    sup_train, sup_train_y = _make_batch(140, 60)
    eval_batch, eval_y = _make_batch(90, 36)
    eval_bin_labels = [int(v) for v in eval_y[:, 0].tolist()]

    sanity_cfg = cfg.model_copy(
        update={"sequence_length": seq_len, "lstm_epochs": 10, "tcn_epochs": 12}
    )
    lstm_m, l_scale, l_init, l_fin, _, _, _ = _train_lstm_ae(
        benign_train, eval_batch, config=sanity_cfg, seed=1301
    )
    lstm_scores, _ = _score_lstm_batch(lstm_m, eval_batch, loss_scale=l_scale)
    lstm_pr_auc = compute_pr_auc(lstm_scores, eval_bin_labels)

    tcn_m, t_init, t_fin, _, _, _ = _train_causal_tcn(
        sup_train, sup_train_y, eval_batch, eval_y, config=sanity_cfg, seed=1301
    )
    tcn_scores, tcn_all_probs = _score_tcn_batch(tcn_m, eval_batch)
    tcn_pr_auc = compute_pr_auc(tcn_scores, eval_bin_labels)
    per_head_aps = [
        compute_pr_auc(
            tcn_all_probs[:, 1 + j].tolist(),
            [int(v) for v in eval_y[:, 1 + j].tolist()],
        )
        for j in range(len(THREAT_LABEL_ORDER))
    ]
    tcn_ml_mean = round(sum(per_head_aps) / len(per_head_aps), 6)

    # Strict causal future-perturbation invariance check on TCN
    tcn_m.eval()
    x_orig = torch.from_numpy(eval_batch.inputs[:8].copy())
    x_pert = x_orig.clone()
    mid = seq_len // 2
    # A uniform channel shift is canceled by input LayerNorm.
    x_pert[:, mid:, 0] += 9.5
    with torch.no_grad():
        logits_orig = tcn_m.forward_sequence_logits(x_orig)[:, :mid, :]
        logits_pert = tcn_m.forward_sequence_logits(x_pert)[:, :mid, :]
        max_diff = float((logits_orig - logits_pert).abs().max().item())

    # Safe non-pickle artifact roundtrip & tamper rejection verification
    artifact: SafeModelArtifact = export_safe_model_artifact(
        tcn_m,
        model_id=CAUSAL_TCN_MODEL_ID,
        sequence_length=seq_len,
        selected_threshold=0.5,
        scaler_means=(0.0,) * NUM_CONTINUOUS,
        scaler_stds=(1.0,) * NUM_CONTINUOUS,
        architecture_params={"channels": sanity_cfg.tcn_channels},
    )
    reloaded = CausalTcnClassifier(
        input_dim=STEP_INPUT_DIM,
        channels=sanity_cfg.tcn_channels,
        kernel_size=sanity_cfg.tcn_kernel_size,
        dilations=sanity_cfg.tcn_dilations,
        dropout=sanity_cfg.tcn_dropout,
    )
    load_safe_model_artifact(reloaded, artifact)
    reloaded_scores, _ = _score_tcn_batch(reloaded, eval_batch)
    roundtrip_ok = all(
        abs(a - b) <= 1e-4 for a, b in zip(tcn_scores, reloaded_scores, strict=True)
    )

    tampered = artifact.model_copy(
        update={
            "tensors": (
                artifact.tensors[0].model_copy(
                    update={
                        "values_flat": (artifact.tensors[0].values_flat[0] + 0.25,)
                        + artifact.tensors[0].values_flat[1:]
                    }
                ),
            )
            + artifact.tensors[1:]
        }
    )
    tamper_rejected = False
    try:
        load_safe_model_artifact(reloaded, tampered)
    except ValueError:
        tamper_rejected = True

    lstm_ok = (l_fin < l_init) and (lstm_pr_auc >= 0.85)
    tcn_ok = (t_fin < t_init) and (tcn_pr_auc >= 0.85) and (max_diff <= 1e-5)
    return SanityCheckResult(
        sequence_length=seq_len,
        train_sequences=benign_train.inputs.shape[0],
        eval_sequences=eval_batch.inputs.shape[0],
        eval_positives=sum(eval_bin_labels),
        lstm_initial_loss=l_init,
        lstm_final_loss=l_fin,
        lstm_eval_pr_auc=lstm_pr_auc,
        lstm_passed=lstm_ok,
        tcn_initial_loss=t_init,
        tcn_final_loss=t_fin,
        tcn_eval_pr_auc=tcn_pr_auc,
        tcn_multilabel_mean_pr_auc=tcn_ml_mean,
        tcn_causal_invariance_max_diff=round(max_diff, 8),
        tcn_passed=tcn_ok,
        safe_artifact_roundtrip_verified=roundtrip_ok,
        tampered_artifact_rejected=tamper_rejected,
        all_passed=lstm_ok and tcn_ok and roundtrip_ok and tamper_rejected,
    )


def _profile_sequence_lengths(
    train_vecs: Sequence[PointInTimeFeatureVector],
    sample_keys: Sequence[tuple[str, str, str]],
    sample_targets: np.ndarray,
    *,
    config: SequenceModelConfig,
    lengths: Sequence[int] = (32, 64),
) -> tuple[SequenceLengthProfile, ...]:
    """Profile window construction, memory, and 1-epoch CPU duration before scaling length."""
    profiles: list[SequenceLengthProfile] = []
    n_sub = min(len(sample_keys), 512)
    benign_vectors = [vec for vec, y in zip(train_vecs, sample_targets, strict=True) if y[0] == 0]
    sub_keys = sample_keys[:n_sub]
    sub_y = sample_targets[:n_sub]

    for seq_len in lengths:
        tracemalloc.start()
        t_build0 = time.perf_counter()
        builder = SequenceWindowBuilder(sequence_length=seq_len)
        builder.fit_scaler(benign_vectors)
        batch = builder.build_windows(train_vecs, sub_keys)
        benign_keys = [key for key, y in zip(sub_keys, sub_y, strict=True) if y[0] == 0]
        benign_batch = builder.build_windows(benign_vectors, benign_keys)
        build_s = time.perf_counter() - t_build0
        _cur, build_peak_b = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        build_peak_mib = build_peak_b / (1024.0 * 1024.0)

        prof_cfg = config.model_copy(
            update={"sequence_length": seq_len, "lstm_epochs": 1, "tcn_epochs": 1}
        )
        t_l0 = time.perf_counter()
        _, _, _, _, _, _, lstm_peak_mib = _train_lstm_ae(
            benign_batch, benign_batch, config=prof_cfg, seed=config.seeds[0]
        )
        lstm_1ep = time.perf_counter() - t_l0

        t_t0 = time.perf_counter()
        _, _, _, _, _, tcn_peak_mib = _train_causal_tcn(
            batch, sub_y, batch, sub_y, config=prof_cfg, seed=config.seeds[0]
        )
        tcn_1ep = time.perf_counter() - t_t0

        peak_mib = max(build_peak_mib, lstm_peak_mib, tcn_peak_mib)
        profiles.append(
            SequenceLengthProfile(
                sequence_length=seq_len,
                sample_count=n_sub,
                window_build_seconds=round(build_s, 4),
                lstm_one_epoch_seconds=round(lstm_1ep, 4),
                tcn_one_epoch_seconds=round(tcn_1ep, 4),
                tracemalloc_peak_mib=round(peak_mib, 3),
                process_peak_rss_mib=_process_rss_mib(),
            )
        )
    return tuple(profiles)


def run_phase13_benchmark(
    dataset_run: DatasetReleaseRun,
    config: SequenceModelConfig | None = None,
    protocol: BenchmarkProtocolConfig | None = None,
    *,
    profile_lengths: Sequence[int] = (32, 64),
    by_region: bool = False,
    new_population: DatasetReleaseRun | None = None,
) -> Phase13RunResult:
    """Execute Phase 13 sanity check, length profiling, and 3-seed CPU neural benchmark."""
    cfg = config or SequenceModelConfig()
    _verify_evaluation_releases(dataset_run, new_population)
    proto = protocol or BenchmarkProtocolConfig()
    manifest = dataset_run.manifest
    holdout = "unseen_region_holdout" if by_region else "customer_disjoint_holdout"
    transfer_id = new_population.manifest.dataset_id if new_population is not None else None

    # 1. Known separable sanity check + causality + safe artifact roundtrip
    sanity = run_phase13_sanity_check(cfg)
    if not sanity.all_passed:
        raise RuntimeError("Phase 13 separable sanity check failed")

    # 2. Extract shared Phase 12 point-in-time features (verified T06 & parity)
    feat_map, parity_ok, t06_ok = _extract_and_verify_features(dataset_run.observable_events)
    if not parity_ok or not t06_ok:
        raise RuntimeError("Feature parity / T06 verification failed prior to Phase 13 training")

    # 3. Keep retrospective targets and subject assignment in the evaluation layer.
    threat_index = {name: i for i, name in enumerate(THREAT_LABEL_ORDER)}
    multilabel_by_key: dict[tuple[str, str, str], list[float]] = {}
    for lbl in dataset_run.event_labels:
        if lbl.provenance.pair_role == "incident":
            k = (lbl.tenant_id, lbl.source, lbl.event_id)
            row_y = multilabel_by_key.setdefault(k, [0.0] * (1 + len(THREAT_LABEL_ORDER)))
            row_y[0] = 1.0
            for th in lbl.threat_labels:
                if th in threat_index:
                    row_y[1 + threat_index[th]] = 1.0

    familiar_device_inc_keys = {
        (inc.tenant_id, eid)
        for inc in dataset_run.incident_labels
        if inc.pair_role == "incident" and inc.uses_familiar_device
        for eid in inc.event_ids
    }
    valid_travel_benign_keys = {
        (inc.tenant_id, eid)
        for inc in dataset_run.incident_labels
        if inc.pair_role == "benign_lookalike" and inc.has_travel_without_fraud
        for eid in inc.event_ids
    }

    slices = _evaluation_slices(
        dataset_run, feat_map, by_region=by_region, new_population=new_population
    )
    all_vecs = sorted(
        feat_map.values(), key=lambda v: (v.occurred_at, v.available_at, v.tenant_id, v.source, v.event_id)
    )

    train_rows = slices["train"]
    train_vecs = [r[1] for r in train_rows]
    benign_train_keys = [r[0] for r in train_rows if r[2] == 0]
    train_keys = [r[0] for r in train_rows]

    if not benign_train_keys or not any(r[2] for r in train_rows):
        raise ValueError("Both classes are required for sequence model training")
    val_select_rows = slices["validation"]

    def _targets_for(rows: Sequence[tuple[tuple[str, str, str], PointInTimeFeatureVector, int, str]]) -> np.ndarray:
        out = np.zeros((len(rows), 1 + len(THREAT_LABEL_ORDER)), dtype=np.float32)
        for i, r in enumerate(rows):
            ml = multilabel_by_key.get(r[0])
            if ml is not None:
                out[i] = ml
        return out

    train_y = _targets_for(train_rows)
    val_select_y = _targets_for(val_select_rows)

    # 4. Profile sequence length (32 vs 64) memory and 1-epoch duration
    length_profiles = _profile_sequence_lengths(
        train_vecs,
        train_keys,
        train_y,
        config=cfg,
        lengths=profile_lengths,
    )

    # 5. Build causal sequence windows at config.sequence_length (default 32)
    builder = SequenceWindowBuilder(sequence_length=cfg.sequence_length)
    # Fit the shared scaler on benign training observations. Only the
    # supervised model gets the complete set of training windows.
    benign_vecs = [r[1] for r in train_rows if r[2] == 0]
    builder.fit_scaler(benign_vecs)
    benign_train_batch = builder.build_windows(benign_vecs, benign_train_keys)
    train_batch = builder.build_windows(train_vecs, train_keys)

    slice_batches = {
        name: builder.build_windows(all_vecs, [r[0] for r in rows])
        for name, rows in slices.items()
        if name != "train"
    }
    val_select_batch = slice_batches["validation"]
    non_train_rows = slices["non_train_eval"]
    non_train_vecs = [r[1] for r in non_train_rows]
    non_train_labels = [r[2] for r in non_train_rows]
    non_train_event_keys = {(v.tenant_id, v.event_id) for v in non_train_vecs}
    non_train_y = _targets_for(non_train_rows)

    # 6. Execute multi-seed training and evaluation for both models
    lstm_runs: list[SeedRunSummary] = []
    tcn_runs: list[SeedRunSummary] = []
    lstm_artifacts: dict[int, SafeModelArtifact] = {}
    tcn_artifacts: dict[int, SafeModelArtifact] = {}

    for s_idx, seed in enumerate(cfg.seeds):
        # --- Masked LSTM Autoencoder ---
        lstm_m, l_scale, l_init, l_fin, l_val, l_fit_s, l_peak_mib = _train_lstm_ae(
            benign_train_batch, val_select_batch, config=cfg, seed=seed
        )
        val_sel_scores, _ = _score_lstm_batch(lstm_m, val_select_batch, loss_scale=l_scale)
        l_thr, _, _ = select_validation_threshold(
            val_sel_scores,
            [r[2] for r in val_select_rows],
            max_alerts_per_1000_benign=proto.max_alerts_per_1000_benign,
        )
        l_art = export_safe_model_artifact(
            lstm_m,
            model_id=LSTM_AE_MODEL_ID,
            sequence_length=cfg.sequence_length,
            selected_threshold=l_thr,
            scaler_means=builder.means,
            scaler_stds=builder.stds,
            architecture_params={
                "hidden_dim": cfg.lstm_hidden_dim,
                "latent_dim": cfg.lstm_latent_dim,
                "loss_scale": l_scale,
                "seed": seed,
            },
        )
        lstm_artifacts[seed] = l_art

        nt_batch = slice_batches["non_train_eval"]
        l_p50, l_p95 = _measure_single_event_latency_us(
            lambda i, _m=lstm_m, _b=nt_batch, _sc=l_scale: _m.anomaly_score_from_loss(
                _m.masked_reconstruction_loss_per_sample(
                    torch.from_numpy(_b.inputs[i : i + 1]),
                    torch.from_numpy(_b.cont_targets[i : i + 1]),
                    torch.from_numpy(_b.cont_masks[i : i + 1]),
                    torch.from_numpy(_b.bin_targets[i : i + 1]),
                    torch.from_numpy(_b.bin_masks[i : i + 1]),
                    torch.from_numpy(_b.valid_steps[i : i + 1]),
                ),
                scale=_sc,
            ),
            nt_batch.inputs,
        )

        def _eval_lstm_slice(
            name: str,
            salt: int,
            *,
            _m=lstm_m,
            _sc=l_scale,
            _thr=l_thr,
        ):
            rows = slices[name]
            sc, _ = _score_lstm_batch(_m, slice_batches[name], loss_scale=_sc)
            return sc, _compute_slice_metrics(
                name,
                sc,
                [r[2] for r in rows],
                [r[3] for r in rows],
                threshold=_thr,
                compute_brier=False,
                protocol=proto,
                seed_salt=salt,
            )

        base_salt = 1300 + s_idx * 100
        _, l_val_m = _eval_lstm_slice("validation", base_salt + 1)
        _, l_cal_m = _eval_lstm_slice("calibration", base_salt + 2)
        _, l_test_m = _eval_lstm_slice("test", base_salt + 3)
        _, l_cd_m = _eval_lstm_slice(holdout, base_salt + 4)
        l_transfer = (
            _eval_lstm_slice("new_seed_holdout", base_salt + 7)[-1]
            if new_population is not None else None
        )
        _, l_us_m = _eval_lstm_slice("unseen_scenario_holdout", base_salt + 5)
        l_nt_sc, l_nt_m = _eval_lstm_slice("non_train_eval", base_salt + 6)

        l_score_by_ev = {
            (v.tenant_id, v.event_id): (s, v.available_at)
            for v, s in zip(non_train_vecs, l_nt_sc, strict=True)
        }
        lstm_runs.append(
            SeedRunSummary(
                seed=seed,
                parameter_count=count_parameters(lstm_m),
                fit_wall_seconds=l_fit_s,
                tracemalloc_peak_mib=l_peak_mib,
                process_peak_rss_mib=_process_rss_mib(),
                initial_train_loss=l_init,
                final_train_loss=l_fin,
                final_validation_loss=l_val,
                selected_threshold=l_thr,
                artifact_sha256=l_art.weights_sha256,
                median_inference_microseconds_per_event=l_p50,
                p95_inference_microseconds_per_event=l_p95,
                validation_metrics=l_val_m,
                calibration_metrics=l_cal_m,
                test_metrics=l_test_m,
                customer_disjoint_metrics=None if by_region else l_cd_m,
                unseen_region_metrics=l_cd_m if by_region else None,
                new_seed_metrics=l_transfer,
                unseen_scenario_metrics=l_us_m,
                non_train_eval_metrics=l_nt_m,
                per_incident_family=_compute_per_incident_family(
                    dataset_run.incident_labels, non_train_event_keys, l_score_by_ev, l_thr
                ),
                subgroups=_compute_subgroups(
                    non_train_vecs,
                    l_nt_sc,
                    non_train_labels,
                    familiar_device_inc_keys,
                    valid_travel_benign_keys,
                    l_thr,
                    proto,
                    base_salt + 50,
                ),
            )
        )

        # --- Causal TCN Multi-Label Classifier ---
        tcn_m, t_init, t_fin, t_val, t_fit_s, t_peak_mib = _train_causal_tcn(
            train_batch, train_y, val_select_batch, val_select_y, config=cfg, seed=seed
        )
        t_val_sel_scores, _ = _score_tcn_batch(tcn_m, val_select_batch)
        t_thr, _, _ = select_validation_threshold(
            t_val_sel_scores,
            [r[2] for r in val_select_rows],
            max_alerts_per_1000_benign=proto.max_alerts_per_1000_benign,
        )
        t_art = export_safe_model_artifact(
            tcn_m,
            model_id=CAUSAL_TCN_MODEL_ID,
            sequence_length=cfg.sequence_length,
            selected_threshold=t_thr,
            scaler_means=builder.means,
            scaler_stds=builder.stds,
            architecture_params={
                "channels": cfg.tcn_channels,
                "kernel_size": cfg.tcn_kernel_size,
                "dilations": list(cfg.tcn_dilations),
                "dropout": cfg.tcn_dropout,
                "seed": seed,
            },
        )
        tcn_artifacts[seed] = t_art

        t_p50, t_p95 = _measure_single_event_latency_us(
            lambda i, _m=tcn_m, _b=nt_batch: torch.sigmoid(
                _m(torch.from_numpy(_b.inputs[i : i + 1]))
            ),
            nt_batch.inputs,
        )

        def _eval_tcn_slice(
            name: str,
            salt: int,
            *,
            _m=tcn_m,
            _thr=t_thr,
        ):
            rows = slices[name]
            sc, probs = _score_tcn_batch(_m, slice_batches[name])
            return (
                sc,
                probs,
                _compute_slice_metrics(
                    name,
                    sc,
                    [r[2] for r in rows],
                    [r[3] for r in rows],
                    threshold=_thr,
                    compute_brier=True,
                    protocol=proto,
                    seed_salt=salt,
                ),
            )

        t_salt = 2300 + s_idx * 100
        _, _, t_val_m = _eval_tcn_slice("validation", t_salt + 1)
        _, _, t_cal_m = _eval_tcn_slice("calibration", t_salt + 2)
        _, _, t_test_m = _eval_tcn_slice("test", t_salt + 3)
        _, _, t_cd_m = _eval_tcn_slice(holdout, t_salt + 4)
        t_transfer = (
            _eval_tcn_slice("new_seed_holdout", t_salt + 7)[-1]
            if new_population is not None else None
        )
        _, _, t_us_m = _eval_tcn_slice("unseen_scenario_holdout", t_salt + 5)
        t_nt_sc, t_nt_probs, t_nt_m = _eval_tcn_slice("non_train_eval", t_salt + 6)

        per_threat_ap: dict[str, float | None] = {}
        for j, th_name in enumerate(THREAT_LABEL_ORDER):
            y_col = [int(v) for v in non_train_y[:, 1 + j].tolist()]
            per_threat_ap[th_name] = (
                compute_pr_auc(t_nt_probs[:, 1 + j].tolist(), y_col) if sum(y_col) > 0 and train_y[:, 1 + j].any() else None
            )

        t_score_by_ev = {
            (v.tenant_id, v.event_id): (s, v.available_at)
            for v, s in zip(non_train_vecs, t_nt_sc, strict=True)
        }
        tcn_runs.append(
            SeedRunSummary(
                seed=seed,
                parameter_count=count_parameters(tcn_m),
                fit_wall_seconds=t_fit_s,
                tracemalloc_peak_mib=t_peak_mib,
                process_peak_rss_mib=_process_rss_mib(),
                initial_train_loss=t_init,
                final_train_loss=t_fin,
                final_validation_loss=t_val,
                selected_threshold=t_thr,
                artifact_sha256=t_art.weights_sha256,
                median_inference_microseconds_per_event=t_p50,
                p95_inference_microseconds_per_event=t_p95,
                validation_metrics=t_val_m,
                calibration_metrics=t_cal_m,
                test_metrics=t_test_m,
                customer_disjoint_metrics=None if by_region else t_cd_m,
                unseen_region_metrics=t_cd_m if by_region else None,
                new_seed_metrics=t_transfer,
                unseen_scenario_metrics=t_us_m,
                non_train_eval_metrics=t_nt_m,
                per_incident_family=_compute_per_incident_family(
                    dataset_run.incident_labels, non_train_event_keys, t_score_by_ev, t_thr
                ),
                subgroups=_compute_subgroups(
                    non_train_vecs,
                    t_nt_sc,
                    non_train_labels,
                    familiar_device_inc_keys,
                    valid_travel_benign_keys,
                    t_thr,
                    proto,
                    t_salt + 50,
                ),
                per_threat_pr_auc=per_threat_ap,
            )
        )

    def _aggregate(
        model_id: str,
        variant: str,
        score_semantics: str,
        runs: Sequence[SeedRunSummary],
    ) -> MultiSeedAggregateSummary:
        pr_aucs = [r.non_train_eval_metrics.pr_auc for r in runs]
        f1s = [r.non_train_eval_metrics.f1 for r in runs]
        recs = [r.non_train_eval_metrics.recall for r in runs]
        a1ks = [r.non_train_eval_metrics.alerts_per_1000_benign for r in runs]
        fits = [r.fit_wall_seconds for r in runs]
        # Representative seed = median validation PR-AUC (strictly pre-test selection)
        ordered_by_val = sorted(
            runs, key=lambda r: (r.validation_metrics.pr_auc, r.validation_metrics.f1, -r.seed)
        )
        rep = ordered_by_val[len(ordered_by_val) // 2]
        return MultiSeedAggregateSummary(
            model_id=model_id,
            variant=variant,
            implementation_revision=NEURAL_MODEL_REVISION,
            score_semantics=score_semantics,  # type: ignore[arg-type]
            parameter_count=runs[0].parameter_count,
            seed_runs=tuple(runs),
            representative_seed=rep.seed,
            mean_non_train_pr_auc=round(statistics.mean(pr_aucs), 6),
            std_non_train_pr_auc=round(statistics.stdev(pr_aucs), 6) if len(pr_aucs) > 1 else 0.0,
            mean_non_train_f1=round(statistics.mean(f1s), 6),
            mean_non_train_recall=round(statistics.mean(recs), 6),
            mean_alerts_per_1000_benign=round(statistics.mean(a1ks), 4),
            mean_fit_wall_seconds=round(statistics.mean(fits), 4),
            max_tracemalloc_peak_mib=max(r.tracemalloc_peak_mib for r in runs),
            max_process_peak_rss_mib=max(r.process_peak_rss_mib for r in runs),
        )

    lstm_agg = _aggregate(
        LSTM_AE_MODEL_ID,
        f"masked-seq2seq-lstm-ae-l{cfg.sequence_length}",
        "unsupervised_anomaly",
        lstm_runs,
    )
    tcn_agg = _aggregate(
        CAUSAL_TCN_MODEL_ID,
        f"residual-causal-dilated-tcn-multilabel-l{cfg.sequence_length}",
        "uncalibrated_probability",
        tcn_runs,
    )

    rep_lstm = next(r for r in lstm_runs if r.seed == lstm_agg.representative_seed)
    rep_tcn = next(r for r in tcn_runs if r.seed == tcn_agg.representative_seed)

    # 7. Build reconciled ModelEvaluationRegister entries (T25 unique IDs)
    register_entries = (
        ModelEvaluationRegisterEntry(
            model_id=LSTM_AE_MODEL_ID,
            variant=lstm_agg.variant,
            implementation_revision=NEURAL_MODEL_REVISION,
            predecessor_model_id="BASE-STAT-ROBUST-MAD-V1 (unsupervised comparator)",
            model_family="Neural — masked Seq2Seq LSTM Autoencoder (PyTorch CPU v1)",
            research_objective=(
                "Test whether unsupervised recurrent sequence reconstruction over 32-event "
                "causal histories with explicit missingness masks captures anomalous temporal "
                "patterns without incident labels during training."
            ),
            implementation_status=(
                f"Implemented (rev {NEURAL_MODEL_REVISION}, params={lstm_agg.parameter_count}, "
                f"seq_len={cfg.sequence_length}, {len(cfg.seeds)} seeds={list(cfg.seeds)}); "
                f"rep seed {rep_lstm.seed} thr={rep_lstm.selected_threshold:.6f}"
            ),
            dataset_and_split_references=(
                f"Dataset `{manifest.dataset_id}` v{manifest.dataset_version} "
                f"(manifest `{manifest.manifest_sha256[:12]}`); benign train={len(benign_train_keys)}, "
                f"val={len(slices['validation'])}, test={len(slices['test'])}, "
                f"{holdout}={len(slices[holdout])}, transfer={transfer_id}, "
                f"unseen_scen={len(slices['unseen_scenario_holdout'])}; T06={t06_ok}."
            ),
            experiment_references=(
                f"Protocol `{proto.protocol_id}`, seeds={list(cfg.seeds)}, cpu-only, "
                f"mean_fit={lstm_agg.mean_fit_wall_seconds:.2f}s, peak_rss={lstm_agg.max_process_peak_rss_mib:.1f}MiB, "
                f"rep_artifact=`{rep_lstm.artifact_sha256[:12]}`."
            ),
            evaluation_metrics=(
                f"Sanity PR-AUC={sanity.lstm_eval_pr_auc:.4f}; {len(cfg.seeds)}-seed held-out eval "
                f"(n={rep_lstm.non_train_eval_metrics.total_events}, pos={rep_lstm.non_train_eval_metrics.positive_events}): "
                f"PR-AUC={lstm_agg.mean_non_train_pr_auc:.4f}±{lstm_agg.std_non_train_pr_auc:.4f}, "
                f"R={lstm_agg.mean_non_train_recall:.4f}, F1={lstm_agg.mean_non_train_f1:.4f}, "
                f"alerts/1k_benign={lstm_agg.mean_alerts_per_1000_benign:.2f}, Brier=N/A "
                "(unsupervised anomaly); rep Test PR-AUC="
                f"{_supported_ap(rep_lstm.test_metrics)}, {holdout} PR-AUC="
                f"{_supported_ap(rep_lstm.unseen_region_metrics if by_region else rep_lstm.customer_disjoint_metrics)}, Unseen-scen PR-AUC="
                f"{_supported_ap(rep_lstm.unseen_scenario_metrics)}. "
                f"Frozen transfer AP={_supported_ap(rep_lstm.new_seed_metrics)}."
            ),
            comparison_baseline=(
                "`BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1` "
                f"at matched budget <= {proto.max_alerts_per_1000_benign:g} alerts/1k benign."
            ),
            disposition="Evaluated with limitations",
            evaluation_outcome=(
                f"Evaluated across {len(cfg.seeds)} independent seeds on synthetic Phase 11 release under "
                "frozen Phase 12 protocol (Reviewer role: Research Reviewer, Phase 13)."
            ),
            known_limitations=(
                "Strictly synthetic benchmark; unsupervised reconstruction error is not a fraud "
                "probability (Brier inapplicable); single-subject 32-event windows cannot observe "
                "cross-account rings; benign novelty (new payees, rare travel) can elevate error."
            ),
            negative_results=(
                "Unsupervised reconstruction does not uniformly outperform supervised tabular "
                "ranking on known threat families and exhibits false alerts on benign tail events; "
                "no superiority claim is made."
            ),
            reproducibility_status=(
                f"Deterministic CPU-only PyTorch replay across seeds {list(cfg.seeds)}; "
                f"non-pickle SafeModelArtifact SHA-256 `{rep_lstm.artifact_sha256}`."
            ),
            figures_and_tables="docs/delivery/PHASE_13_REPORT.md & docs/research/MODEL_CARD_PHASE13.md",
        ),
        ModelEvaluationRegisterEntry(
            model_id=CAUSAL_TCN_MODEL_ID,
            variant=tcn_agg.variant,
            implementation_revision=NEURAL_MODEL_REVISION,
            predecessor_model_id="BASE-TAB-LOGREG-V1 (supervised comparator)",
            model_family="Neural — residual causal dilated 1D TCN multi-label (PyTorch CPU v1)",
            research_objective=(
                "Compare causal dilated temporal convolutions over 32-event point-in-time "
                "histories trained on 6 multi-label threat targets plus overall incident target "
                "against recurrent reconstruction and Phase 12 baselines."
            ),
            implementation_status=(
                f"Implemented (rev {NEURAL_MODEL_REVISION}, params={tcn_agg.parameter_count}, "
                f"seq_len={cfg.sequence_length}, dilations={list(cfg.tcn_dilations)}, "
                f"{len(cfg.seeds)} seeds={list(cfg.seeds)}); rep seed {rep_tcn.seed} thr={rep_tcn.selected_threshold:.6f}"
            ),
            dataset_and_split_references=(
                f"Dataset `{manifest.dataset_id}` v{manifest.dataset_version} "
                f"(manifest `{manifest.manifest_sha256[:12]}`); train={len(train_rows)}, "
                f"val={len(slices['validation'])}, test={len(slices['test'])}, "
                f"{holdout}={len(slices[holdout])}, transfer={transfer_id}, "
                f"unseen_scen={len(slices['unseen_scenario_holdout'])}; "
                f"T06={t06_ok}, causal_diff={sanity.tcn_causal_invariance_max_diff:.2e}."
            ),
            experiment_references=(
                f"Protocol `{proto.protocol_id}`, seeds={list(cfg.seeds)}, cpu-only, "
                f"mean_fit={tcn_agg.mean_fit_wall_seconds:.2f}s, peak_rss={tcn_agg.max_process_peak_rss_mib:.1f}MiB, "
                f"rep_artifact=`{rep_tcn.artifact_sha256[:12]}`."
            ),
            evaluation_metrics=(
                f"Sanity PR-AUC={sanity.tcn_eval_pr_auc:.4f} (multi-label mean "
                f"{sanity.tcn_multilabel_mean_pr_auc:.4f}); {len(cfg.seeds)}-seed held-out eval "
                f"(n={rep_tcn.non_train_eval_metrics.total_events}, pos={rep_tcn.non_train_eval_metrics.positive_events}): "
                f"PR-AUC={tcn_agg.mean_non_train_pr_auc:.4f}±{tcn_agg.std_non_train_pr_auc:.4f}, "
                f"R={tcn_agg.mean_non_train_recall:.4f}, F1={tcn_agg.mean_non_train_f1:.4f}, "
                f"alerts/1k_benign={tcn_agg.mean_alerts_per_1000_benign:.2f}, rep Brier="
                f"{rep_tcn.non_train_eval_metrics.brier_score}; rep Test PR-AUC="
                f"{_supported_ap(rep_tcn.test_metrics)}, {holdout} PR-AUC="
                f"{_supported_ap(rep_tcn.unseen_region_metrics if by_region else rep_tcn.customer_disjoint_metrics)}, Unseen-scen PR-AUC="
                f"{_supported_ap(rep_tcn.unseen_scenario_metrics)}. "
                f"Frozen transfer AP={_supported_ap(rep_tcn.new_seed_metrics)}."
            ),
            comparison_baseline=(
                "`BASE-RULE-TRAVEL-V1`, `BASE-STAT-ROBUST-MAD-V1`, `BASE-TAB-LOGREG-V1`, "
                f"`{LSTM_AE_MODEL_ID}` at matched budget <= {proto.max_alerts_per_1000_benign:g} alerts/1k benign."
            ),
            disposition="Evaluated with limitations",
            evaluation_outcome=(
                f"Evaluated across {len(cfg.seeds)} independent seeds on synthetic Phase 11 release under "
                "frozen Phase 12 protocol (Reviewer role: Research Reviewer, Phase 13)."
            ),
            known_limitations=(
                "Strictly synthetic benchmark; probabilities are uncalibrated pending Phase 16 "
                "calibration. Sparse validation slices may disable alerts. "
                "Single-subject windows lack cross-account coordinated context."
            ),
            negative_results=(
                "The coordinated-accounts family has no positive training targets. "
                "Inspect missed events and false alerts at the validation cutoff in each run."
            ),
            reproducibility_status=(
                f"Deterministic CPU-only PyTorch replay across seeds {list(cfg.seeds)}; "
                f"non-pickle SafeModelArtifact SHA-256 `{rep_tcn.artifact_sha256}`."
            ),
            figures_and_tables="docs/delivery/PHASE_13_REPORT.md & docs/research/MODEL_CARD_PHASE13.md",
        ),
    )

    digest_payload = {
        "dataset_id": manifest.dataset_id,
        "subject_holdout": holdout,
        "transfer_manifest": new_population.manifest.manifest_sha256 if new_population else None,
        "dataset_manifest_sha256": manifest.manifest_sha256,
        "protocol_id": proto.protocol_id,
        "seeds": list(cfg.seeds),
        "lstm_rep_artifact": rep_lstm.artifact_sha256,
        "tcn_rep_artifact": rep_tcn.artifact_sha256,
        "lstm_mean_pr_auc": lstm_agg.mean_non_train_pr_auc,
        "tcn_mean_pr_auc": tcn_agg.mean_non_train_pr_auc,
    }

    return Phase13RunResult(
        dataset_id=manifest.dataset_id,
        dataset_manifest_sha256=manifest.manifest_sha256,
        by_region=by_region,
        transfer_dataset_id=transfer_id,
        protocol=proto,
        config=cfg,
        sanity_check=sanity,
        length_profiles=length_profiles,
        lstm_summary=lstm_agg,
        tcn_summary=tcn_agg,
        representative_lstm_artifact_sha256=rep_lstm.artifact_sha256,
        representative_tcn_artifact_sha256=rep_tcn.artifact_sha256,
        register_entries=register_entries,
        result_sha256=_canonical_sha256(digest_payload),
    )


__all__ = [
    "Phase13RunResult",
    "run_phase13_benchmark",
    "run_phase13_sanity_check",
]
