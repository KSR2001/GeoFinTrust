# CPU-only research dependency proposal (Phase 13 neural sequence track)

**Status: APPROVED BY OWNER AND LOCKED (2026-12-30 UTC, Phase 13; next review due 2027-03-30 UTC).** Exact wheel SHA-256 locks are recorded in `supply_chain/locks/research-cpu.lock.txt` and governed by [supply_chain/policy.json](../../supply_chain/policy.json). Core offline tools, Foundation storage/API/dashboard services, and Phase 12 baselines remain completely independent of this track. Optional accelerator wheels (`research-accel.lock.txt`) remain empty and isolated.

## Scope and trust boundary

- **Purpose:** Enable bounded, deterministic CPU-only training and evaluation for Phase 13 (`LSTM Autoencoder` and `Causal TCN`), Phase 14 (`Causal Event Transformer`), and Phase 15 (`Multimodal Geospatial Transformer`) under [the deep learning design](../research/DEEP_LEARNING.md) and [the dependency security policy](DEPENDENCIES.md).
- **Trusted origins:** Official PyTorch CPU wheel index (`https://download.pytorch.org/whl/cpu`) for `torch==2.16.0+cpu` (zero CUDA/NVIDIA libraries) and PyPI (`https://pypi.org/simple/`) for `numpy==2.6.0` and transitive pure-Python/manylinux wheels.
- **Install discipline:** Strictly hash-checked, wheel-only, no-deps installation (`pip install --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple/ --require-hashes --only-binary=:all: --no-deps -r supply_chain/locks/research-cpu.lock.txt`).
- **Serialization security:** Model checkpoints MUST store weights strictly as JSON-serialized numeric arrays / verified tensor manifests with SHA-256 digests (`weights_only` / non-pickle formats); `pickle` or untrusted serialized executable checkpoints are forbidden.

## Approved CPU-only research packages

Target lockfile: `supply_chain/locks/research-cpu.lock.txt` (`11` total packages: `2` direct + `9` transitive; `11` verified Python `3.12` wheel SHA-256 hashes; zero source distributions; zero CUDA/GPU binaries).

| Package | Official publisher and source repository | Locked version | Licence | Purpose | Transitive, native and security review | Approval status |
|---|---|---|---|---|---|---|
| `torch` | PyTorch Foundation · [pytorch/pytorch](https://github.com/pytorch/pytorch) | `2.16.0+cpu` | BSD-3-Clause / Apache-2.0 / BSD-2-Clause | Native CPU-only tensor autograd, `nn.LSTM`, causal `Conv1d`, and Transformers (Phases 13–15) | Official CPU-only Linux x86_64 wheel from `download.pytorch.org/whl/cpu` (zero `nvidia-*`/CUDA packages). Transitives: `filelock==4.7.0`, `fsspec==2026.9.0`, `jinja2==3.1.6`, `markupsafe==3.0.4`, `mpmath==1.3.0`, `networkx==3.7`, `setuptools==84.2.1`, `sympy==1.14.0`, `typing-extensions==4.16.0`. Disable pickle-based `torch.load` in favor of verified non-executable weight serialization. | APPROVED AND LOCKED (2026-12-30 UTC) |
| `numpy` | NumPy Developers · [numpy/numpy](https://github.com/numpy/numpy) | `2.6.0` | BSD-3-Clause / MIT / 0BSD / CC0-1.0 | Compact typed numerical arrays for sequence windows, masks, and metric buffers (Phases 13–16) | Official prebuilt manylinux Python `3.12` wheel; zero Python transitive dependencies. | APPROVED AND LOCKED (2026-12-30 UTC) |

## Advisory and licence audit summary

- **Advisory scan (`2026-12-30 UTC`, `pip-audit 2.10.1` against OSV/PyPI, `--disable-pip --no-deps`):** All `11` packages (`filelock==4.7.0`, `fsspec==2026.9.0`, `jinja2==3.1.6`, `markupsafe==3.0.4`, `mpmath==1.3.0`, `networkx==3.7`, `numpy==2.6.0`, `setuptools==84.2.1`, `sympy==1.14.0`, `torch==2.16.0`, `typing-extensions==4.16.0`) scanned with **`0` known vulnerabilities**.
- **Transitive licence audit:** All `11` packages use permissive open-source licences (`BSD-3-Clause`, `BSD-2-Clause`, `BSD`, `MIT`, `Apache-2.0`, `PSF-2.0`, `0BSD`, `CC0-1.0`). Zero GPL/AGPL/LGPL packages introduced.
- **Accelerator separation:** `supply_chain/locks/research-accel.lock.txt` remains empty (`approved_empty_baseline`), enforced by `tools/check_supply_chain.py`.
- **Scheduled re-review:** Re-audit advisories and wheel hashes on changes, security alerts, or by **2027-03-30 UTC**.
