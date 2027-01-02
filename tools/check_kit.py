"""Verify the documented kit without walking private or generated trees."""
import copy
import importlib.util
import posixpath
import re
from pathlib import Path

root = Path(__file__).absolute().parents[1]

# Only add reviewed project files. Never discover Markdown by recursive search.
documents = {
    "": "AGENTS CLAUDE CONTRIBUTING GeoFinTrust-Full-Plan PROJECT_STATUS README SECURITY",
    "docs": "",
    "docs/architecture": "AGENT_ACCESS DATA GEOGRAPHY IDENTITY SYSTEM THREAT_MODEL",
    "docs/decisions": "DECISIONS",
    "docs/delivery": "ACCEPTANCE CHARTER DEPENDENCIES DEPENDENCY_PROPOSAL_01 DEPENDENCY_PROPOSAL_02 DEVELOPMENT_WORKFLOW FIRST_SESSION PHASE_00C_REPORT PHASE_00D_REPORT PHASE_00_REPORT PHASE_01B_REPORT PHASE_01_REPORT PHASE_02_REPORT PHASE_03A_ADDENDUM_REPORT PHASE_03A_FINAL_CORRECTION_REPORT PHASE_03A_REPORT PHASE_03_REPORT PHASE_04A_ADDENDUM_REPORT PHASE_04A_REPORT PHASE_04_REPORT PHASE_05A_CLOSURE_REPORT PHASE_05A_FINAL_CORRECTION_REPORT PHASE_05A_REPORT PHASE_05_REPORT PHASE_06_REPORT PHASE_06A_REPORT PHASE_07_REPORT PHASE_08_REPORT PHASE_07_08_CORRECTION_REPORT PHASE_09_REPORT PHASE_10_REPORT PHASE_11_REPORT PHASE_12_REPORT PHASE_13_REPORT PHASE_16_REPORT PHASE_17_REPORT ROADMAP ROADMAP_II",
    "docs/grc": "CONTROL_LIBRARY GOVERNANCE",
    "docs/guides": "BOOKS HARNESSES SOURCES",
    "docs/research": "DATA_CARD_PHASE11 DEEP_LEARNING EVALUATION MODEL_CARD_PHASE13 MODEL_CARD_PHASE16 MODEL_EVALUATION_REGISTER REPORT_PROTOCOL SIMULATION_GIS",
    "docs/runbooks": "INVESTIGATE OPERATIONS STORAGE_OPERATIONS",
    "examples": "README review",
    "templates": "CASE CONTROL DECISION DEPENDENCY MODEL_CARD MODEL_EVALUATION_REGISTER PHASE_REPORT README REFERENCE_NOTE RELEASE",
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def local_file(name):
    path = root
    for part in Path(name).parts:
        path /= part
        check(not path.is_symlink(), "Unexpected symlink in kit")
    check(path.is_file(), "Missing kit file " + name)
    return path


def local_target(source, url):
    return posixpath.normpath(posixpath.join(posixpath.dirname(source), url))


def visible(body):
    """Remove fenced examples before interpreting headings and inline links."""
    fence = None
    lines = []
    for line in body.splitlines():
        if fence:
            if re.fullmatch(r" {0,3}" + fence[0] + "{" + str(len(fence)) + r",}\s*", line):
                fence = None
        elif match := re.match(r"^ {0,3}(`{3,}|~{3,})", line):
            fence = match[1]
        else:
            lines.append(line)
    check(fence is None, "Unclosed Markdown fence")
    return "\n".join(lines)


# Phase ranges belong to a specific top-level roadmap and second-level section.
foundation = "# Implementation roadmap"
integration = "# Integration, governance and release roadmap"
groups = (
    (5, "A"), (11, "B"), (18, "C"), (23, "D"), (29, "E"),
    (33, "F"), (36, "G"), (39, "R"), (40, "Final synthesis"),
)

# ADR-24 phase lifecycle states: preserve complete 00-39 numbering while distinguishing
# completed, planned/active, deferred, skipped (out of scope), and local-only phases.
DEFERRED_PHASES = frozenset({14, 15})
SKIPPED_PHASES = frozenset(range(33, 39))
LOCAL_ONLY_PHASES = frozenset({39})


def check_phases(body, start, stop):
    ids = []
    chapter = section = None
    phase_bodies = {}
    current_phase = None
    for line in visible(body).splitlines():
        if line.startswith("# "):
            chapter, section, current_phase = line, None, None
        elif line.startswith("## "):
            section, current_phase = line[3:].split(" · ", 1)[0], None
        if chapter not in (foundation, integration) and line.startswith("## "):
            continue
        if re.match(r"^\s*#+\s*(?:phase\s*)?\d", line, re.IGNORECASE):
            match = re.fullmatch(r"### ([0-9]{2}) · (\S.*)", line)
            check(match, "Malformed numeric heading")
            number = int(match[1])
            check(start <= number < stop, "Unexpected phase")
            expected = next(label for end, label in groups if number < end)
            check(chapter == (foundation if number < 18 else integration)
                  and section == expected, "Phase outside its roadmap section")
            ids.append(number)
            current_phase = number
            phase_bodies[number] = []
            continue
        if current_phase is not None:
            phase_bodies[current_phase].append(line)
    check(ids == list(range(start, stop)), "Missing, duplicate or unordered phase")
    for number, lines in phase_bodies.items():
        text = "\n".join(lines)
        if number in DEFERRED_PHASES:
            check("**Status** DEFERRED" in text, f"Deferred phase {number:02d} missing DEFERRED status")
            check("SKIPPED BY OWNER / OUT OF SCOPE" not in text, f"Deferred phase {number:02d} marked skipped")
        elif number in SKIPPED_PHASES:
            check(
                "**Status** SKIPPED BY OWNER / OUT OF SCOPE" in text,
                f"Skipped phase {number:02d} missing SKIPPED BY OWNER / OUT OF SCOPE status",
            )
            check("**Status** DEFERRED" not in text, f"Skipped phase {number:02d} marked deferred")
        else:
            check("**Status** DEFERRED" not in text, f"Active/planned phase {number:02d} marked deferred")
            check(
                "**Status** SKIPPED BY OWNER / OUT OF SCOPE" not in text,
                f"Active/planned phase {number:02d} marked skipped",
            )
        if number in LOCAL_ONLY_PHASES:
            check("**Delivery policy** LOCAL ONLY" in text, f"Phase {number:02d} missing LOCAL ONLY delivery policy")
            check(
                "fresh, explicit owner instruction" in text.lower(),
                f"Phase {number:02d} missing explicit owner instruction gate",
            )
    return len(ids)


def check_project_status_lifecycle(status_body):
    """Verify PROJECT_STATUS.md distinguishes completed, planned, deferred, skipped, and local-only phases."""
    rows = {}
    for line in visible(status_body).splitlines():
        if not line.startswith("|"):
            continue
        cols = [c.strip() for c in line.strip("|").split("|")]
        if len(cols) < 2:
            continue
        item, state = cols[0], cols[1]
        range_match = re.fullmatch(r"Phases?\s+([0-9]{2})[–-]([0-9]{2})", item)
        single_match = re.fullmatch(r"Phase\s+([0-9]{2})", item)
        if range_match:
            lo, hi = int(range_match[1]), int(range_match[2])
            check(lo <= hi, "Reversed phase range in PROJECT_STATUS.md")
        elif single_match:
            lo = hi = int(single_match[1])
        else:
            continue
        for num in range(lo, hi + 1):
            check(num not in rows, f"Duplicate lifecycle state for phase {num:02d}")
            rows[num] = state
    check(set(rows) == set(range(40)), "PROJECT_STATUS.md must account for all phases 00-39")
    for num, state in rows.items():
        if num in DEFERRED_PHASES:
            check(state.startswith("DEFERRED"), f"PROJECT_STATUS.md phase {num:02d} must be DEFERRED")
        elif num in SKIPPED_PHASES:
            check(
                state.startswith("SKIPPED BY OWNER / OUT OF SCOPE"),
                f"PROJECT_STATUS.md phase {num:02d} must be SKIPPED BY OWNER / OUT OF SCOPE",
            )
        elif num in LOCAL_ONLY_PHASES:
            check("LOCAL ONLY" in state and "fresh explicit owner instruction" in state.lower(), f"PROJECT_STATUS.md phase {num:02d} must be LOCAL ONLY")
        else:
            check(
                any(
                    tok in state.lower()
                    for tok in ("complete", "pass", "planned", "in progress", "blocked")
                ),
                f"PROJECT_STATUS.md phase {num:02d} has unrecognized lifecycle state",
            )
            check("SKIPPED BY OWNER" not in state and "DEFERRED" not in state,
                  f"Active phase {num:02d} cannot be deferred or skipped in PROJECT_STATUS.md")


def expect_rejection(test, *args):
    try:
        test(*args)
    except ValueError:
        return
    raise ValueError("Invalid input accepted by " + test.__name__)


def phase_regressions(body):
    first, second = re.findall(r"^### [0-9]{2} · .+$", visible(body), re.MULTILINE)[:2]
    mutations = [
        body.replace(first, "", 1),
        body.replace(second, first, 1),
        body.replace(first, "SWAP", 1).replace(second, first, 1).replace("SWAP", second, 1),
        body + "\n### 40 · Extra",
        body + "\n### 39 · Duplicate",
        body + "\n### 39 - Duplicate",
        body + "\n### 9 · Malformed",
        body.replace(first, "```md\n" + first + "\n```", 1),
        body.replace(first, "~~~\n" + first + "\n~~~", 1),
        body.replace(first, "## Other\n" + first, 1),
        body.replace("**Status** DEFERRED", "**Status** ACTIVE", 1),
        body.replace("**Status** SKIPPED BY OWNER / OUT OF SCOPE", "**Status** ACTIVE", 1),
        body.replace("**Delivery policy** LOCAL ONLY", "**Delivery policy** PUBLIC", 1),
    ]
    for mutation in mutations:
        expect_rejection(check_phases, mutation, 0, 40)
    check_phases(body + "\n~~~\n### 01 · Example\n~~~", 0, 40)


def inventory(directory, names):
    folder = root / directory
    parent = root
    for component in Path(directory).parts:
        parent /= component
        check(not parent.is_symlink(), "Unexpected documentation symlink")
    actual = {p.name for p in folder.iterdir()
              if p.suffix.lower() == ".md" and not p.is_symlink() and p.is_file()}
    check(actual == {name + ".md" for name in names.split()},
          "Review Markdown inventory in " + (directory or "root"))


docs = {}
for directory, names in documents.items():
    inventory(directory, names)
    for stem in names.split():
        name = posixpath.join(directory, stem + ".md")
        docs[name] = local_file(name).read_text(encoding="utf-8")

assets = {
    "LICENSE", "examples/first.json", "examples/update.json",
    "pyproject.toml", "supply_chain/policy.json",
    "tools/check_kit.py", "tools/check_supply_chain.py", "tools/read_demo.py",
    "data/reference/phase05_muenster_dortmund/LICENSES_AND_ATTRIBUTION.txt",
    "data/reference/phase05_muenster_dortmund/manifest.json",
    "data/reference/phase17_lab_candidate/artifact.json",
    "data/reference/phase17_lab_candidate/bundle_provenance.json",
    "data/reference/phase17_lab_candidate/frozen_lab_manifest.json",
}
for name in assets:
    local_file(name)

links = 0
for name, body in docs.items():
    body = visible(body)
    for url in re.findall(r"\]\(([^)]+)\)", body):
        if url.startswith("https://"):
            continue
        path, _, fragment = url.partition("#")
        target = local_target(name, path) if path else name
        check(target in docs or target in assets, "Broken or unreviewed link in " + name)
        if fragment:
            headings = re.findall(r"^#+ (.+)$", visible(docs.get(target, "")), re.MULTILINE)
            anchors = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings}
            check(fragment in anchors, "Unknown heading linked from " + name)
        links += 1

phases = check_phases(docs["docs/delivery/ROADMAP.md"], 0, 18)
phases += check_phases(docs["docs/delivery/ROADMAP_II.md"], 18, 40)
plan = docs["GeoFinTrust-Full-Plan.md"]
check_phases(plan, 0, 40)
phase_regressions(plan)
check_project_status_lifecycle(docs["PROJECT_STATUS.md"])
expect_rejection(
    check_project_status_lifecycle,
    docs["PROJECT_STATUS.md"] + "\n| Phase 16 | Planned | |",
)
expect_rejection(
    check_project_status_lifecycle,
    docs["PROJECT_STATUS.md"].replace("DEFERRED", "Planned", 1),
)
expect_rejection(
    check_project_status_lifecycle,
    docs["PROJECT_STATUS.md"].replace("SKIPPED BY OWNER / OUT OF SCOPE", "Planned", 1),
)
expect_rejection(
    check_project_status_lifecycle,
    docs["PROJECT_STATUS.md"].replace("LOCAL ONLY", "PUBLIC", 1),
)
sections = plan.split("\n\n---\n\n")[1:]
mirrors = []
for name, body in docs.items():
    if name == "examples/review.md" or (name.startswith("docs/") and not name.endswith("_REPORT.md")):
        mirror = re.sub(r"\]\((?!https://|#)([^)]+)\)",
                        lambda m, source=name: "](" + local_target(source, m[1]) + ")", body.strip())
        mirrors.append(mirror)
check(sorted(s.strip() for s in sections) == sorted(mirrors), "Stale or extra full plan section")

spec = importlib.util.spec_from_file_location("demo", root / "tools" / "read_demo.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


def check_geography(rows):
    points = [r for r in rows if r["kind"] == "network.endpoint"]
    check(len(points) == 2 and points == rows[:2], "Expected two initial endpoints")
    a, b = points
    check(a["device"] and a["device"] == b["device"] and a["endpoint"] and b["endpoint"]
          and a["endpoint"] != b["endpoint"]
          and all(p["physical_position"] is None for p in points)
          and b["proxy_signal"] == "possible", "Expected uncertain network evidence")


def check_snapshots(first, update):
    for case, count, minute in ((first, 6, "07"), (update, 7, "12")):
        rows = case["records"]
        check(case["as_of"] == f"2026-11-03T08:{minute}:00Z", "Wrong cutoff")
        check([r["id"] for r in rows] == [f"EV-{i:03}" for i in range(1, count+1)],
              "Unexpected evidence sequence")
        check_geography(rows)
        result = demo.assess(case)
        check(result["physical_travel"] == "unestablished" and result["fraud"] == "undetermined",
              "Unsupported conclusion")
    request, post, referral, receipt = update["records"][3:]
    check(request["kind"] == "transfer.requested" and post["kind"] == "transfer.posted"
          and referral["kind"] == "case.referred" and referral["state"] == "open"
          and receipt["kind"] == "payment.verification",
          "Expected receipt and unresolved review")
    check(all(request[k] == post[k] == receipt[k] for k in demo.FIELDS), "Intent mismatch")
    check(demo.instant(first["complete_through"]["verification"])
          < demo.instant(receipt["occurred_at"]) < demo.instant(post["occurred_at"])
          < demo.instant(first["as_of"]) < demo.instant(receipt["received_at"])
          <= demo.instant(update["as_of"]), "Incorrect receipt timing")


first, update = [demo.read_snapshot(n) for n in ("first", "update")]
check_snapshots(first, update)
incomplete = copy.deepcopy(update)
incomplete["records"].pop(0)
expect_rejection(check_geography, incomplete["records"])
check(demo.assess(incomplete)["C-VERIFY"] == "PASS", "Payment depends on geography")
check(update["records"][-1]["id"] == "EV-007", "Expected late receipt")
check(demo.instant(first["as_of"]) < demo.instant(update["as_of"]), "Cutoff order")
check(demo.assess(first)["C-REVIEW"] == "INSUFFICIENT_EVIDENCE", "Initial review")
check(demo.assess(first)["actions_performed"] == [], "No initial operations expected")
check(update["records"][:-1] == first["records"], "Prior records changed")
check(demo.assess(first)["C-VERIFY"] == "INSUFFICIENT_EVIDENCE", "Missing evidence")
check(demo.assess(update)["C-VERIFY"] == "PASS", "Matching receipt")
check(demo.assess(update)["C-REVIEW"] == "INSUFFICIENT_EVIDENCE", "Review is open")
check(demo.assess(update)["actions_performed"] == [], "No operations expected")
changed = copy.deepcopy(update)
changed["records"][4]["amount_minor"] += 1
check(demo.assess(changed)["C-VERIFY"] == "FAIL", "Amount mismatch")
changed = copy.deepcopy(update)
changed["records"][-1]["payee"] = "OTHER"
check(demo.assess(changed)["C-VERIFY"] == "CONFLICT", "Receipt mismatch")
for field, value in (("as_of", first["as_of"]), ("tenant", "OTHER"), ("mode", "production")):
    changed = copy.deepcopy(update)
    changed[field] = value
    try:
        demo.assess(changed)
    except ValueError:
        continue
    raise ValueError("Expected rejection of " + field)
print(f"OK: {len(docs)} Markdown files, {links} local links, {phases} phases, offline case checks")
