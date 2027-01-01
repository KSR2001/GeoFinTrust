"""Permanent Phase 01 supply-chain positive and negative regression tests (Findings 1-4)."""

from __future__ import annotations

import copy
import importlib.util
import json
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_supply_chain",
        ROOT / "tools" / "check_supply_chain.py",
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def sc():
    return _load_checker()


@pytest.fixture()
def baseline(sc):
    policy = sc.load_policy()
    pyproject_data, lock_texts, dockerignore_text = sc.load_workspace_inputs(policy)
    return policy, pyproject_data, lock_texts, dockerignore_text


def test_workspace_locks_and_sbom_verify_cleanly(sc, baseline) -> None:
    policy, pyproject_data, lock_texts, dockerignore_text = baseline
    resolved = sc.validate_all_locks(policy, pyproject_data, lock_texts, dockerignore_text)
    assert len(resolved["python"]["runtime"]) == 20
    assert len(resolved["python"]["development"]) == 32
    assert len(resolved["images"]) == 1

    with tempfile.TemporaryDirectory() as td:
        arc = Path(td) / "clean.tar.gz"
        sha = sc.build_deterministic_archive(policy, arc)
        sbom = sc.generate_cyclonedx_sbom(policy, resolved, sha)
        sc.verify_sbom(sbom, policy, resolved, sha)


def test_reject_missing_required_runtime_and_dev_lock_entries(sc, baseline) -> None:
    policy, pyproject_data, lock_texts, dockerignore_text = baseline

    # Drop a single approved package (fastapi) from runtime.lock.txt
    trimmed_rt = []
    skipping = False
    for line in lock_texts["runtime"].splitlines():
        if line.startswith("fastapi=="):
            skipping = True
        if skipping:
            if not line.rstrip().endswith("\\"):
                skipping = False
            continue
        trimmed_rt.append(line)
    bad_locks = copy.deepcopy(lock_texts)
    bad_locks["runtime"] = "\n".join(trimmed_rt) + "\n"
    with pytest.raises(ValueError, match="Missing approved lock entries in runtime"):
        sc.validate_all_locks(policy, pyproject_data, bad_locks, dockerignore_text)

    # Empty development lock when approved packages exist
    bad_dev = copy.deepcopy(lock_texts)
    bad_dev["development"] = "# emptied\n"
    with pytest.raises(ValueError, match="Missing approved lock entries in development"):
        sc.validate_all_locks(policy, pyproject_data, bad_dev, dockerignore_text)


def test_reject_missing_approved_container_image(sc, baseline) -> None:
    policy, pyproject_data, lock_texts, dockerignore_text = baseline
    bad_locks = copy.deepcopy(lock_texts)
    bad_locks["images"] = json.dumps(
        {
            "schema_version": "1.0",
            "track": "images",
            "require_digest_pin": True,
            "images": [],
        }
    )
    with pytest.raises(ValueError, match="Missing approved container image"):
        sc.validate_all_locks(policy, pyproject_data, bad_locks, dockerignore_text)


def test_enforce_pyproject_policy_lock_version_agreement(sc, baseline) -> None:
    policy, pyproject_data, lock_texts, dockerignore_text = baseline

    # 1. Version mismatch between pyproject.toml and policy/lock
    bad_ver = copy.deepcopy(pyproject_data)
    bad_ver["project"]["optional-dependencies"]["runtime"] = [
        "pydantic==2.14.3" if d.startswith("pydantic==") else d
        for d in bad_ver["project"]["optional-dependencies"]["runtime"]
    ]
    with pytest.raises(ValueError, match="pyproject version disagrees"):
        sc.validate_all_locks(policy, bad_ver, lock_texts, dockerignore_text)

    # 2. Unpinned specifier in pyproject.toml
    unpinned = copy.deepcopy(pyproject_data)
    unpinned["project"]["optional-dependencies"]["dev"] = ["pytest>=9.0"]
    with pytest.raises(ValueError, match="exact ==version pin"):
        sc.validate_all_locks(policy, unpinned, lock_texts, dockerignore_text)

    # 3. Cross-track dependency mismatch (dev tool listed under runtime)
    wrong_track = copy.deepcopy(pyproject_data)
    wrong_track["project"]["optional-dependencies"]["runtime"].append("ruff==0.17.8")
    with pytest.raises(ValueError, match="Unapproved dependency"):
        sc.validate_all_locks(policy, wrong_track, lock_texts, dockerignore_text)

    # 4. Unknown optional group rejected
    bad_group = copy.deepcopy(pyproject_data)
    bad_group["project"]["optional-dependencies"]["shadow"] = ["fastapi==0.170.3"]
    with pytest.raises(ValueError, match="Unknown optional-dependencies group"):
        sc.validate_all_locks(policy, bad_group, lock_texts, dockerignore_text)


def test_sbom_verification_detects_missing_extra_inconsistent_and_altered_entries(
    sc,
    baseline,
) -> None:
    policy, pyproject_data, lock_texts, dockerignore_text = baseline
    resolved = sc.validate_all_locks(policy, pyproject_data, lock_texts, dockerignore_text)
    with tempfile.TemporaryDirectory() as td:
        sha = sc.build_deterministic_archive(policy, Path(td) / "clean.tar.gz")
    valid = sc.generate_cyclonedx_sbom(policy, resolved, sha)

    # Missing component
    missing_comp = copy.deepcopy(valid)
    missing_comp["components"].pop(0)
    with pytest.raises(ValueError, match="missing or altered"):
        sc.verify_sbom(missing_comp, policy, resolved, sha)

    # Extra component
    extra_comp = copy.deepcopy(valid)
    extra_comp["components"].append(
        {
            "type": "library",
            "name": "unexpected-lib",
            "version": "1.0.0",
            "purl": "pkg:pypi/unexpected-lib@1.0.0",
            "hashes": [{"alg": "SHA-256", "content": "a" * 64}],
            "properties": [{"name": "geofintrust:lock_track", "value": "runtime"}],
        }
    )
    with pytest.raises(ValueError, match="unexpected or inconsistent"):
        sc.verify_sbom(extra_comp, policy, resolved, sha)

    # Altered version
    bad_ver = copy.deepcopy(valid)
    bad_ver["components"][0]["version"] = "9.9.9"
    with pytest.raises(ValueError, match="missing or altered"):
        sc.verify_sbom(bad_ver, policy, resolved, sha)

    # Altered wheel SHA-256 hash
    bad_hash = copy.deepcopy(valid)
    bad_hash["components"][0]["hashes"][0]["content"] = "f" * 64
    with pytest.raises(ValueError, match="missing or altered"):
        sc.verify_sbom(bad_hash, policy, resolved, sha)

    # Altered container image digest
    bad_img = copy.deepcopy(valid)
    container = next(c for c in bad_img["components"] if c["type"] == "container")
    container["hashes"][0]["content"] = "e" * 64
    with pytest.raises(ValueError, match="missing or altered"):
        sc.verify_sbom(bad_img, policy, resolved, sha)

    # Altered metadata properties count
    bad_meta = copy.deepcopy(valid)
    bad_meta["metadata"]["properties"][1]["value"] = "0"
    with pytest.raises(ValueError, match="metadata properties mismatch"):
        sc.verify_sbom(bad_meta, policy, resolved, sha)

    # Altered root artifact digest
    bad_root = copy.deepcopy(valid)
    bad_root["metadata"]["component"]["hashes"][0]["content"] = "0" * 64
    with pytest.raises(ValueError, match="root component or hash mismatch"):
        sc.verify_sbom(bad_root, policy, resolved, sha)


def test_reject_missing_active_direct_dependency_groups_while_preserving_deferred_tracks(
    sc,
    baseline,
) -> None:
    """Item 6: Active runtime/dev direct dependencies cannot silently vanish; deferred stay empty."""
    policy, pyproject_data, lock_texts, dockerignore_text = baseline

    # Deleting entire active runtime group rejected
    no_runtime = copy.deepcopy(pyproject_data)
    del no_runtime["project"]["optional-dependencies"]["runtime"]
    with pytest.raises(ValueError, match="Missing required active optional-dependencies group"):
        sc.validate_all_locks(policy, no_runtime, lock_texts, dockerignore_text)

    # Deleting entire active dev group rejected
    no_dev = copy.deepcopy(pyproject_data)
    del no_dev["project"]["optional-dependencies"]["dev"]
    with pytest.raises(ValueError, match="Missing required active optional-dependencies group"):
        sc.validate_all_locks(policy, no_dev, lock_texts, dockerignore_text)

    # Dropping one direct runtime package (fastapi) rejected
    dropped_fastapi = copy.deepcopy(pyproject_data)
    dropped_fastapi["project"]["optional-dependencies"]["runtime"] = [
        d for d in dropped_fastapi["project"]["optional-dependencies"]["runtime"]
        if not d.startswith("fastapi==")
    ]
    with pytest.raises(ValueError, match="Missing required direct pyproject dependencies"):
        sc.validate_all_locks(policy, dropped_fastapi, lock_texts, dockerignore_text)

    # Active locked research-cpu group cannot be omitted
    no_research_cpu = copy.deepcopy(pyproject_data)
    del no_research_cpu["project"]["optional-dependencies"]["research-cpu"]
    with pytest.raises(ValueError, match="Missing required active optional-dependencies group"):
        sc.validate_all_locks(policy, no_research_cpu, lock_texts, dockerignore_text)

    # Deferred accelerator research track stays empty & valid even if omitted
    omitted_deferred = copy.deepcopy(pyproject_data)
    del omitted_deferred["project"]["optional-dependencies"]["research-accel"]
    res = sc.validate_all_locks(policy, omitted_deferred, lock_texts, dockerignore_text)
    assert len(res["python"]["research_cpu"]) > 0
    assert res["python"]["research_accel"] == []
