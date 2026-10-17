"""Record the owner's resolution of the two flagged gold rows.

Phase G2.3.1. Both rows were held at ``needs_second_review`` because a
correction conflicted with the source. The owner has now ruled on
each, and in both cases the ruling matches the retained values, so no
label changes — only the review status, plus an audit entry naming the
decision and its reason.

Writing this as a script rather than editing the files by hand keeps
the decision auditable and repeatable, and lets it assert the expected
starting values instead of trusting them.

    python scripts/resolve_pending_reviews.py --dry-run
    python scripts/resolve_pending_reviews.py --write
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GOLD_V2 = PROJECT_ROOT / "reports" / "phase-g2-3-gold-set-v2.jsonl"
CSV_PATH = PROJECT_ROOT / "reports" / "phase-g2-3-human-review-queue.csv"

RESOLVED_ON = date.today().isoformat()
DECIDED_BY = "project owner (human) — explicit resolution"

# Each entry states the labels the owner ruled on. ``expect`` is
# asserted before anything is written: if the file has drifted, the
# run stops rather than applying a decision to unexpected values.
RESOLUTIONS = {
    "gold_dd925826738fca46": {
        "triple": "rollback -DEPENDS_ON-> restore",
        "expect": {
            "source_support": "supported",
            "modality": "conditional",
            "technical_impact_eligible": "no",
            "strong_impact_eligible": "no",
        },
        "set": {},  # ruling matches the retained values
        "status": "human_confirmed",
        "reason": (
            "Owner ruled: keep source_support=supported, "
            "modality=conditional, technical_impact_eligible=no, "
            "strong_impact_eligible=no. This confirms the withheld "
            "modality correction: the requirement is scoped to "
            "non-reversible steps, so 'conditional' stands and "
            "'asserted' is not applied."),
    },
    "gold_d035bd20bef08db8": {
        "triple": "Redwood Private -DEPENDS_ON-> KMS/HSM",
        "expect": {
            "source_support": "ambiguous",
            "strong_impact_eligible": "no",
        },
        "set": {},
        "status": "human_confirmed",
        "reason": (
            "Owner ruled: retain source_support=ambiguous and "
            "strong_impact_eligible=no, because the source does not "
            "conclusively bind 'we' to Redwood Private. This confirms "
            "the conditional correction's precondition was correctly "
            "judged unmet."),
    },
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    rows = [json.loads(l)
            for l in GOLD_V2.read_text(encoding="utf-8").splitlines()
            if l.strip()]
    by_id = {r["gold_id"]: r for r in rows}

    problems, planned = [], []
    for gold_id, decision in RESOLUTIONS.items():
        row = by_id.get(gold_id)
        if row is None:
            problems.append(f"{gold_id}: not present in gold-v2")
            continue
        for field, value in decision["expect"].items():
            if row[field] != value:
                problems.append(
                    f"{gold_id}: expected {field}={value!r} but found "
                    f"{row[field]!r}; refusing to apply a decision to "
                    "unexpected values")
        planned.append(
            f"{gold_id} ({decision['triple']}): "
            f"{row['review_status']} -> {decision['status']}, "
            f"{len(decision['set'])} label change(s)")

    if problems:
        print("NOT APPLIED:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1

    print("Planned:")
    for line in planned:
        print(f"  {line}")

    if not args.write or args.dry_run:
        print("\n(dry run; pass --write to apply)")
        return 0

    for gold_id, decision in RESOLUTIONS.items():
        row = by_id[gold_id]
        before = {k: row[k] for k in (
            "source_support", "modality", "technical_impact_eligible",
            "strong_impact_eligible")}
        for field, value in decision["set"].items():
            row[field] = value
        row["review_status"] = decision["status"]
        row["human_reviewed"] = True
        row["audit_history"].append({
            "event": "owner_resolution",
            "reviewed_at": RESOLVED_ON,
            "reviewer": DECIDED_BY,
            "labels_before": before,
            "fields_changed": dict(decision["set"]),
            "fields_withheld": [],
            "resolution": decision["reason"],
            "supersedes_status": "needs_second_review",
        })

    with GOLD_V2.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    # Mirror the resolution into the review CSV so the two agree.
    entries = list(csv.DictReader(CSV_PATH.open(encoding="utf-8-sig")))
    fieldnames = list(entries[0].keys())
    for entry in entries:
        decision = RESOLUTIONS.get(entry["gold_id"])
        if not decision:
            continue
        entry["review_status"] = decision["status"]
        entry["reviewer_notes"] = (
            (entry.get("reviewer_notes") or "").strip()
            + f" | OWNER RESOLUTION {RESOLVED_ON}: {decision['reason']}")
    with CSV_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(entries)

    print(f"\nwritten: {GOLD_V2}\nwritten: {CSV_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
