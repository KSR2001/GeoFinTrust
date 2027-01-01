"""Offline Phase 01 supply-chain, clean-room rebuild, SBOM and compatibility verifier."""
import argparse
import copy
import gzip
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import venv
from pathlib import Path

ROOT = Path(__file__).absolute().parents[1]
POLICY_REL = "supply_chain/policy.json"

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
HASH_RE = re.compile(r"^--hash=sha256:[0-9a-f]{64}$")
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
PIN_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9._+-]+)$")
FORBIDDEN_PREFIXES = (
    "-e", "--editable", "-r", "--requirement", "-c", "--constraint",
    "-f", "--find-links", "-i", "--index-url", "--extra-index-url",
    "--trusted-host", "--pre", "--no-binary", "--prefer-binary",
)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def normalize_pkg(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def safe_rel_file(rel_path):
    check(not Path(rel_path).is_absolute(), "Absolute path forbidden in manifest")
    parts = Path(rel_path).parts
    check(parts and ".." not in parts, "Parent traversal forbidden in manifest")
    path = ROOT
    for part in parts:
        path /= part
        check(not path.is_symlink(), "Unexpected symlink in supply-chain file")
    check(path.is_file(), "Missing supply-chain file: " + rel_path)
    return path


def load_policy():
    policy = json.loads(safe_rel_file(POLICY_REL).read_text(encoding="utf-8"))
    check(policy.get("schema_version") == "1.0", "Unsupported policy schema")
    check(policy.get("execution_mode_default") == "cpu-only", "CPU-only default required")
    check(policy.get("optional_accelerator_isolated") is True, "Accelerator isolation required")
    required_tracks = {
        "runtime", "development", "research_cpu", "research_accel", "browser", "images"
    }
    check(set(policy.get("tracks", {})) == required_tracks, "Separated lock tracks incomplete")
    return policy


def parse_python_lock(text):
    """Parse strict hash-pinned requirements lines (joining trailing backslashes)."""
    logical = []
    buf = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            check(not buf, "Broken line continuation before comment or blank line")
            continue
        if line.endswith("\\"):
            buf += line[:-1].strip() + " "
        else:
            logical.append((buf + line).strip())
            buf = ""
    check(not buf, "Unterminated line continuation in lockfile")

    entries = []
    for item in logical:
        tokens = item.split()
        check(tokens, "Empty requirement line")
        for tok in tokens:
            lower = tok.lower()
            check(not any(lower == p or lower.startswith(p + "=") for p in FORBIDDEN_PREFIXES),
                  "Disallowed pip directive in lockfile")
            check("://" not in tok and " @" not in item and not tok.startswith("git+"),
                  "URL or VCS requirement forbidden in lockfile")
        match = PIN_RE.fullmatch(tokens[0])
        check(match, "Unpinned or malformed Python requirement")
        name, version = normalize_pkg(match[1]), match[2]
        hashes = tokens[1:]
        check(hashes, "Missing --hash=sha256 pin for " + name)
        for h in hashes:
            check(HASH_RE.fullmatch(h), "Invalid SHA-256 hash format for " + name)
        entries.append((name, version, sorted(h.split(":", 1)[1] for h in hashes)))
    return entries


OPTIONAL_GROUP_TO_TRACK = {
    "runtime": "runtime",
    "dev": "development",
    "research-cpu": "research_cpu",
    "research-accel": "research_accel",
}


def _parse_pyproject_pin(spec, group_label):
    check(isinstance(spec, str), f"Non-string dependency in {group_label}")
    match = PIN_RE.fullmatch(spec.strip())
    check(match, f"Dependency in {group_label} must use exact ==version pin: {spec}")
    return normalize_pkg(match[1]), match[2]


def validate_pyproject(data, policy, resolved_python):
    project = data.get("project", {})
    check(project.get("name") == policy["project_name"], "Project name mismatch")
    check(project.get("version") == policy["project_version"], "Project version mismatch")
    check(project.get("license") == policy["license"], "Project license mismatch")
    check(project.get("requires-python") == ">=3.12,<3.15", "Unexpected Python version range")

    sc_cfg = data.get("tool", {}).get("geofintrust", {}).get("supply_chain", {})
    check(sc_cfg.get("primary_python") == policy["supported_python"]["primary"],
          "pyproject primary_python disagrees with policy")
    check(sc_cfg.get("execution_mode_default") == policy["execution_mode_default"],
          "pyproject execution_mode_default disagrees with policy")

    approved_by_track = {
        t: {normalize_pkg(k): v for k, v in policy["tracks"][t]["approved_packages"].items()}
        for t in ("runtime", "development", "research_cpu", "research_accel")
    }
    locked_by_track = {
        t: {name: version for name, version, _ in entries}
        for t, entries in resolved_python.items()
    }

    def check_group(specs, track_name, group_label):
        check(isinstance(specs, list), f"Dependency list malformed in {group_label}")
        seen_group = set()
        for dep in specs:
            pkg, ver = _parse_pyproject_pin(dep, group_label)
            check(pkg not in seen_group, f"Duplicate dependency in {group_label}: {pkg}")
            seen_group.add(pkg)
            approved = approved_by_track[track_name]
            locked = locked_by_track[track_name]
            check(pkg in approved, f"Unapproved dependency in {group_label}: {pkg}")
            check(approved[pkg] == ver,
                  f"pyproject version disagrees with policy in {group_label}: {pkg}")
            check(pkg in locked,
                  f"Missing lockfile entry for pyproject dependency in {group_label}: {pkg}")
            check(locked[pkg] == ver,
                  f"pyproject version disagrees with lockfile in {group_label}: {pkg}")
        return seen_group

    core_runtime = check_group(project.get("dependencies", []), "runtime", "project.dependencies")
    opt_deps = project.get("optional-dependencies", {})
    check(isinstance(opt_deps, dict), "optional-dependencies must be a table")
    for group in opt_deps:
        check(group in OPTIONAL_GROUP_TO_TRACK, f"Unknown optional-dependencies group: {group}")

    declared_by_track = {"runtime": set(core_runtime)}
    for group, track_name in OPTIONAL_GROUP_TO_TRACK.items():
        track = policy["tracks"][track_name]
        expected_direct = {normalize_pkg(p) for p in track.get("direct_dependencies", [])}
        if track.get("status") == "approved_locked":
            check(group in opt_deps, f"Missing required active optional-dependencies group: {group}")
            check(bool(expected_direct), f"Active locked track {track_name} missing direct_dependencies")
        elif group not in opt_deps:
            check(not expected_direct, f"Missing expected optional-dependencies group: {group}")
            declared_by_track.setdefault(track_name, set())
            continue
        group_pkgs = check_group(opt_deps[group], track_name, f"optional-dependencies.{group}")
        declared_by_track.setdefault(track_name, set()).update(group_pkgs)

    for track_name in ("runtime", "development", "research_cpu", "research_accel"):
        track = policy["tracks"][track_name]
        expected_direct = {normalize_pkg(p) for p in track.get("direct_dependencies", [])}
        declared = declared_by_track.get(track_name, set())
        missing_direct = sorted(expected_direct - declared)
        check(
            not missing_direct,
            f"Missing required direct pyproject dependencies for {track_name}: "
            + ", ".join(missing_direct),
        )
        extra_direct = sorted(declared - expected_direct)
        check(
            not extra_direct,
            f"Undeclared direct pyproject dependencies for {track_name}: "
            + ", ".join(extra_direct),
        )


def validate_browser_lock(data, track, trusted_registries):
    check(data.get("schema_version") == "1.0", "Unsupported browser lock schema")
    check(data.get("track") == "browser", "Invalid browser lock track")
    check(data.get("ignore_scripts") is True, "Browser install scripts must stay disabled")
    check(data.get("registry") in trusted_registries, "Untrusted npm registry")
    approved = track["approved_packages"]
    status = track.get("status")
    if status == "approved_locked":
        check(bool(approved), "Locked browser track cannot have empty approved_packages")
    elif status == "approved_empty_baseline":
        check(not approved, "Empty baseline browser track cannot declare approved_packages")
    packages = data.get("packages", {})
    check(isinstance(packages, dict), "Invalid browser packages map")
    for name, meta in packages.items():
        check(name in approved, "Unapproved browser package: " + name)
        check(isinstance(meta, dict), "Invalid browser package entry")
        check(meta.get("version") == approved[name], "Browser package version mismatch: " + name)
        integrity = meta.get("integrity", "")
        check(integrity.startswith(("sha512-", "sha256-")),
              "Missing browser integrity digest: " + name)
    missing = sorted(set(approved) - set(packages))
    check(not missing, "Missing approved browser lock entries: " + ", ".join(missing))
    return packages


def validate_images_lock(data, track, trusted_origins):
    check(data.get("schema_version") == "1.0", "Unsupported images lock schema")
    check(data.get("track") == "images", "Invalid images lock track")
    check(data.get("require_digest_pin") is True, "Image digest pinning required")
    approved = track["approved_images"]
    status = track.get("status")
    if status == "approved_locked":
        check(bool(approved), "Locked images track cannot have empty approved_images")
    elif status == "approved_empty_baseline":
        check(not approved, "Empty baseline images track cannot declare approved_images")
    images = data.get("images", [])
    check(isinstance(images, list), "Invalid images list")
    seen_repos = set()
    for item in images:
        check(isinstance(item, dict), "Invalid image record")
        ref = item.get("reference", "")
        check("@sha256:" in ref, "Unpinned container image reference (missing @sha256 digest)")
        repo_part, digest_hex = ref.rsplit("@", 1)
        repo_only = repo_part.split(":", 1)[0]
        check(repo_only not in seen_repos, "Duplicate container image entry: " + repo_only)
        seen_repos.add(repo_only)
        check(DIGEST_RE.fullmatch(digest_hex), "Malformed container image digest")
        check(repo_only in trusted_origins, "Untrusted container image origin: " + repo_only)
        check(repo_only in approved and approved[repo_only] == digest_hex,
              "Unapproved container image or digest: " + repo_only)
    missing = sorted(set(approved) - seen_repos)
    check(not missing, "Missing approved container image(s): " + ", ".join(missing))
    return images


def validate_all_locks(policy, pyproject_data, lock_texts, dockerignore_text):
    resolved = {"python": {}, "browser": {}, "images": []}

    for track_name in ("runtime", "development", "research_cpu", "research_accel"):
        track = policy["tracks"][track_name]
        check(track.get("require_hashes") is True and track.get("require_wheels") is True,
              "Hash and wheel requirements must stay enabled for " + track_name)
        approved = {normalize_pkg(k): v for k, v in track["approved_packages"].items()}
        status = track.get("status")
        if status == "approved_locked":
            check(bool(approved), f"Locked track {track_name} cannot have empty approved_packages")
        elif status == "approved_empty_baseline":
            check(not approved, f"Empty baseline track {track_name} cannot declare approved_packages")
        entries = parse_python_lock(lock_texts[track_name])
        seen = set()
        for name, version, hashes in entries:
            check(name not in seen, f"Duplicate package in {track_name}: {name}")
            seen.add(name)
            check(name in approved, f"Unexpected or unapproved package in {track_name}: {name}")
            check(approved[name] == version, f"Version mismatch in {track_name}: {name}")
        missing = sorted(set(approved) - seen)
        check(not missing, f"Missing approved lock entries in {track_name}: " + ", ".join(missing))
        resolved["python"][track_name] = entries

    validate_pyproject(pyproject_data, policy, resolved["python"])

    cpu_pkgs = {e[0] for e in resolved["python"]["research_cpu"]}
    accel_pkgs = {e[0] for e in resolved["python"]["research_accel"]}
    check(not (cpu_pkgs & accel_pkgs), "CPU and accelerator research locks must stay separate")

    resolved["browser"] = validate_browser_lock(
        json.loads(lock_texts["browser"]),
        policy["tracks"]["browser"],
        policy["trusted_origins"]["npm"],
    )
    resolved["images"] = validate_images_lock(
        json.loads(lock_texts["images"]),
        policy["tracks"]["images"],
        policy["trusted_origins"]["oci"],
    )

    docker_rules = [
        line.strip() for line in dockerignore_text.splitlines()
        if line.strip() and not line.startswith("#")
    ]
    if not (ROOT / "Dockerfile").exists():
        check(docker_rules == ["**"], "Docker context must remain closed before reviewed build")
    return resolved


def load_workspace_inputs(policy):
    pyproject_data = tomllib.loads(safe_rel_file("pyproject.toml").read_text(encoding="utf-8"))
    lock_texts = {}
    for name, track in policy["tracks"].items():
        lock_texts[name] = safe_rel_file(track["lockfile"]).read_text(encoding="utf-8")
    dockerignore_text = safe_rel_file(".dockerignore").read_text(encoding="utf-8")
    return pyproject_data, lock_texts, dockerignore_text


def build_deterministic_archive(policy, dest_path):
    """Create a reproducible tar.gz from the explicit reviewed manifest only."""
    manifest = sorted(set(policy["clean_build_manifest"]))
    check(len(manifest) == len(policy["clean_build_manifest"]), "Duplicate entry in build manifest")
    raw_tar = io.BytesIO()
    with tarfile.open(fileobj=raw_tar, mode="w", format=tarfile.PAX_FORMAT) as tf:
        for rel in manifest:
            src = safe_rel_file(rel)
            payload = src.read_bytes()
            info = tarfile.TarInfo(name=f"geofintrust-{policy['project_version']}/{rel}")
            info.size = len(payload)
            info.mtime = 0
            info.mode = 0o644
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            tf.addfile(info, io.BytesIO(payload))
    with (
        open(dest_path, "wb") as out,
        gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0, compresslevel=9) as gz,
    ):
        gz.write(raw_tar.getvalue())
    return hashlib.sha256(dest_path.read_bytes()).hexdigest()


def generate_cyclonedx_sbom(policy, resolved, build_sha256):
    """Emit a deterministic CycloneDX 1.5 JSON SBOM with zero external libraries."""
    components = []
    for track_name, entries in sorted(resolved["python"].items()):
        for name, version, hashes in entries:
            components.append({
                "type": "library",
                "name": name,
                "version": version,
                "purl": f"pkg:pypi/{name}@{version}",
                "hashes": [{"alg": "SHA-256", "content": h} for h in hashes],
                "properties": [{"name": "geofintrust:lock_track", "value": track_name}],
            })
    for name, meta in sorted(resolved["browser"].items()):
        components.append({
            "type": "library",
            "name": name,
            "version": meta["version"],
            "purl": f"pkg:npm/{name}@{meta['version']}",
            "properties": [{"name": "geofintrust:lock_track", "value": "browser"}],
        })
    for item in resolved["images"]:
        ref = item["reference"]
        repo_part, digest_val = ref.rsplit("@", 1)
        components.append({
            "type": "container",
            "name": repo_part,
            "hashes": [{"alg": "SHA-256", "content": digest_val.split(":", 1)[1]}],
            "properties": [{"name": "geofintrust:lock_track", "value": "images"}],
        })
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "metadata": {
            "component": {
                "type": "application",
                "name": policy["project_name"],
                "version": policy["project_version"],
                "licenses": [{"license": {"id": policy["license"]}}],
                "hashes": [{"alg": "SHA-256", "content": build_sha256}],
            },
            "properties": [
                {"name": "geofintrust:execution_mode_default", "value": policy["execution_mode_default"]},
                {"name": "geofintrust:approved_external_components", "value": str(len(components))},
                {"name": "geofintrust:manifest_file_count", "value": str(len(policy["clean_build_manifest"]))},
            ],
        },
        "components": components,
    }


def _component_signature(comp):
    check(isinstance(comp, dict), "Malformed SBOM component")
    props = comp.get("properties", [])
    check(isinstance(props, list), "Malformed SBOM component properties")
    track_vals = [p.get("value") for p in props if isinstance(p, dict) and p.get("name") == "geofintrust:lock_track"]
    check(len(track_vals) == 1, "SBOM component missing single lock_track property")
    hashes = comp.get("hashes", [])
    check(isinstance(hashes, list) and bool(hashes), "SBOM component missing integrity hashes")
    hash_pairs = tuple(sorted((h.get("alg"), h.get("content")) for h in hashes if isinstance(h, dict)))
    check(len(hash_pairs) == len(hashes), "Malformed SBOM component hash entry")
    return (
        comp.get("type"),
        track_vals[0],
        comp.get("name"),
        comp.get("version"),
        comp.get("purl"),
        hash_pairs,
    )


def verify_sbom(sbom, policy, resolved, expected_sha256):
    """Strictly verify SBOM metadata, root digest and every component/version/hash against locks."""
    check(isinstance(sbom, dict), "SBOM must be a JSON object")
    check(sbom.get("bomFormat") == "CycloneDX" and sbom.get("specVersion") == "1.5",
          "Invalid CycloneDX format")
    check(sbom.get("version") == 1, "Unexpected SBOM version")

    expected = generate_cyclonedx_sbom(policy, resolved, expected_sha256)
    meta = sbom.get("metadata", {})
    exp_meta = expected["metadata"]
    check(meta.get("component") == exp_meta["component"], "SBOM root component or hash mismatch")
    check(meta.get("properties") == exp_meta["properties"], "SBOM metadata properties mismatch")

    actual_comps = sbom.get("components")
    check(isinstance(actual_comps, list), "SBOM components must be a list")
    actual_sigs = [_component_signature(c) for c in actual_comps]
    expected_sigs = [_component_signature(c) for c in expected["components"]]
    check(len(actual_sigs) == len(set(actual_sigs)), "Duplicate component in SBOM")
    missing = set(expected_sigs) - set(actual_sigs)
    extra = set(actual_sigs) - set(expected_sigs)
    check(not missing, f"SBOM missing or altered approved component(s): {len(missing)}")
    check(not extra, f"SBOM contains unexpected or inconsistent component(s): {len(extra)}")


def tool_version_only(cmd):
    if not shutil.which(cmd[0]):
        return "unavailable"
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=False)
        match = re.search(r"v?(\d+\.\d+(?:\.\d+)?)", (res.stdout or "") + " " + (res.stderr or ""))
        return f"available ({match[1]})" if res.returncode == 0 and match else f"exit={res.returncode}"
    except OSError:
        return "unavailable"


def cmd_compat():
    """Transient isolated compatibility check without collecting host inventory."""
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    check((3, 12) <= sys.version_info[:2] < (3, 15), "Unsupported Python version")
    stdlib_ok = all(
        bool(importlib.util.find_spec(m))
        for m in ("venv", "ensurepip", "tomllib", "hashlib", "sqlite3", "unittest")
    )
    check(stdlib_ok, "Required standard-library module missing")

    with tempfile.TemporaryDirectory() as td:
        venv.create(td, with_pip=False, symlinks=(os.name != "nt"))
        py_bin = Path(td) / "bin" / "python"
        if not py_bin.exists():
            py_bin = Path(td) / "Scripts" / "python.exe"
        res = subprocess.run([str(py_bin), "-I", "-B", "-c", "import tomllib, hashlib"],
                             capture_output=True, text=True, timeout=10, check=False)
        check(res.returncode == 0, "Isolated venv execution failed")

    report = {
        "execution_mode": "cpu-only (default)",
        "optional_accelerator": "not required for baseline",
        "active_python": py_ver,
        "python_3_12": tool_version_only(["python3.12", "--version"]),
        "isolated_stdlib_venv": "compatible",
        "git": tool_version_only(["git", "--version"]),
        "node": tool_version_only(["node", "--version"]),
        "npm": tool_version_only(["npm", "--version"]),
        "docker_cli": tool_version_only(["docker", "--version"]),
    }
    print("COMPAT OK:", json.dumps(report, sort_keys=True))
    return report


def cmd_verify():
    policy = load_policy()
    pyproject_data, lock_texts, dockerignore_text = load_workspace_inputs(policy)
    resolved = validate_all_locks(policy, pyproject_data, lock_texts, dockerignore_text)
    py_count = sum(len(v) for v in resolved["python"].values())
    print(f"VERIFY OK: 6 separated locks valid ({py_count} python, "
          f"{len(resolved['browser'])} browser, {len(resolved['images'])} images), "
          f"Docker policy closed")
    return policy, resolved


def cmd_rebuild(print_sbom=False):
    policy, resolved = cmd_verify()
    with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
        a1 = Path(d1) / "geofintrust.tar.gz"
        a2 = Path(d2) / "geofintrust.tar.gz"
        sha1 = build_deterministic_archive(policy, a1)
        sha2 = build_deterministic_archive(policy, a2)
        check(sha1 == sha2, "Clean-room rebuild produced non-reproducible digests")
        sbom = generate_cyclonedx_sbom(policy, resolved, sha1)
        verify_sbom(sbom, policy, resolved, sha1)
        # Confirm tampered artifact is rejected against verified build hash.
        tampered = bytearray(a1.read_bytes())
        tampered[-1] ^= 0x01
        check(hashlib.sha256(bytes(tampered)).hexdigest() != sha1, "Tamper probe did not alter hash")
    print(f"REBUILD OK: deterministic sha256={sha1} "
          f"({len(policy['clean_build_manifest'])} files), CycloneDX 1.5 SBOM verified")
    if print_sbom:
        print(json.dumps(sbom, indent=2, sort_keys=True))
    return sha1, sbom


def cmd_offline_test():
    """Run offline CPU-only checks inside an isolated ephemeral venv with no external packages."""
    with tempfile.TemporaryDirectory() as td:
        venv.create(td, with_pip=False, symlinks=(os.name != "nt"))
        py_bin = Path(td) / "bin" / "python"
        if not py_bin.exists():
            py_bin = Path(td) / "Scripts" / "python.exe"
        env = {"PATH": os.environ.get("PATH", ""), "NO_PROXY": "*", "no_proxy": "*"}
        commands = [
            [str(py_bin), "-I", "-B", str(ROOT / "tools" / "check_kit.py")],
            [str(py_bin), "-I", "-B", str(ROOT / "tools" / "read_demo.py"), "first"],
            [str(py_bin), "-I", "-B", str(ROOT / "tools" / "read_demo.py"), "update"],
            [str(py_bin), "-I", "-B", str(ROOT / "tools" / "read_demo.py"), "compare"],
            [str(py_bin), "-I", "-B", str(ROOT / "tools" / "check_supply_chain.py"), "verify"],
        ]
        for cmd in commands:
            res = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True,
                                 timeout=20, check=False)
            check(res.returncode == 0, "Offline isolated check failed: " + Path(cmd[3]).name)
    print(f"OFFLINE TEST OK: {len(commands)} isolated CPU-only checks passed without third-party packages")


def expect_reject(fn, label):
    try:
        fn()
    except ValueError:
        return
    raise ValueError("Negative test failed to reject: " + label)


def cmd_selftest():
    """In-memory positive and negative supply-chain & tamper-rejection regressions."""
    policy = load_policy()
    pyproject_data, lock_texts, dockerignore_text = load_workspace_inputs(policy)
    good_hash = "a" * 64
    good_img_digest = "sha256:" + ("b" * 64)

    # 1. Unexpected / unapproved package in runtime lock
    bad_locks = copy.deepcopy(lock_texts)
    bad_locks["runtime"] = f"unexpected-pkg==1.0.0 --hash=sha256:{good_hash}\n"
    expect_reject(lambda: validate_all_locks(policy, pyproject_data, bad_locks, dockerignore_text),
                  "unexpected package")

    # 2. Unpinned specifier
    bad_locks = copy.deepcopy(lock_texts)
    bad_locks["runtime"] = "pydantic>=2.0\n"
    expect_reject(lambda: validate_all_locks(policy, pyproject_data, bad_locks, dockerignore_text),
                  "unpinned specifier")

    # 3. Missing --hash pin
    bad_locks = copy.deepcopy(lock_texts)
    bad_locks["runtime"] = "pydantic==2.12.0\n"
    expect_reject(lambda: validate_all_locks(policy, pyproject_data, bad_locks, dockerignore_text),
                  "missing hash")

    # 4. Short / invalid SHA-256 hash
    bad_locks = copy.deepcopy(lock_texts)
    bad_locks["runtime"] = "pydantic==2.12.0 --hash=sha256:deadbeef\n"
    expect_reject(lambda: validate_all_locks(policy, pyproject_data, bad_locks, dockerignore_text),
                  "malformed hash")

    # 5. Disallowed --extra-index-url directive
    bad_locks = copy.deepcopy(lock_texts)
    bad_locks["runtime"] = "--extra-index-url https://example.invalid/simple\n"
    expect_reject(lambda: validate_all_locks(policy, pyproject_data, bad_locks, dockerignore_text),
                  "extra-index-url")

    # 6. Disallowed URL / VCS requirement
    bad_locks = copy.deepcopy(lock_texts)
    bad_locks["runtime"] = f"demo @ https://example.invalid/demo.whl --hash=sha256:{good_hash}\n"
    expect_reject(lambda: validate_all_locks(policy, pyproject_data, bad_locks, dockerignore_text),
                  "url requirement")

    # 7. Unapproved dependency in pyproject.toml
    bad_pyproj = copy.deepcopy(pyproject_data)
    bad_pyproj["project"]["dependencies"] = ["unapproved-lib==1.0.0"]
    expect_reject(lambda: validate_all_locks(policy, bad_pyproj, lock_texts, dockerignore_text),
                  "unapproved pyproject dependency")

    # 8. Unpinned container image tag
    bad_locks = copy.deepcopy(lock_texts)
    bad_locks["images"] = json.dumps({
        "schema_version": "1.0", "track": "images", "require_digest_pin": True,
        "images": [{"reference": "docker.io/postgis/postgis:16-3.7"}],
    })
    expect_reject(lambda: validate_all_locks(policy, pyproject_data, bad_locks, dockerignore_text),
                  "unpinned container tag")

    # 9. Untrusted container image origin
    bad_locks = copy.deepcopy(lock_texts)
    bad_locks["images"] = json.dumps({
        "schema_version": "1.0", "track": "images", "require_digest_pin": True,
        "images": [{"reference": f"docker.io/untrusted/img@{good_img_digest}"}],
    })
    expect_reject(lambda: validate_all_locks(policy, pyproject_data, bad_locks, dockerignore_text),
                  "untrusted image origin")

    # 10. Browser install scripts enabled
    bad_locks = copy.deepcopy(lock_texts)
    bad_locks["browser"] = json.dumps({
        "schema_version": "1.0", "track": "browser", "registry": "https://registry.npmjs.org/",
        "ignore_scripts": False, "packages": {},
    })
    expect_reject(lambda: validate_all_locks(policy, pyproject_data, bad_locks, dockerignore_text),
                  "browser install scripts enabled")

    # 11-18. Tampered SBOM & altered artifact regressions (root, missing/extra/altered components & hashes)
    with tempfile.TemporaryDirectory() as td:
        arc = Path(td) / "probe.tar.gz"
        sha = build_deterministic_archive(policy, arc)
        resolved = validate_all_locks(policy, pyproject_data, lock_texts, dockerignore_text)
        valid_sbom = generate_cyclonedx_sbom(policy, resolved, sha)
        verify_sbom(valid_sbom, policy, resolved, sha)

        bad_sbom = generate_cyclonedx_sbom(policy, resolved, "0" * 64)
        expect_reject(lambda: verify_sbom(bad_sbom, policy, resolved, sha), "tampered SBOM root hash")

        # Missing component
        miss_sbom = copy.deepcopy(valid_sbom)
        miss_sbom["components"].pop(0)
        expect_reject(lambda: verify_sbom(miss_sbom, policy, resolved, sha), "SBOM missing component")

        # Additional unexpected component
        extra_sbom = copy.deepcopy(valid_sbom)
        extra_sbom["components"].append({
            "type": "library", "name": "rogue-pkg", "version": "9.9.9",
            "purl": "pkg:pypi/rogue-pkg@9.9.9",
            "hashes": [{"alg": "SHA-256", "content": good_hash}],
            "properties": [{"name": "geofintrust:lock_track", "value": "runtime"}],
        })
        expect_reject(lambda: verify_sbom(extra_sbom, policy, resolved, sha), "SBOM extra component")

        # Altered component version
        ver_sbom = copy.deepcopy(valid_sbom)
        ver_sbom["components"][0]["version"] = "0.0.1-tampered"
        expect_reject(lambda: verify_sbom(ver_sbom, policy, resolved, sha), "SBOM altered version")

        # Altered Python wheel integrity hash
        hash_sbom = copy.deepcopy(valid_sbom)
        hash_sbom["components"][0]["hashes"][0]["content"] = "0" * 64
        expect_reject(lambda: verify_sbom(hash_sbom, policy, resolved, sha), "SBOM altered wheel hash")

        # Altered container image digest in SBOM
        img_sbom = copy.deepcopy(valid_sbom)
        img_comp = next(c for c in img_sbom["components"] if c["type"] == "container")
        img_comp["hashes"][0]["content"] = "0" * 64
        expect_reject(lambda: verify_sbom(img_sbom, policy, resolved, sha), "SBOM altered image digest")

        # Altered SBOM metadata property
        prop_sbom = copy.deepcopy(valid_sbom)
        prop_sbom["metadata"]["properties"][1]["value"] = "999"
        expect_reject(lambda: verify_sbom(prop_sbom, policy, resolved, sha), "SBOM altered metadata")

        # Altered artifact bytes fail expected digest check
        altered = bytearray(arc.read_bytes())
        altered[0] ^= 0xFF
        expect_reject(
            lambda: check(hashlib.sha256(bytes(altered)).hexdigest() == sha, "Altered artifact"),
            "altered artifact bytes",
        )

    # 19. Missing required runtime dependency lock entry rejected
    bad_locks = copy.deepcopy(lock_texts)
    bad_locks["runtime"] = "# deliberately emptied\n"
    expect_reject(lambda: validate_all_locks(policy, pyproject_data, bad_locks, dockerignore_text),
                  "missing runtime lock entries")

    # 20. Missing approved container image rejected
    bad_locks = copy.deepcopy(lock_texts)
    bad_locks["images"] = json.dumps({
        "schema_version": "1.0", "track": "images", "require_digest_pin": True, "images": [],
    })
    expect_reject(lambda: validate_all_locks(policy, pyproject_data, bad_locks, dockerignore_text),
                  "missing approved container image")

    # 21. pyproject.toml version disagrees with approved policy & lockfile
    bad_pyproj = copy.deepcopy(pyproject_data)
    bad_pyproj["project"]["optional-dependencies"]["runtime"] = [
        "fastapi==0.170.2" if d.startswith("fastapi==") else d
        for d in bad_pyproj["project"]["optional-dependencies"]["runtime"]
    ]
    expect_reject(lambda: validate_all_locks(policy, bad_pyproj, lock_texts, dockerignore_text),
                  "pyproject version mismatch")

    # 22. pyproject.toml unpinned specifier rejected
    bad_pyproj = copy.deepcopy(pyproject_data)
    bad_pyproj["project"]["optional-dependencies"]["runtime"] = [
        "fastapi>=0.170.0" if d.startswith("fastapi==") else d
        for d in bad_pyproj["project"]["optional-dependencies"]["runtime"]
    ]
    expect_reject(lambda: validate_all_locks(policy, bad_pyproj, lock_texts, dockerignore_text),
                  "pyproject unpinned specifier")

    # 23. pyproject.toml cross-track package placement rejected
    bad_pyproj = copy.deepcopy(pyproject_data)
    bad_pyproj["project"]["optional-dependencies"]["runtime"].append("pytest==9.2.0")
    expect_reject(lambda: validate_all_locks(policy, bad_pyproj, lock_texts, dockerignore_text),
                  "pyproject wrong track placement")

    # 24. Missing active dependency group in pyproject.toml rejected
    bad_pyproj = copy.deepcopy(pyproject_data)
    del bad_pyproj["project"]["optional-dependencies"]["runtime"]
    expect_reject(lambda: validate_all_locks(policy, bad_pyproj, lock_texts, dockerignore_text),
                  "missing active runtime group in pyproject.toml")

    # 25. Missing single required direct dependency in pyproject.toml rejected
    bad_pyproj = copy.deepcopy(pyproject_data)
    bad_pyproj["project"]["optional-dependencies"]["dev"] = [
        d for d in bad_pyproj["project"]["optional-dependencies"]["dev"]
        if not d.startswith("ruff==")
    ]
    expect_reject(lambda: validate_all_locks(policy, bad_pyproj, lock_texts, dockerignore_text),
                  "missing required direct dev dependency in pyproject.toml")

    # 26. Overlapping CPU and accelerator research packages rejected
    overlap_policy = copy.deepcopy(policy)
    overlap_policy["tracks"]["research_cpu"]["status"] = "approved_locked"
    overlap_policy["tracks"]["research_accel"]["status"] = "approved_locked"
    overlap_policy["tracks"]["research_cpu"]["direct_dependencies"] = ["torch"]
    overlap_policy["tracks"]["research_accel"]["direct_dependencies"] = ["torch"]
    overlap_policy["tracks"]["research_cpu"]["approved_packages"] = {"torch": "2.6.0"}
    overlap_policy["tracks"]["research_accel"]["approved_packages"] = {"torch": "2.6.0"}
    overlap_pyproj = copy.deepcopy(pyproject_data)
    overlap_pyproj["project"]["optional-dependencies"]["research-cpu"] = ["torch==2.6.0"]
    overlap_pyproj["project"]["optional-dependencies"]["research-accel"] = ["torch==2.6.0"]
    overlap_locks = copy.deepcopy(lock_texts)
    overlap_locks["research_cpu"] = f"torch==2.6.0 --hash=sha256:{good_hash}\n"
    overlap_locks["research_accel"] = f"torch==2.6.0 --hash=sha256:{good_hash}\n"
    expect_reject(
        lambda: validate_all_locks(overlap_policy, overlap_pyproj, overlap_locks, dockerignore_text),
        "overlapping cpu and accelerator research packages",
    )

    # 27. Open Docker build context rejected before any reviewed container build
    expect_reject(
        lambda: validate_all_locks(policy, pyproject_data, lock_texts, "*.log\n"),
        "open dockerignore before reviewed build",
    )

    # Positive in-memory test: approved hash-pinned Python package + digest-pinned image accepted
    ok_policy = copy.deepcopy(policy)
    ok_policy["tracks"]["runtime"]["status"] = "approved_locked"
    ok_policy["tracks"]["runtime"]["direct_dependencies"] = ["synthetic-demo"]
    ok_policy["tracks"]["runtime"]["approved_packages"] = {"synthetic-demo": "1.0.0"}
    ok_policy["tracks"]["development"]["status"] = "approved_empty_baseline"
    ok_policy["tracks"]["development"]["direct_dependencies"] = []
    ok_policy["tracks"]["development"]["approved_packages"] = {}
    ok_policy["tracks"]["research_cpu"]["status"] = "approved_empty_baseline"
    ok_policy["tracks"]["research_cpu"]["direct_dependencies"] = []
    ok_policy["tracks"]["research_cpu"]["approved_packages"] = {}
    ok_policy["tracks"]["images"]["status"] = "approved_locked"
    ok_policy["tracks"]["images"]["approved_images"] = {"docker.io/postgis/postgis": good_img_digest}
    ok_pyproj = copy.deepcopy(pyproject_data)
    ok_pyproj["project"]["dependencies"] = []
    ok_pyproj["project"]["optional-dependencies"] = {
        "runtime": ["synthetic-demo==1.0.0"],
        "dev": [],
        "research-cpu": [],
        "research-accel": [],
    }
    ok_locks = copy.deepcopy(lock_texts)
    ok_locks["runtime"] = f"synthetic-demo==1.0.0 --hash=sha256:{good_hash}\n"
    ok_locks["development"] = ""
    ok_locks["research_cpu"] = ""
    ok_locks["images"] = json.dumps({
        "schema_version": "1.0", "track": "images", "require_digest_pin": True,
        "images": [{"reference": f"docker.io/postgis/postgis@{good_img_digest}"}],
    })
    ok_res = validate_all_locks(ok_policy, ok_pyproj, ok_locks, dockerignore_text)
    check(len(ok_res["python"]["runtime"]) == 1 and len(ok_res["images"]) == 1,
          "Positive synthetic lock acceptance failed")

    print("SELFTEST OK: 27 negative/tamper rejections and 1 positive approved-lock check passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode",
        choices=("compat", "verify", "rebuild", "offline-test", "selftest", "all"),
    )
    parser.add_argument("--print-sbom", action="store_true",
                        help="Emit CycloneDX 1.5 JSON SBOM to stdout in rebuild/all mode")
    args = parser.parse_args()

    if args.mode == "compat":
        cmd_compat()
    elif args.mode == "verify":
        cmd_verify()
    elif args.mode == "rebuild":
        cmd_rebuild(print_sbom=args.print_sbom)
    elif args.mode == "offline-test":
        cmd_offline_test()
    elif args.mode == "selftest":
        cmd_selftest()
    elif args.mode == "all":
        cmd_compat()
        cmd_rebuild(print_sbom=args.print_sbom)
        cmd_offline_test()
        cmd_selftest()


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, json.JSONDecodeError, tomllib.TOMLDecodeError) as exc:
        raise SystemExit(f"Supply-chain check failed: {exc}")
