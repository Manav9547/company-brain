"""Emit a human review sheet for the gold set. Read-only.

Phase G2.3.1, step B3. The guide requires a person to review every
gold row against the original source. Nothing here reviews anything:
it renders the rows, their proposed labels and the surrounding source
context so a reviewer can confirm or correct each one quickly, and
produces a CSV they can edit.

Rows are ordered by how much turns on them: eligibility disagreements
first, then rows the validator admits, then the rest.

    python scripts/make_review_queue.py
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CACHE = PROJECT_ROOT / "data" / "benchmark" / "cache" / "documents"
GOLD = PROJECT_ROOT / "reports" / "phase-g2-3-gold-set-v2.jsonl"
EVAL = PROJECT_ROOT / "reports" / "phase-g2-3-aligned-evaluation.json"
OUT_MD = PROJECT_ROOT / "reports" / "phase-g2-3-human-review-queue.md"
OUT_CSV = PROJECT_ROOT / "reports" / "phase-g2-3-human-review-queue.csv"

CONTEXT_CHARS = 260


def load_corpus():
    out = {}
    for path in sorted(CACHE.glob("*/*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        out[payload["doc_id"]] = payload
    return out


def context_for(document, start, end) -> str:
    text = document["content"]
    left = max(0, start - CONTEXT_CHARS)
    right = min(len(text), end + CONTEXT_CHARS)
    prefix = "…" if left > 0 else ""
    suffix = "…" if right < len(text) else ""
    return (prefix + text[left:start] + " 《" + text[start:end] + "》 "
            + text[end:right] + suffix).replace("\\n", " ").replace("\n", " ")


def priority(row, outcomes) -> tuple:
    outcome = outcomes.get(row["gold_id"], "")
    rank = {"false_positive": 0, "false_negative": 1}.get(outcome, 2)
    return (rank, row["origin"], row["gold_id"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    if not GOLD.exists():
        print(f"missing {GOLD}", file=sys.stderr)
        return 2
    rows = [json.loads(l) for l in GOLD.read_text(encoding="utf-8").splitlines()
            if l.strip()]
    corpus = load_corpus()

    outcomes, validator = {}, {}
    if EVAL.exists():
        payload = json.loads(EVAL.read_text(encoding="utf-8"))
        for scored in payload["rows"]:
            outcomes[scored["gold_id"]] = scored["eligibility_outcome"]
            validator[scored["gold_id"]] = scored["validator"]

    rows.sort(key=lambda r: priority(r, outcomes))

    lines = [
        "# Phase G2.3.1 — human review queue",
        "",
        f"**{len(rows)} rows awaiting review.** None has been reviewed yet.",
        "",
        "For each row: read the context, check the proposed labels against",
        "[`docs/phase-g2-gold-set-guidelines.md`](../docs/phase-g2-gold-set-guidelines.md),",
        "then record one of `human_confirmed`, `human_corrected` or",
        "`needs_second_review` in the CSV beside this file. Correcting a row",
        "means editing `reports/phase-g2-3-gold-set-v2.jsonl`, setting",
        "`review_status`, and appending the previous labels to",
        "`audit_history` — never overwriting them.",
        "",
        "The span is marked 《like this》 inside its surrounding text.",
        "Rows where the validator and the proposed label disagree come",
        "first: those are the ones that change conclusions.",
        "",
        "---",
        "",
    ]

    for index, row in enumerate(rows, start=1):
        document = corpus.get(row["document_id"])
        outcome = outcomes.get(row["gold_id"], "not scored")
        verdict = validator.get(row["gold_id"], {})
        flag = {"false_positive": " ⚠ VALIDATOR ADMITS, LABEL SAYS NO",
                "false_negative": " ⚠ VALIDATOR REFUSES, LABEL SAYS YES"}.get(
                    outcome, "")

        lines += [
            f"## {index}. `{row['gold_id']}`{flag}",
            "",
            f"**{row['subject']} —{row['predicate']}→ {row['object']}**",
            "",
            f"- origin: `{row['origin']}` · category: `{row['category']}`",
            f"- document: {row['document_title']} "
            f"(`{row['source_type']}`, chars {row['char_start']}–{row['char_end']})",
            "",
            "**Source context**",
            "",
            f"> {context_for(document, row['char_start'], row['char_end'])}"
            if document else "> (document not found)",
            "",
            "**Proposed labels**",
            "",
            "| dimension | proposed |",
            "|---|---|",
            f"| relationship_present | {row['relationship_present']} |",
            f"| endpoint_identity_correct | {row['endpoint_identity_correct']} |",
            f"| predicate_supported | {row['predicate_supported']} |",
            f"| direction_correct | {row['direction_correct']} |",
            f"| modality | {row['modality']} |",
            f"| source_support | {row['source_support']} |",
            f"| technical_impact_eligible | {row['technical_impact_eligible']} |",
            f"| **strong_impact_eligible** | **{row['strong_impact_eligible']}** |",
            "",
            f"*Rationale:* {row['notes']}",
            "",
        ]
        if verdict:
            lines += [
                f"*Validator (for comparison only, not a label):* "
                f"`{verdict.get('verification_status')}`, "
                f"eligible=`{verdict.get('strong_impact_eligible')}`, "
                f"predicate=`{verdict.get('predicate_support_status')}`, "
                f"direction=`{verdict.get('direction_status')}`",
                "",
            ]
        lines += ["- [ ] confirmed  - [ ] corrected  - [ ] needs second review",
                  "", "---", ""]

    text = "\n".join(lines)
    print(f"{len(rows)} rows rendered; "
          f"{sum(1 for r in rows if outcomes.get(r['gold_id']) in ('false_positive', 'false_negative'))} "
          f"flagged as disagreements")

    if not args.write:
        print("(dry run; pass --write)")
        return 0

    OUT_MD.write_text(text, encoding="utf-8")
    with OUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "gold_id", "triple", "origin", "category",
            "proposed_strong_impact_eligible", "proposed_source_support",
            "proposed_modality", "validator_eligible", "disagreement",
            "review_status", "corrected_labels", "reviewer_notes"])
        for row in rows:
            writer.writerow([
                row["gold_id"],
                f"{row['subject']} -{row['predicate']}-> {row['object']}",
                row["origin"], row["category"],
                row["strong_impact_eligible"], row["source_support"],
                row["modality"],
                validator.get(row["gold_id"], {}).get(
                    "strong_impact_eligible", ""),
                outcomes.get(row["gold_id"], ""),
                "", "", ""])
    print(f"written: {OUT_MD}\nwritten: {OUT_CSV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
