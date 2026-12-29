"""Offline tabletop for fixed synthetic fixtures. No live cases or secrets."""
import argparse
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("intent", "payee", "amount_minor", "currency")


def instant(value):
    if not value.endswith("Z"):
        raise ValueError("This example accepts UTC instants only")
    return datetime.fromisoformat(value[:-1] + "+00:00")


def read_snapshot(name):
    if name not in ("first", "update"):
        raise ValueError("Expected first or update")
    path = ROOT / "examples" / (name + ".json")
    if path.is_symlink() or path.resolve().parent != ROOT / "examples" or path.stat().st_size > 32768:
        raise ValueError("Use the original small local fixtures")
    return json.loads(path.read_text(encoding="utf-8"))


def assess(case):
    if (case["mode"], case["tenant"], case["case_id"], case["policy"]) != (
        "synthetic", "DEMO", "GF-017", "DEMO-PAY@1"
    ):
        raise ValueError("Unsupported exercise")
    cutoff = instant(case["as_of"])
    rows = case["records"]
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate evidence ID")
    for record in rows:
        if not instant(record["occurred_at"]) <= instant(record["received_at"]) <= cutoff:
            raise ValueError("Evidence timing outside snapshot")
    if any(instant(v) > cutoff for v in case["complete_through"].values()):
        raise ValueError("Future watermark")

    def only(kind):
        result = [r for r in rows if r["kind"] == kind]
        if len(result) != 1:
            raise ValueError("Expected one " + kind)
        return result[0]

    request = only("transfer.requested")
    post = only("transfer.posted")
    new_payee = only("beneficiary.new")
    referral = only("case.referred")
    if (request["channel"] != "web" or new_payee["payee"] != request["payee"]
            or not instant(new_payee["occurred_at"]) <= instant(request["occurred_at"])
            <= instant(post["occurred_at"]) <= cutoff
            or not instant("2026-10-01T00:00:00Z") <= instant(post["occurred_at"])
            < instant("2027-01-01T00:00:00Z")):
        raise ValueError("Outside this exercise's scope")
    proofs = [r for r in rows if r["kind"] == "payment.verification"]
    inconsistent = any(post[k] != request[k] for k in FIELDS)
    check = "INSUFFICIENT_EVIDENCE"
    if inconsistent:
        check = "FAIL"
    elif len(proofs) > 1:
        check = "CONFLICT"
    elif proofs:
        proof = proofs[0]
        if (all(proof[k] == request[k] for k in FIELDS)
                and proof["outcome"] == "verified"
                and instant(request["occurred_at"]) <= instant(proof["occurred_at"])
                < instant(post["occurred_at"])):
            check = "PASS"
        else:
            check = "CONFLICT"
    if referral["state"] != "open" or any(r["kind"] == "case.disposition" for r in rows):
        raise ValueError("Only open referrals without a disposition are in this fixture")
    return {
        "mode": "synthetic snapshot only", "case": case["case_id"], "as_of": case["as_of"],
        "complete_through": case["complete_through"], "policy": case["policy"],
        "evidence_ids": [r["id"] for r in rows],
        "C-VERIFY": check, "C-REVIEW": "INSUFFICIENT_EVIDENCE",
        "physical_travel": "unestablished", "fraud": "undetermined",
        "next_owner": "fraud-lead" if check == "PASS" else "payment-operations and fraud-lead",
        "runbook": "RB-TRANSFER@1", "actions_performed": []
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("choice", choices=("first", "update", "compare"))
    name = parser.parse_args().choice
    if name == "compare":
        old, new = (read_snapshot(n) for n in ("first", "update"))
        if new["records"][:len(old["records"])] != old["records"] or instant(new["as_of"]) <= instant(old["as_of"]):
            raise ValueError("Expected an append-only update")
        before, after = assess(old), assess(new)
        output = {"before": before, "after": after,
                  "added": sorted(set(after["evidence_ids"]) - set(before["evidence_ids"]))}
    else:
        snapshot = read_snapshot(name)
        output = {"assessment": assess(snapshot), "observations": snapshot["records"]}
    print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
