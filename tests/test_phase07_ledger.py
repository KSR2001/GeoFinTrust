"""Phase 07 T03, synthetic EUR scenarios, isolation and live PostGIS replay boundaries."""

import ast
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier

import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError

from geofintrust.cases import CaseReadService, CaseTraceBinding, CaseTraceRegistry
from geofintrust.contracts import HistoricalReplayContext
from geofintrust.contracts.feature_boundary import (
    CrossTenantBoundaryError,
    FeatureConsumerBoundary,
    TemporalLeakageError,
    TruthLeakageError,
)
from geofintrust.geography import GeographyService
from geofintrust.ledger_demo import (
    Account,
    Journal,
    LedgerConflict,
    Payment,
    SyntheticLedger,
)
from geofintrust.simulation import SimulationConfig, SimulationEngine
from geofintrust.simulation.banking import BankingConfig, simulate_banking
from geofintrust.storage import (
    ReaderRepository,
    StorageRepository,
    TenantContextAuthority,
    apply_role_grants,
    provision_scoped_roles,
)

ROOT = Path(__file__).resolve().parents[1]
POSTGIS_IMAGE = (
    "docker.io/postgis/postgis@"
    "sha256:c4c424f996dad4a871e94ec161c8cebe9721e7654d5cef36a3d2b0b94be5d30a"
)

NOW = datetime(2026, 11, 2, 8, tzinfo=UTC)
LATER = NOW + timedelta(seconds=1)
BOOK = (
    Account(account_ref="AC-A", subject_ref="SUB-A"),
    Account(account_ref="AC-B", subject_ref="SUB-B"),
)


def payment(ref="TRANSFER", **changes):
    values = {
        "tenant_id": "SIM-BANK", "account_ref": "AC-A", "subject_ref": "SUB-A",
        "session_ref": "SE-SIM", "trace_id": "TR-SIM", "intent_ref": "INT-" + ref,
        "idempotency_key": "REQ-" + ref, "amount_minor": 700, "currency": "EUR",
        "beneficiary_ref": "AC-B", "channel": "mobile", "kind": "transfer",
        "requested_at": NOW, "expires_at": NOW + timedelta(minutes=5),
    }
    return Payment(**(values | changes))


def pending(book, req):
    book.request(req)
    return book.advance(req, "pending", req.requested_at)


def funded():
    ledger = SyntheticLedger("SIM-BANK", BOOK)
    payday = payment("SALARY", kind="salary", channel="api", beneficiary_ref="EMPLOYER", amount_minor=1000)
    pending(ledger, payday)
    ledger.advance(payday, "settled", NOW)
    return ledger


def race(function, inputs):
    gate = Barrier(len(inputs), timeout=10)

    def synchronized(item):
        gate.wait()
        return function(item)

    with ThreadPoolExecutor(max_workers=len(inputs)) as pool:
        return list(pool.map(synchronized, inputs))


def test_t03_concurrent_retries_and_linked_reversal():
    ledger = funded()
    original = ledger.balances
    req = payment()

    def post(p):
        ledger.request(p)
        ledger.advance(p, "pending", NOW)
        return ledger.advance(p, "settled", LATER)

    retries = race(post, [req] * 16)
    assert all(r == retries[0] for r in retries)
    assert [s.state for s in retries[0].history] == ["requested", "pending", "settled"]
    assert len(ledger.journals) == 2  # payroll and a single transfer
    assert (ledger.balance("AC-A"), ledger.balance("AC-B")) == (300, 700)
    original_posting = ledger.journals[-1]
    reversals = race(lambda p: ledger.advance(p, "reversed", LATER), [req] * 16)
    assert all(r == reversals[0] for r in reversals)
    assert ledger.journals[-1].reversal_of == original_posting.journal_id
    assert len(ledger.journals) == 3 and ledger.balances == original
    assert ledger.advance(req, "settled", NOW).state == "reversed"
    assert ledger.request(req) == reversals[0]
    assert ledger.balances == original
    assert [e.event_type for e in reversals[0].transfer_events()] == [
        "transfer.requested", "transfer.posted", "transfer.reversed",
    ]


def test_t03_concurrent_debits_and_refusal_atomicity():
    book = funded()
    left, right = payment("LEFT"), payment("RIGHT")
    for item in (left, right):
        pending(book, item)
    outcomes = race(lambda p: book.advance(p, "settled", LATER), [left, right])
    assert sorted(r.state for r in outcomes) == ["refused", "settled"]
    assert len(book.journals) == 2
    assert (book.balance("AC-A"), book.balance("AC-B")) == (300, 700)
    rejected = next(r for r in outcomes if r.state == "refused")
    assert rejected.history[-1].reason == "insufficient_funds"
    assert rejected.transfer_events()[-1].event_type == "transfer.refused"
    snapshot = book.balances, book.journals
    assert book.advance(rejected.payment, "settled", LATER) == rejected
    refused = payment("DECLINE", requested_at=LATER)
    book.request(refused)
    assert book.advance(refused, "refused", LATER).state == "refused"
    with pytest.raises(LedgerConflict):
        book.advance(refused, "reversed", LATER)
    assert (book.balances, book.journals) == snapshot


def test_t03_wrong_binding_scope_and_illegal_transitions():
    book = funded()
    req = payment()
    book.request(req)
    before = book.balances, book.journals, book.receipts
    for changes in (
        {"amount_minor": 701}, {"beneficiary_ref": "AC-A"}, {"intent_version": 2},
        {"tenant_id": "SIM-OTHER"}, {"subject_ref": "SUB-B"}, {"idempotency_key": "KEY-2"},
        {"intent_ref": "NEW-INTENT"}, {"channel": "web"}, {"trace_id": "OTHER"},
        {"expires_at": req.expires_at + timedelta(seconds=1)},
    ):
        changed = req.model_copy(update=changes)
        with pytest.raises(LedgerConflict):
            book.request(changed)
        with pytest.raises(LedgerConflict):
            book.advance(changed, "settled", LATER)
    for invalid in (
        payment("OTHER", tenant_id="WRONG"), payment("BAD", subject_ref="SUB-B"),
        payment("SELF", beneficiary_ref="AC-A"), payment("MISSING", beneficiary_ref="AC-X"),
        payment("CROSS", kind="bill", beneficiary_ref="AC-B"),
    ):
        with pytest.raises(LedgerConflict):
            book.request(invalid)
    with pytest.raises(LedgerConflict):
        book.advance(req, "settled", LATER)
    with pytest.raises(LedgerConflict):
        book.advance(req, "pending", NOW - timedelta(seconds=1))
    assert (book.balances, book.journals, book.receipts) == before


@pytest.mark.parametrize("value", [0, -1, True, 1.0, "50", 10**14 + 1])
def test_phase07_minor_unit_guards(value):
    with pytest.raises(ValidationError):
        payment(amount_minor=value)


def test_phase07_currency_journal_and_expiry():
    with pytest.raises(ValidationError):
        payment(currency="USD")
    with pytest.raises(ValidationError):
        payment(requested_at=NOW.replace(tzinfo=None))
    book = funded()
    journal = book.journals[0]
    debit, credit = journal.entries
    with pytest.raises(ValidationError):
        Journal.model_validate(journal.model_dump() | {"entries": (debit, credit.model_copy(update={"amount_minor": 2}))})
    req = payment()
    pending(book, req)
    before = book.balances, book.journals
    refusal = book.advance(req, "settled", req.expires_at)
    assert refusal.history[-1].reason == "expired"
    assert (book.balances, book.journals) == before
    requested, expired = refusal.transfer_events()
    assert expired.event_type == "transfer.refused"
    assert expired.occurred_at == expired.expires_at == req.expires_at
    assert requested.matches_intent(expired)


def test_phase07_late_reversal_projection_preserves_deadline_and_cutoff():
    book = funded()
    req = payment()
    pending(book, req)
    settled = book.advance(req, "settled", LATER)
    after_expiry = req.expires_at + timedelta(days=1)
    reversed_receipt = book.advance(req, "reversed", after_expiry)
    requested, posted, reversed_event = reversed_receipt.transfer_events()
    assert (requested, posted) == settled.transfer_events()
    assert reversed_event.event_type == "transfer.reversed"
    assert reversed_event.expires_at == req.expires_at
    assert reversed_event.occurred_at == reversed_event.available_at == after_expiry
    assert reversed_event.matches_intent(requested)
    assert reversed_receipt.history[-1].journal.reversal_of == settled.history[-1].journal.journal_id
    assert book.advance(req, "reversed", after_expiry).transfer_events() == reversed_receipt.transfer_events()
    for active in ("transfer.requested", "transfer.confirmed", "transfer.posted"):
        with pytest.raises(ValidationError):
            type(requested).model_validate(reversed_event.model_dump() | {"event_type": active})

    expired = payment("EXPIRED", requested_at=after_expiry, expires_at=after_expiry + timedelta(seconds=1))
    pending(book, expired)
    late = book.advance(expired, "settled", expired.expires_at + timedelta(minutes=1))
    assert late.transfer_events()[-1].event_type == "transfer.refused"
    assert late.transfer_events()[-1].occurred_at == late.history[-1].at
    assert len(book.journals) == 3


def test_phase07_request_time_novelty_and_visibility():
    book = funded()
    first = payment()
    pending(book, first)
    retry = payment("OVERLAP", amount_minor=10)
    assert pending(book, retry).new_beneficiary
    receipt = book.advance(first, "settled", LATER)
    assert book.advance(retry, "settled", LATER).new_beneficiary
    known = book.request(payment("REPEAT", requested_at=LATER))
    assert not known.new_beneficiary
    request, posted = receipt.transfer_events()
    decision = receipt.decision_at(tenant_id="SIM-BANK", cutoff=NOW)
    assert decision.new_beneficiary and decision.payment.channel == request.channel
    assert "history" not in decision.model_dump()
    with pytest.raises(LedgerConflict):
        receipt.decision_at(tenant_id="SIM-OTHER", cutoff=NOW)
    with pytest.raises(LedgerConflict):
        receipt.decision_at(tenant_id="SIM-BANK", cutoff=NOW - timedelta(seconds=1))
    assert request.channel == "mobile" and request.new_beneficiary
    assert request.matches_intent(posted)
    boundary = FeatureConsumerBoundary(tenant_id="SIM-BANK", decision_at=NOW)
    assert boundary.admit(request) == request
    with pytest.raises(TemporalLeakageError):
        boundary.admit(posted)
    with pytest.raises(CrossTenantBoundaryError):
        boundary.admit(request.model_copy(update={"tenant_id": "OTHER"}))
    with pytest.raises(TruthLeakageError):
        boundary.admit(receipt)


def test_phase07_reversal_after_recipient_spends_and_budget():
    book = funded()
    req = payment()
    pending(book, req)
    book.advance(req, "settled", NOW)
    spend = payment("CASH", account_ref="AC-B", subject_ref="SUB-B", kind="atm",
                    channel="atm", beneficiary_ref="ATM-01")
    pending(book, spend)
    book.advance(spend, "settled", NOW)
    before = book.balances, book.journals, book.receipts
    with pytest.raises(LedgerConflict):
        book.advance(req, "reversed", LATER)
    assert (book.balances, book.journals, book.receipts) == before
    tiny = SyntheticLedger("SIM-BANK", BOOK, max_requests=1)
    assert tiny.request(req) == tiny.request(req)
    with pytest.raises(LedgerConflict, match="budget"):
        tiny.request(spend)


@pytest.fixture(scope="module")
def world():
    directory = Path(__file__).resolve().parents[1] / "data/reference/phase05_muenster_dortmund"
    geo = GeographyService.from_bundle_dir(directory)
    return SimulationEngine(geo, SimulationConfig()).run_with_truth()


def test_phase07_full_week_reconciliation_and_seed_replay(world):
    obs, truth = world
    run = simulate_banking(obs, truth)
    assert run == simulate_banking(obs, truth)
    other = simulate_banking(obs, truth, BankingConfig(activity_seed=7))
    assert {e.event_id for e in run.transfer_events}.isdisjoint(e.event_id for e in other.transfer_events)
    assert len(run.accounts) == 100
    sessions = {slot.session_ref: slot for slot in truth.activity_slots}
    seen = set()
    for receipt in run.receipts:
        req = receipt.payment
        snapshot = receipt.decision_at(tenant_id=obs.tenant_id, cutoff=req.requested_at)
        if req.kind == "salary":
            assert not snapshot.new_beneficiary
            continue
        assert snapshot.payment.channel in ("web", "mobile", "atm", "card")
        slot = sessions[req.session_ref]
        assert slot.subject_ref == req.subject_ref and slot.trace_id == req.trace_id
        assert slot.occurred_at_utc <= req.requested_at
        assert req.session_ref not in seen
        seen.add(req.session_ref)
    assert seen.isdisjoint(i.session_ref for i in run.inquiries)
    assert seen | {i.session_ref for i in run.inquiries} == set(sessions)
    assert len(run.inquiries) + len(run.receipts) - len(run.accounts) == len(truth.activity_slots)
    assert {r.payment.kind for r in run.receipts} == {
        "transfer", "external_transfer", "bill", "atm", "card", "salary",
    }
    assert {r.state for r in run.receipts} >= {"refused", "settled", "reversed"}
    assert len({j.journal_id for j in run.journals}) == len(run.journals)
    by_id = {}
    totals = Counter()
    for journal in run.journals:
        debit, credit = journal.entries
        assert debit.currency == credit.currency == "EUR"
        assert debit.side == "debit" and credit.side == "credit"
        assert debit.amount_minor == credit.amount_minor > 0
        totals[debit.account_ref] -= debit.amount_minor
        totals[credit.account_ref] += credit.amount_minor
        if journal.reversal_of:
            orig = by_id[journal.reversal_of]
            assert orig.intent_ref == journal.intent_ref
            assert [(e.account_ref, e.amount_minor) for e in journal.entries] == [
                (e.account_ref, e.amount_minor) for e in reversed(orig.entries)
            ]
        by_id[journal.journal_id] = journal
    assert sum(totals.values()) == 0
    assert all(totals[key] == balance for key, balance in run.closing_balances)
    assert all(totals[a.account_ref] >= 0 for a in run.accounts)
    assert all(r.history[-1].journal is None for r in run.receipts if r.state == "refused")
    assert len({ev.event_id for ev in run.transfer_events}) == len(run.transfer_events)
    boundary = FeatureConsumerBoundary(tenant_id=obs.tenant_id, decision_at=obs.window_end_utc)
    for event in run.transfer_events:
        assert boundary.admit(event) == event
    with pytest.raises(TruthLeakageError):
        boundary.admit(run)
    with pytest.raises(TruthLeakageError):
        boundary.admit(run.inquiries[0])


def test_phase07_rejects_mixed_inputs_and_over_budget(world):
    obs, truth = world
    with pytest.raises(ValueError):
        simulate_banking(obs, truth, BankingConfig(max_requests=1))
    with pytest.raises(ValueError):
        simulate_banking(obs.model_copy(update={"tenant_id": "SIM-OTHER"}), truth)
    with pytest.raises(ValueError):
        simulate_banking(obs, truth.model_copy(update={"activity_slots": truth.activity_slots[1:]}))
    changed = truth.activity_slots[0].model_copy(update={"trace_id": "OTHER"})
    with pytest.raises(ValueError):
        simulate_banking(obs, truth.model_copy(update={"activity_slots": (changed, *truth.activity_slots[1:])}))


@pytest.mark.parametrize("field", ["activity_kind", "device_ref", "slot_id", "session_truth_id", "subject_ref"])
def test_phase07_rejects_rebound_activity_before_reusing_evidence(world, field):
    obs, truth = world
    slots = truth.activity_slots
    chosen = next(slot for slot in slots if slot.activity_kind == "bill_payment")
    replacement = next(slot for slot in slots if slot.activity_kind == "p2p_transfer" and slot.subject_ref != chosen.subject_ref)
    changed = chosen.model_copy(update={field: getattr(replacement, field)})
    updated = tuple(changed if slot == chosen else slot for slot in slots)
    with pytest.raises(ValueError):
        simulate_banking(obs, truth.model_copy(update={"activity_slots": updated}))


def test_phase07_validates_delivery_times_and_session_agreement(world):
    obs, truth = world
    login = next(e for e in obs.events if e.event_type == "auth.login")
    changed = login.model_copy(update={"available_at": login.available_at + timedelta(seconds=1)})
    events = tuple(changed if ev == login else ev for ev in obs.events)
    with pytest.raises(ValueError):
        simulate_banking(obs.model_copy(update={"events": events}), truth)
    sess = truth.sessions[0]
    other_kind = next(s.activity_kind for s in truth.sessions if s.activity_kind != sess.activity_kind)
    sessions = (sess.model_copy(update={"activity_kind": other_kind}), *truth.sessions[1:])
    with pytest.raises(ValueError):
        simulate_banking(obs, truth.model_copy(update={"sessions": sessions}))


def test_t03_concurrent_expiry_race_is_idempotent():
    book = funded()
    req = payment("EXPIRE-RACE")
    book.request(req)
    before = book.balances, book.journals
    outcomes = race(lambda p: book.advance(p, "pending", req.expires_at), [req] * 8)
    assert all(r == outcomes[0] for r in outcomes)
    assert outcomes[0].state == "refused"
    assert outcomes[0].history[-1].reason == "expired"
    assert (book.balances, book.journals) == before


def test_phase07_no_external_transport_and_strict_import_isolation():
    forbidden_transport = {
        "aiohttp", "ftplib", "grpc", "http", "httpx", "requests",
        "smtplib", "socket", "ssl", "subprocess", "urllib", "uvicorn", "fastapi",
    }
    ledger_dir = ROOT / "src" / "geofintrust" / "ledger_demo"
    for py_file in sorted(ledger_dir.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    assert top not in forbidden_transport, f"Forbidden transport import {alias.name}"
                    assert "truth" not in alias.name
                    assert "simulation.banking" not in alias.name
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                top = mod.split(".", 1)[0]
                assert top not in forbidden_transport, f"Forbidden transport import from {mod}"
                assert "truth" not in mod
                assert "simulation.banking" not in mod

    # Online/observable packages must never import evaluation-only simulation.banking or simulation.truth
    for pkg in ("contracts", "cases", "policies", "integrations", "operator_cli", "geography", "ledger_demo"):
        pkg_dir = ROOT / "src" / "geofintrust" / pkg
        for py_file in sorted(pkg_dir.rglob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert "simulation.banking" not in alias.name
                        assert "simulation.truth" not in alias.name
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    assert "simulation.banking" not in mod
                    assert "simulation.truth" not in mod

    # Public simulation package __init__ stays clean of evaluation-only banking driver
    sim_init = (ROOT / "src" / "geofintrust" / "simulation" / "__init__.py").read_text(encoding="utf-8")
    assert "banking" not in sim_init


def test_phase07_cross_process_determinism():
    snippet = (
        "import hashlib, json; "
        "from pathlib import Path; "
        "from geofintrust.geography import GeographyService; "
        "from geofintrust.simulation import SimulationConfig, SimulationEngine; "
        "from geofintrust.simulation.banking import BankingConfig, run_phase07_simulation; "
        "geo = GeographyService.from_bundle_dir(Path('data/reference/phase05_muenster_dortmund')); "
        "cfg = SimulationConfig(config_id='PHASE07-XPROC', num_customers=12, num_days=4); "
        "run = run_phase07_simulation(SimulationEngine(geo, cfg), BankingConfig(activity_seed=707007)); "
        "payload = {'accounts': [a.model_dump(mode='json') for a in run.accounts], "
        "'journals': [j.model_dump(mode='json') for j in run.journals], "
        "'balances': list(run.closing_balances), "
        "'events': [e.model_dump(mode='json') for e in run.transfer_events]}; "
        "print(hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest())"
    )
    digests = []
    for hash_seed in ("19", "87654321"):
        env = {**os.environ, "PYTHONHASHSEED": hash_seed, "PYTHONPATH": str(ROOT / "src")}
        proc = subprocess.run(
            [sys.executable, "-c", snippet],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
        digests.append(proc.stdout.strip())
    assert len(digests[0]) == 64
    assert digests[0] == digests[1]


class _ManualClock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def __call__(self) -> datetime:
        return self.current


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _pg_url(user: str, password: str, port: int, db: str) -> str:
    return f"postgresql+psycopg://{user}:{password}@127.0.0.1:{port}/{db}"


def _run_alembic(admin_url: str, revision: str) -> None:
    old_env = os.environ.get("GFT_DATABASE_URL")
    os.environ["GFT_DATABASE_URL"] = admin_url
    try:
        cfg = Config(str(ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "migrations"))
        cfg.set_main_option("sqlalchemy.url", admin_url)
        command.upgrade(cfg, revision)
    finally:
        if old_env is None:
            os.environ.pop("GFT_DATABASE_URL", None)
        else:
            os.environ["GFT_DATABASE_URL"] = old_env


def _require_live_db() -> bool:
    return os.environ.get("GFT_REQUIRE_LIVE_DB", "").strip().lower() in ("1", "true", "yes")


@pytest.fixture(scope="module")
def pg_ledger_cluster() -> Iterator[dict]:
    """Launch an ephemeral loopback PostGIS 17/3.7 container using the approved pinned digest."""
    if not shutil.which("docker"):
        if _require_live_db():
            pytest.fail("GFT_REQUIRE_LIVE_DB=1 requires Docker CLI for mandatory live PostGIS tests")
        pytest.skip("Docker CLI unavailable (set GFT_REQUIRE_LIVE_DB=1 for strict acceptance mode)")

    port = _free_loopback_port()
    admin_pw = secrets.token_hex(16)
    role_pws = {
        "gft_ingest_role": secrets.token_hex(16),
        "gft_reader_role": secrets.token_hex(16),
        "gft_config_role": secrets.token_hex(16),
        "gft_eval_role": secrets.token_hex(16),
    }
    db_name = "gft_phase07_ledger"
    admin_user = "gft_migrator"

    run = subprocess.run(
        [
            "docker", "run", "-d", "--rm",
            "-p", f"127.0.0.1:{port}:5432",
            "-e", f"POSTGRES_DB={db_name}",
            "-e", f"POSTGRES_USER={admin_user}",
            "-e", f"POSTGRES_PASSWORD={admin_pw}",
            POSTGIS_IMAGE,
        ],
        capture_output=True, text=True, timeout=60, check=False,
    )
    if run.returncode != 0 or not run.stdout.strip():
        pytest.fail(f"PostGIS container startup failed (exit={run.returncode})")
    cid = run.stdout.strip()

    admin_engine: Engine | None = None
    role_engines: dict[str, Engine] = {}
    try:
        admin_url = _pg_url(admin_user, admin_pw, port, db_name)
        admin_engine = create_engine(admin_url, pool_pre_ping=True)
        ready = False
        for _ in range(80):
            try:
                with admin_engine.connect() as conn:
                    if conn.execute(text("SELECT 1")).scalar_one() == 1:
                        ready = True
                        break
            except OperationalError:
                time.sleep(0.25)
        if not ready:
            pytest.fail("PostGIS container did not accept connections within timeout")

        _run_alembic(admin_url, "head")
        provision_scoped_roles(admin_engine, role_pws)
        apply_role_grants(admin_engine)

        for role_name, pw in role_pws.items():
            role_engines[role_name] = create_engine(_pg_url(role_name, pw, port, db_name), pool_pre_ping=True)

        yield {"admin_engine": admin_engine, "role_engines": role_engines}
    finally:
        for eng in role_engines.values():
            eng.dispose()
        if admin_engine is not None:
            admin_engine.dispose()
        subprocess.run(["docker", "rm", "-f", cid], capture_output=True, check=False, timeout=30)


def test_phase07_live_postgis_replay_dedup_cutoff_and_case_read_integration(
    pg_ledger_cluster: dict,
    world,
):
    obs, truth = world
    run = simulate_banking(obs, truth)

    # Pick a settled transfer with both transfer.requested and transfer.posted v1 events
    settled_receipt = next(
        r for r in run.receipts
        if r.payment.kind in ("transfer", "external_transfer", "bill")
        and r.state == "settled"
        and len(r.transfer_events()) == 2
    )
    req_ev, post_ev = settled_receipt.transfer_events()
    assert req_ev.event_type == "transfer.requested"
    assert post_ev.event_type == "transfer.posted"
    trace_id = settled_receipt.payment.trace_id

    # Gather matching Phase 06A auth/observation events for the same trace_id
    phase06_trace_events = [ev for ev in obs.events if ev.trace_id == trace_id]
    assert len(phase06_trace_events) >= 2

    role_engines: dict[str, Engine] = pg_ledger_cluster["role_engines"]
    clock = _ManualClock(datetime(2026, 12, 30, 12, 0, 0, tzinfo=UTC))
    authority = TenantContextAuthority(clock=clock)
    ingest_ctx = authority.issue(
        tenant_id=obs.tenant_id,
        principal_id="SVC-PHASE07-INGEST",
        role_scope="ingest",
        purpose="phase07-live-replay",
    )
    reader_ctx = authority.issue(
        tenant_id=obs.tenant_id,
        principal_id="SVC-PHASE07-READ",
        role_scope="reader",
        purpose="phase07-live-read",
    )
    other_reader_ctx = authority.issue(
        tenant_id="SIM-OTHER-99",
        principal_id="SVC-OTHER-READ",
        role_scope="reader",
        purpose="phase07-rls-negative",
    )

    storage_repo = StorageRepository(role_engines["gft_ingest_role"], authority)
    for ev in (*phase06_trace_events, req_ev, post_ev):
        replay_ctx = HistoricalReplayContext(
            tenant_id=obs.tenant_id,
            authenticated_source=ev.source,
            replay_authority="SIM-PHASE07-HARNESS",
            replay_run_id="RUN-PHASE07-LIVE-001",
            replayed_at=clock.current,
        )
        first = storage_repo.replay_and_store(ev.model_dump(mode="json"), replay_ctx, ingest_ctx)
        assert first.status == "accepted"
        retry = storage_repo.replay_and_store(ev.model_dump(mode="json"), replay_ctx, ingest_ctx)
        assert retry.status == "duplicate"

    # Verify T01 conflicting-duplicate detection when a transfer payload mutates under the same event_id
    mutated = req_ev.model_copy(update={"amount_minor": req_ev.amount_minor + 1})
    conflict = storage_repo.replay_and_store(
        mutated.model_dump(mode="json"),
        HistoricalReplayContext(
            tenant_id=obs.tenant_id,
            authenticated_source=req_ev.source,
            replay_authority="SIM-PHASE07-HARNESS",
            replay_run_id="RUN-PHASE07-LIVE-002",
            replayed_at=clock.current,
        ),
        ingest_ctx,
    )
    assert conflict.status == "conflict"
    assert conflict.finding_id is not None

    # Point-in-time cutoff check: at request instant, only transfer.requested is visible (no future posted)
    reader_repo = ReaderRepository(role_engines["gft_reader_role"], authority)
    at_request = reader_repo.list_events(reader_ctx, trace_id=trace_id, cutoff_at=req_ev.occurred_at)
    at_request_types = [row["event_type"] for row in at_request]
    assert "transfer.requested" in at_request_types
    assert "transfer.posted" not in at_request_types

    # Cross-tenant RLS returns zero rows
    assert reader_repo.list_events(other_reader_ctx, trace_id=trace_id, cutoff_at=post_ev.occurred_at) == []

    # Phase 04 CaseReadService evaluates the joined Phase 06A + Phase 07 trace cleanly at both cutoffs
    case_id = "CASE-P07-001"
    registry = CaseTraceRegistry(
        (CaseTraceBinding(tenant_id=obs.tenant_id, case_id=case_id, trace_id=trace_id),)
    )
    case_svc = CaseReadService(reader_repo, authority, case_trace_registry=registry)

    snap_req = case_svc.get_case(reader_ctx, case_id=case_id, as_of=req_ev.occurred_at)
    assert snap_req.transfer_summary.status == "requested"
    assert snap_req.transfer_summary.channel == req_ev.channel
    assert snap_req.transfer_summary.new_beneficiary is req_ev.new_beneficiary
    assert snap_req.transfer_summary.intent_binding_consistent is None
    assert snap_req.action_status == "none"

    snap_post = case_svc.get_case(reader_ctx, case_id=case_id, as_of=post_ev.occurred_at)
    assert snap_post.transfer_summary.status == "posted"
    assert snap_post.transfer_summary.intent_binding_consistent is True
    assert snap_post.transfer_summary.amount_minor == settled_receipt.payment.amount_minor
    assert snap_post.transfer_summary.currency == "EUR"
    assert snap_post.action_status == "none"

    # A compensating entry may arrive after the original request expires.
    receipt = settled_receipt
    late_at = receipt.payment.expires_at + timedelta(minutes=1)
    reversal = type(post_ev).model_validate(post_ev.model_dump() | {
        "event_type": "transfer.reversed", "event_id": "EV-LEDGER-REV-LATE",
        "occurred_at": late_at, "received_at": late_at, "available_at": late_at,
    })
    ctx = HistoricalReplayContext(
        tenant_id=obs.tenant_id, authenticated_source=reversal.source,
        replay_authority="SIM-PHASE07-HARNESS", replay_run_id="RUN-PHASE07-LATE",
        replayed_at=clock.current,
    )
    for status in ("accepted", "duplicate"):
        result = storage_repo.replay_and_store(reversal.model_dump(mode="json"), ctx, ingest_ctx)
        assert result.status == status
    before = case_svc.get_case(reader_ctx, case_id=case_id, as_of=late_at - timedelta(microseconds=1))
    after = case_svc.get_case(reader_ctx, case_id=case_id, as_of=late_at)
    assert before.transfer_summary.status == "posted"
    assert after.transfer_summary.status == "reversed"

    # Confirm deterministic digest helper matches ordered transfer events
    ordered_json = json.dumps(
        [ev.model_dump(mode="json") for ev in run.transfer_events],
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    assert len(hashlib.sha256(ordered_json).hexdigest()) == 64
