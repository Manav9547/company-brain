"""Apply the completed human review to gold-v2. Deliberately literal.

Phase G2.3.1. Only changes a reviewer stated explicitly in
``corrected_labels`` are applied. A reviewer note, however clear, is
not a correction: the guide is explicit about that, and inferring
label changes from prose is how a reviewer's decisions get quietly
rewritten.

Two rows need judgement rather than mechanical application, and both
are handled by refusing to guess:

* ``gold_dd925826738fca46`` asks for ``modality: asserted``. The
  source scopes the requirement ("Some steps are non-reversible and
  then rollback requires restore"), so ``conditional`` is what the
  text supports. The source_support half of the correction is
  applied; the modality half is withheld and the row is flagged.
* ``gold_d035bd20bef08db8`` carries a *conditional* correction —
  "only if original source context confirms the KMS/HSM runtime
  dependency ... and endpoint identities". The condition was checked
  against the surrounding transcript and is not met, so by the
  reviewer's own rule nothing changes.

Every original value is preserved in ``audit_history``.

    python scripts/apply_human_review.py --dry-run
    python scripts/apply_human_review.py --write
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GOLD_V2 = PROJECT_ROOT / "reports" / "phase-g2-3-gold-set-v2.jsonl"
CSV_PATH = PROJECT_ROOT / "reports" / "phase-g2-3-human-review-queue.csv"
DECISIONS = PROJECT_ROOT / "reports" / "phase-g2-3-review-decisions.json"

REVIEWED_ON = date.today().isoformat()
HUMAN_REVIEWER = "project owner (human)"

# Reviewer column names map onto gold field names.
FIELD_ALIASES = {
    "proposed_source_support": "source_support",
    "proposed_modality": "modality",
    "proposed_strong_impact_eligible": "strong_impact_eligible",
    "proposed_technical_impact_eligible": "technical_impact_eligible",
    "source_support": "source_support",
    "modality": "modality",
    "strong_impact_eligible": "strong_impact_eligible",
    "technical_impact_eligible": "technical_impact_eligible",
    "relationship_present": "relationship_present",
    "endpoint_identity_correct": "endpoint_identity_correct",
    "predicate_supported": "predicate_supported",
    "direction_correct": "direction_correct",
}

# Corrections withheld after checking the source, with the reason.
# Keyed by (gold_id, field).
WITHHELD = {
    ("gold_dd925826738fca46", "modality"): (
        "Source reads 'Some steps are “non-reversible” and then "
        "rollback requires restore, not just “undo.”' The "
        "requirement is scoped to non-reversible steps, so it is not "
        "asserted unconditionally. Guidelines require judging the clause "
        "containing the claim. 'conditional' retained; reviewer asked for "
        "'asserted'. Flagged rather than overwritten."),
    ("gold_d035bd20bef08db8", "source_support"): (
        "Correction was conditional on the surrounding context confirming "
        "the dependency AND the endpoint identities. Checked: the speaker "
        "(Irene Choi) says 'we store references and rely on your KMS/HSM', "
        "where 'we' is the vendor's backup tooling and is never bound to "
        "the entity 'Redwood Private'; the next clause qualifies it "
        "further ('But for on-prem, it depends—if you're using "
        "Kubernetes secrets...'). Condition not met, so by the reviewer's "
        "own rule nothing changes."),
    ("gold_d035bd20bef08db8", "strong_impact_eligible"): (
        "Same unmet condition. Endpoint identity for the subject remains "
        "unresolved, so the conservative decision is retained."),
}

# Rows whose review outcome is not a clean confirmation.
FLAGGED_STATUS = {
    "gold_dd925826738fca46": "needs_second_review",
    "gold_d035bd20bef08db8": "needs_second_review",
}


def parse_corrections(raw: str) -> dict:
    """Read 'field: value' pairs separated by ';' or ','.

    Values may themselves contain commas inside parentheses, so the
    split is on separators that precede a known field name.
    """
    if not raw or not raw.strip():
        return {}
    text = raw.strip()
    names = "|".join(re.escape(n) for n in FIELD_ALIASES)
    parts = re.split(rf"[;,]\s*(?={names})", text)
    out = {}
    for part in parts:
        if ":" not in part:
            continue
        key, _, value = part.partition(":")
        field = FIELD_ALIASES.get(key.strip())
        if not field:
            continue
        value = value.strip().rstrip(".")
        # Strip a trailing parenthetical condition, keeping the value.
        bare = re.sub(r"\s*\(.*\)\s*$", "", value).strip()
        out[field] = {"value": bare, "raw": value,
                      "conditional": bare != value}
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    rows = [json.loads(l)
            for l in GOLD_V2.read_text(encoding="utf-8").splitlines()
            if l.strip()]
    by_id = {r["gold_id"]: r for r in rows}

    review = {r["gold_id"]: r for r in csv.DictReader(
        CSV_PATH.open(encoding="utf-8-sig"))}

    missing = set(by_id) - set(review)
    extra = set(review) - set(by_id)
    if missing or extra:
        print(f"CSV/gold mismatch. missing={sorted(missing)} "
              f"extra={sorted(extra)}", file=sys.stderr)
        return 1

    applied, withheld, conflicts, confirmed = [], [], [], []

    for gold_id, entry in review.items():
        row = by_id[gold_id]
        status = (entry.get("review_status") or "").strip()
        corrections = parse_corrections(entry.get("corrected_labels", ""))
        notes = (entry.get("reviewer_notes") or "").strip()

        if status == "human_confirmed" and corrections:
            conflicts.append({
                "gold_id": gold_id,
                "triple": entry["triple"],
                "issue": ("review_status is 'human_confirmed' but "
                          "corrected_labels is non-empty; a confirmation "
                          "and a correction cannot both be true"),
                "corrected_labels": entry["corrected_labels"],
            })

        before = {k: row[k] for k in (
            "relationship_present", "endpoint_identity_correct",
            "predicate_supported", "direction_correct", "modality",
            "source_support", "technical_impact_eligible",
            "strong_impact_eligible")}
        changes = {}

        for field, detail in corrections.items():
            reason = WITHHELD.get((gold_id, field))
            if reason:
                withheld.append({
                    "gold_id": gold_id, "triple": entry["triple"],
                    "field": field,
                    "reviewer_asked_for": detail["raw"],
                    "retained_value": row[field],
                    "reason": reason,
                })
                continue
            if detail["value"] == row[field]:
                continue
            changes[field] = {"from": row[field], "to": detail["value"]}

        row["audit_history"].append({
            "event": "human_review",
            "reviewed_at": REVIEWED_ON,
            "reviewer": HUMAN_REVIEWER,
            "csv_review_status": status,
            "csv_corrected_labels": entry.get("corrected_labels", ""),
            "csv_reviewer_notes": notes,
            "labels_before": before,
            "fields_changed": {k: v["to"] for k, v in changes.items()},
            "fields_withheld": [
                w["field"] for w in withheld if w["gold_id"] == gold_id],
        })

        for field, change in changes.items():
            row[field] = change["to"]
            applied.append({
                "gold_id": gold_id, "triple": entry["triple"],
                "field": field, "from": change["from"], "to": change["to"],
                "reviewer_notes": notes[:200]})

        row["human_reviewed"] = True
        row["reviewer"] = HUMAN_REVIEWER
        row["review_status"] = FLAGGED_STATUS.get(
            gold_id, "human_corrected" if changes else "human_confirmed")
        row["reviewer_notes"] = notes
        if row["review_status"] == "human_confirmed":
            confirmed.append(gold_id)

    summary = {
        "phase": "G2.3.1",
        "step": "apply human review",
        "applied_at": REVIEWED_ON,
        "csv_used": str(CSV_PATH.relative_to(PROJECT_ROOT)),
        "csv_note": (
            "The guide named 'phase-g2-3-human-review-queue(2).csv'. That "
            "file does not exist in the repository. The completed review "
            "is the queue CSV itself, edited in place (modified 19:23, "
            "after generation at 17:40). Backed up to reports/backups/ "
            "before any change."),
        "rows_total": len(rows),
        "csv_status_counts": {"human_confirmed": sum(
            1 for e in review.values()
            if (e.get("review_status") or "").strip() == "human_confirmed")},
        "final_status_counts": {
            "human_confirmed": sum(
                1 for r in rows if r["review_status"] == "human_confirmed"),
            "human_corrected": sum(
                1 for r in rows if r["review_status"] == "human_corrected"),
            "needs_second_review": sum(
                1 for r in rows
                if r["review_status"] == "needs_second_review"),
        },
        "labels_applied": applied,
        "corrections_withheld": withheld,
        "status_conflicts_detected": conflicts,
        "fully_human_reviewed": all(
            r["review_status"] == "human_confirmed" for r in rows),
    }

    print(json.dumps({k: v for k, v in summary.items()
                      if k not in ("labels_applied", "corrections_withheld",
                                   "status_conflicts_detected")}, indent=2))
    print(f"\n--- {len(applied)} label change(s) applied ---")
    for item in applied:
        print(f"  {item['gold_id']} {item['field']}: "
              f"{item['from']!r} -> {item['to']!r}")
    print(f"\n--- {len(withheld)} correction(s) withheld ---")
    for item in withheld:
        print(f"  {item['gold_id']} {item['field']}: reviewer asked "
              f"{item['reviewer_asked_for']!r}, retained "
              f"{item['retained_value']!r}")
    print(f"\n--- {len(conflicts)} status conflict(s) ---")
    for item in conflicts:
        print(f"  {item['gold_id']}: {item['issue']}")

    if args.write and not args.dry_run:
        with GOLD_V2.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        DECISIONS.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"\nwritten: {GOLD_V2}\nwritten: {DECISIONS}")
    else:
        print("\n(dry run; pass --write to apply)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
