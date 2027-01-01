"""Independently written Phase 13 CPU-only PyTorch neural sequence models and safe weight I/O.

Models implemented:
1. ``MaskedLstmAutoencoder`` (``NEURAL-LSTM-AE-V1``):
   Unidirectional LSTM sequence encoder -> compact bottleneck -> LSTM decoder reconstructing
   observed continuous and binary attributes across the causal L-event window with explicit
   missingness and padding masks. Outputs an unsupervised anomaly score in ``[0, 1]``
   (strictly distinct from fraud probability).
2. ``CausalTcnClassifier`` (``NEURAL-CAUSAL-TCN-V1``):
   Residual causal dilated 1D Temporal Convolutional Network with strict left-only padding
   (zero future lookahead) trained on multi-label incident targets (6 threat families +
   1 overall incident head).

SECURITY:
- Model artifacts serialize strictly to JSON float arrays with SHA-256 verification
  (``SafeModelArtifact``); ``pickle`` / ``torch.load`` executable deserialization is never used.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Sequence

import torch
import torch.nn.functional as F
from torch import nn

from geofintrust.models.contracts import (
    CAUSAL_TCN_MODEL_ID,
    LSTM_AE_MODEL_ID,
    NEURAL_MODEL_REVISION,
    THREAT_LABEL_ORDER,
    SafeModelArtifact,
    SafeTensorSpec,
)
from geofintrust.models.sequences import NUM_BINARY, NUM_CONTINUOUS, STEP_INPUT_DIM


def _artifact_digest(artifact: SafeModelArtifact) -> str:
    """Bind the entire inference configuration and exact float32 values."""
    payload = artifact.model_dump(mode="json", exclude={"weights_sha256"})
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class MaskedLstmAutoencoder(nn.Module):
    """Masked Seq2Seq LSTM Autoencoder for unsupervised benign-history reconstruction."""

    def __init__(
        self,
        *,
        input_dim: int = STEP_INPUT_DIM,
        num_cont: int = NUM_CONTINUOUS,
        num_bin: int = NUM_BINARY,
        hidden_dim: int = 32,
        latent_dim: int = 12,
    ) -> None:
        super().__init__()
        self.input_dim = input_dim
        self.num_cont = num_cont
        self.num_bin = num_bin
        self.hidden_dim = hidden_dim
        self.latent_dim = latent_dim

        self.in_norm = nn.LayerNorm(input_dim)
        self.encoder = nn.LSTM(
            input_size=input_dim,
            hidden_size=hidden_dim,
            num_layers=1,
            batch_first=True,
        )
        self.to_latent = nn.Linear(hidden_dim, latent_dim)
        self.from_latent = nn.Linear(latent_dim, hidden_dim)
        self.decoder = nn.LSTM(
            input_size=latent_dim,
            hidden_size=hidden_dim,
            num_layers=1,
            batch_first=True,
        )
        self.cont_head = nn.Linear(hidden_dim, num_cont)
        self.bin_head = nn.Linear(hidden_dim, num_bin)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """Reconstruct continuous values and binary logits over shape [B, L, input_dim]."""
        batch_size, seq_len, _ = x.shape
        x_norm = self.in_norm(x)
        _enc_out, (h_n, _c_n) = self.encoder(x_norm)
        z = torch.tanh(self.to_latent(h_n[-1]))  # [B, latent_dim]

        dec_in = z.unsqueeze(1).expand(batch_size, seq_len, self.latent_dim)
        h0 = torch.tanh(self.from_latent(z)).unsqueeze(0)
        c0 = torch.zeros_like(h0)
        dec_out, _ = self.decoder(dec_in, (h0, c0))
        cont_pred = self.cont_head(dec_out)
        bin_logits = self.bin_head(dec_out)
        return cont_pred, bin_logits

    def masked_reconstruction_loss_per_sample(
        self,
        x: torch.Tensor,
        cont_targets: torch.Tensor,
        cont_masks: torch.Tensor,
        bin_targets: torch.Tensor,
        bin_masks: torch.Tensor,
        valid_steps: torch.Tensor,
    ) -> torch.Tensor:
        """Return per-sample masked reconstruction error (emphasizing the latest step)."""
        cont_pred, bin_logits = self.forward(x)
        step_w = valid_steps.unsqueeze(-1)  # [B, L, 1]
        # Give slightly higher weight to the target (final) timestep while still scoring history
        seq_len = x.shape[1]
        recency = torch.linspace(0.5, 1.5, steps=seq_len, device=x.device, dtype=x.dtype).view(
            1, seq_len, 1
        )
        eff_cont_mask = cont_masks * step_w * recency
        eff_bin_mask = bin_masks * step_w * recency

        cont_err = F.smooth_l1_loss(cont_pred, cont_targets, reduction="none") * eff_cont_mask
        cont_denom = eff_cont_mask.sum(dim=(1, 2)).clamp_min(1.0)
        cont_loss = cont_err.sum(dim=(1, 2)) / cont_denom

        bin_err = (
            F.binary_cross_entropy_with_logits(bin_logits, bin_targets, reduction="none")
            * eff_bin_mask
        )
        bin_denom = eff_bin_mask.sum(dim=(1, 2)).clamp_min(1.0)
        bin_loss = bin_err.sum(dim=(1, 2)) / bin_denom

        return cont_loss + 0.75 * bin_loss

    def anomaly_score_from_loss(self, sample_losses: torch.Tensor, *, scale: float = 1.0) -> torch.Tensor:
        """Map non-negative reconstruction loss to bounded [0, 1] unsupervised anomaly score."""
        eff_scale = max(float(scale), 1e-4)
        return (1.0 - torch.exp(-sample_losses / eff_scale)).clamp(0.0, 1.0)


class _CausalResidualBlock(nn.Module):
    """Single dilated causal residual block with strict left-only padding (zero future leak)."""

    def __init__(
        self,
        in_channels: int,
        out_channels: int,
        *,
        kernel_size: int,
        dilation: int,
        dropout: float,
    ) -> None:
        super().__init__()
        self.pad_left = (kernel_size - 1) * dilation
        self.conv1 = nn.Conv1d(
            in_channels, out_channels, kernel_size=kernel_size, dilation=dilation
        )
        self.norm1 = nn.LayerNorm(out_channels)
        self.conv2 = nn.Conv1d(
            out_channels, out_channels, kernel_size=kernel_size, dilation=dilation
        )
        self.norm2 = nn.LayerNorm(out_channels)
        self.dropout = nn.Dropout(p=dropout)
        self.residual = (
            nn.Conv1d(in_channels, out_channels, kernel_size=1)
            if in_channels != out_channels
            else nn.Identity()
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: [B, C, L]; strictly left-pad so position t depends ONLY on <= t
        h = F.pad(x, (self.pad_left, 0))
        h = self.dropout(F.gelu(self.norm1(self.conv1(h).transpose(1, 2)).transpose(1, 2)))
        h = F.pad(h, (self.pad_left, 0))
        h = self.dropout(F.gelu(self.norm2(self.conv2(h).transpose(1, 2)).transpose(1, 2)))
        return F.gelu(h + self.residual(x))


class CausalTcnClassifier(nn.Module):
    """Causal dilated Temporal Convolutional Network for multi-label incident classification."""

    def __init__(
        self,
        *,
        input_dim: int = STEP_INPUT_DIM,
        channels: int = 32,
        kernel_size: int = 3,
        dilations: Sequence[int] = (1, 2, 4, 8),
        dropout: float = 0.10,
        num_threat_labels: int = len(THREAT_LABEL_ORDER),
    ) -> None:
        super().__init__()
        self.input_dim = input_dim
        self.channels = channels
        self.kernel_size = kernel_size
        self.dilations = tuple(int(d) for d in dilations)
        self.dropout_rate = dropout
        self.num_threat_labels = num_threat_labels

        self.in_norm = nn.LayerNorm(input_dim)
        blocks: list[nn.Module] = []
        in_ch = input_dim
        for dil in self.dilations:
            blocks.append(
                _CausalResidualBlock(
                    in_ch,
                    channels,
                    kernel_size=kernel_size,
                    dilation=dil,
                    dropout=dropout,
                )
            )
            in_ch = channels
        self.blocks = nn.Sequential(*blocks)
        # Outputs: [any_incident_logit, threat_0, ..., threat_5]
        self.out_head = nn.Linear(channels, 1 + num_threat_labels)

    def forward_sequence_logits(self, x: torch.Tensor) -> torch.Tensor:
        """Return causal logits at every timestep: shape [B, L, 1 + num_threat_labels]."""
        h = self.in_norm(x).transpose(1, 2)  # [B, D, L]
        h = self.blocks(h).transpose(1, 2)  # [B, L, C]
        return self.out_head(h)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Return final-step causal logits: shape [B, 1 + num_threat_labels]."""
        return self.forward_sequence_logits(x)[:, -1, :]


def count_parameters(module: nn.Module) -> int:
    return sum(p.numel() for p in module.parameters())


def export_safe_model_artifact(
    module: nn.Module,
    *,
    model_id: str,
    sequence_length: int,
    selected_threshold: float,
    scaler_means: Sequence[float],
    scaler_stds: Sequence[float],
    architecture_params: dict[str, object],
) -> SafeModelArtifact:
    """Export model weights to a verified non-executable JSON manifest with SHA-256."""
    architecture_params = dict(architecture_params)
    if isinstance(module, CausalTcnClassifier):
        architecture_params["dilations"] = list(module.dilations)
    tensors: list[SafeTensorSpec] = []
    for name, param in sorted(module.state_dict().items()):
        arr = param.detach().to(dtype=torch.float32, device="cpu").contiguous()
        flat = tuple(float(v) for v in arr.view(-1).tolist())
        if any(not math.isfinite(v) for v in flat):
            raise ValueError(f"Non-finite weight detected in parameter {name}")
        tensors.append(
            SafeTensorSpec(
                name=name,
                shape=tuple(int(d) for d in arr.shape),
                dtype="float32",
                values_flat=flat,
            )
        )
    score_sem = (
        "unsupervised_anomaly"
        if model_id == LSTM_AE_MODEL_ID
        else "uncalibrated_probability"
    )
    artifact = SafeModelArtifact(
        model_id=model_id,
        implementation_revision=NEURAL_MODEL_REVISION,
        sequence_length=sequence_length,
        input_dim=STEP_INPUT_DIM,
        score_semantics=score_sem,
        selected_threshold=float(selected_threshold),
        scaler_means=tuple(float(m) for m in scaler_means),
        scaler_stds=tuple(float(s) for s in scaler_stds),
        architecture_params=dict(architecture_params),
        tensors=tuple(tensors),
        weights_sha256="0" * 64,
    )
    return artifact.model_copy(update={"weights_sha256": _artifact_digest(artifact)})


def load_safe_model_artifact(module: nn.Module, artifact: SafeModelArtifact) -> None:
    """Verify SHA-256 digest, parameter names, shapes, and finiteness before loading weights."""
    expected_id = {
        MaskedLstmAutoencoder: LSTM_AE_MODEL_ID,
        CausalTcnClassifier: CAUSAL_TCN_MODEL_ID,
    }.get(type(module))
    if artifact.model_id != expected_id:
        raise ValueError("Artifact model and receiver disagree")
    if any(not math.isfinite(v) for v in (*artifact.scaler_means, *artifact.scaler_stds)):
        raise ValueError("Invalid scaler value")
    actual_digest = _artifact_digest(artifact)
    if actual_digest != artifact.weights_sha256:
        raise ValueError("SafeModelArtifact integrity failure")

    if artifact.implementation_revision != NEURAL_MODEL_REVISION or artifact.input_dim != STEP_INPUT_DIM:
        raise ValueError("Incompatible model revision or input dimension")
    if len(artifact.scaler_means) != NUM_CONTINUOUS or len(artifact.scaler_stds) != NUM_CONTINUOUS:
        raise ValueError("Invalid scaler dimensions")
    if any(v <= 0 for v in artifact.scaler_stds):
        raise ValueError("Scaler standard deviations must be positive")
    if len({spec.name for spec in artifact.tensors}) != len(artifact.tensors):
        raise ValueError("Duplicate tensor name")
    if (
        isinstance(module, CausalTcnClassifier)
        and tuple(artifact.architecture_params.get("dilations", ())) != module.dilations
    ):
        raise ValueError("Incompatible temporal dilation schedule")
    expected_state = module.state_dict()
    provided_names = {t.name for t in artifact.tensors}
    if provided_names != set(expected_state):
        raise ValueError(
            f"Parameter key mismatch loading {artifact.model_id}: "
            f"missing={sorted(set(expected_state) - provided_names)}, "
            f"unexpected={sorted(provided_names - set(expected_state))}"
        )

    new_state: dict[str, torch.Tensor] = {}
    for spec in artifact.tensors:
        expected_shape = tuple(int(d) for d in expected_state[spec.name].shape)
        if spec.shape != expected_shape:
            raise ValueError(
                f"Shape mismatch for {spec.name}: expected {expected_shape}, got {spec.shape}"
            )
        if len(spec.values_flat) != math.prod(spec.shape):
            raise ValueError("Weight count and tensor shape disagree")
        if any(not math.isfinite(v) for v in spec.values_flat):
            raise ValueError(f"Non-finite weight in artifact tensor {spec.name}")
        tensor = torch.tensor(spec.values_flat, dtype=torch.float32).reshape(spec.shape)
        if not torch.isfinite(tensor).all():
            raise ValueError("Weight exceeds float32 range")
        new_state[spec.name] = tensor

    module.load_state_dict(new_state, strict=True)


__all__ = [
    "CAUSAL_TCN_MODEL_ID",
    "LSTM_AE_MODEL_ID",
    "CausalTcnClassifier",
    "MaskedLstmAutoencoder",
    "count_parameters",
    "export_safe_model_artifact",
    "load_safe_model_artifact",
]
