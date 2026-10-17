"""Backfill entity types on migrated gold rows. Evidence-based, conservative.

Phase G2.3.1, Phase D workstream 2. The 17 rows migrated from gold-v1
carry no entity types, because v1 had no type fields. Under any type
gate they fail closed — safe, but it leaves the gate untested against
half the set.

Rules, in order of importance:

1. A type is assigned only when the row's own source span, or a type
   vocabulary declared in this repository, supports it. No type is
   invented to make a gate decision come out a particular way.
2. A name that is cross-type ambiguous in this corpus stays unresolved.
   ``Redwood Inference`` appears as company, team and service; guessing
   one would destroy the ambiguity the gold set exists to record.
3. Anything that is not an entity at all — a pronoun, a nominalised
   activity, a checklist phrase — stays unresolved rather than being
   forced into the nearest label.
4. Unresolved means ``None``, which every gate variant fails closed on.

Graph cross-check was **not available**: FalkorDB was unreachable when
this ran, so no assignment is corroborated against the ingested
entities. Every assignment below rests on source text plus the
declared vocabularies, and is recorded as such.

    python scripts/backfill_entity_types.py --dry-run
    python scripts/backfill_entity_types.py --write
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from evidence_extraction_strategy import ENTITY_TYPES  # noqa: E402

GOLD_V2 = PROJECT_ROOT / "reports" / "phase-g2-3-gold-set-v2.jsonl"
OUT = PROJECT_ROOT / "reports" / "phase-g2-3-type-backfill.json"

BACKFILLED_ON = date.today().isoformat()

# Names this corpus uses for more than one kind of thing. Established
# in Phase F (the Redwood Inference Team/Service/Customer split) and
# carried through every later phase. These stay unresolved.
CROSS_TYPE_AMBIGUOUS = {
    "Redwood Inference", "Redwood", "Dedicated", "Hosted", "Private",
}

# name -> (assigned type or None, evidence)
ASSIGNMENTS: dict[str, tuple[str | None, str]] = {
    # --- organisational actors, plain from the source ---------------
    "Support": ("Team",
                "Named throughout the confluence runbooks as an owning "
                "function: 'Support owns keeping the customer looped in', "
                "'Support's responsibility is to provide an accurate "
                "timeline'. Team is declared in both the benchmark "
                "ontology and the extractor vocabulary."),
    "Engineering": ("Team",
                    "'incident response proceeds through Engineering/SRE' "
                    "— an escalation destination, i.e. an organisational "
                    "group."),
    "Private Deployments": ("Team",
                            "'Page immediately to Private Deployments/"
                            "Platform on-call', and 'route to Private "
                            "Deployments engineering' — an on-call team."),
    "GCP Marketplace team": ("Team",
                             "The span names it 'the GCP Marketplace "
                             "team' explicitly."),
    "Northpeak Analytics": ("Customer",
                            "'Northpeak Analytics wants to purchase "
                            "Redwood Inference through AWS Marketplace' — "
                            "the buying organisation, i.e. a customer "
                            "account."),

    # --- platforms and components -----------------------------------
    "AWS Marketplace": ("Platform",
                        "A procurement marketplace. 'Platform' is the "
                        "extractor's declared label for marketplaces "
                        "(_TYPE_SYNONYMS maps 'marketplace' -> Platform)."),
    "Private control-plane components": (
        "Component",
        "'the events are emitted by the Private control-plane "
        "components running in your cluster' — deployed software parts, "
        "and the span calls them components."),
    "events": ("Data",
               "Emitted records consumed downstream: 'events are emitted "
               "... and they can be forwarded out to your SIEM'."),
    "customer data": ("Data", "A data category, named as such."),

    # --- records ------------------------------------------------------
    "Support SLAs": ("Record",
                     "'This page defines Redwood Inference Support SLAs "
                     "by customer tier' — a documented policy."),
    "security questionnaire": ("Record",
                               "A document exchanged during procurement."),

    # --- cross-type ambiguous: deliberately unresolved ---------------
    "Redwood Inference": (None,
                          "Cross-type ambiguous in this corpus: appears "
                          "as the vendor company, a Team and a Service. "
                          "Phase F recorded three nodes for this name. "
                          "Resolving it here would erase the ambiguity "
                          "the gold set exists to record."),
    "Redwood": (None, "Same ambiguity as 'Redwood Inference', used as a "
                      "short form for the company and for the product."),
    "Dedicated": (None,
                  "Appears as a deployment tier and, in the benchmark "
                  "graph, as both Service and Component. Phase F left "
                  "this unresolved and nothing since has settled it."),
    "Enterprise": (None,
                   "Used as a customer tier in a slash-joined list "
                   "('Enterprise/Dedicated/Private'). Whether it names a "
                   "product tier or a customer segment is not settled by "
                   "the span."),

    # --- not entities: no type can be correct ------------------------
    "Credits decisions": (None,
                          "A nominalised activity ('decisions about "
                          "credits'), not a named thing in the system. "
                          "Forcing 'Process' would imply a technical "
                          "step; this is a commercial judgement."),
    "contract terms": (None,
                       "Contractual content, not a system entity. No "
                       "declared label fits without overstating it."),
    "mitigation": (None, "A generic noun in a conditional clause, not a "
                         "named entity."),
    "config change": (None, "A category of action, not a named entity."),
    "Broad impact": (None, "A checklist criterion heading."),
    "public comms": (None, "An activity named inside a criterion."),
    "incident response": (None,
                          "An activity. Could be argued as Process, but "
                          "the span uses it as a general practice rather "
                          "than a defined procedure."),
    "customer communication": (None,
                               "A paraphrase of 'keeping the customer "
                               "looped in'; not a span entity at all."),
    "log event signing": (None,
                          "A capability discussed as absent ('We do not "
                          "cryptographically sign every log event "
                          "today'). Naming a type for something stated "
                          "not to exist would be misleading."),
    "marketplace subscription": (None,
                                 "A step in an arrow diagram; whether it "
                                 "names a record or a stage is unsettled."),
    "entitlement": (None, "Same arrow diagram; same objection."),
    "product surface": (None, "A form field label."),
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    rows = [json.loads(l)
            for l in GOLD_V2.read_text(encoding="utf-8").splitlines()
            if l.strip()]

    bad = [t for t, _ in ASSIGNMENTS.values()
           if t is not None and t not in ENTITY_TYPES]
    if bad:
        print(f"assignments use undeclared types: {bad}", file=sys.stderr)
        return 1

    decisions, changed_rows = [], 0
    for row in rows:
        changes = {}
        for side in ("subject", "object"):
            field = f"{side}_type"
            if row.get(field):
                continue
            name = row[side]
            if name not in ASSIGNMENTS:
                decisions.append({
                    "gold_id": row["gold_id"], "side": side, "name": name,
                    "assigned": None,
                    "evidence": "no assignment recorded for this name",
                    "resolved": False})
                continue
            assigned, evidence = ASSIGNMENTS[name]
            decisions.append({
                "gold_id": row["gold_id"], "side": side, "name": name,
                "assigned": assigned, "evidence": evidence,
                "cross_type_ambiguous": name in CROSS_TYPE_AMBIGUOUS,
                "resolved": assigned is not None})
            if assigned is not None:
                changes[field] = assigned

        if changes:
            changed_rows += 1
            row["audit_history"].append({
                "event": "type_backfill",
                "reviewed_at": BACKFILLED_ON,
                "reviewer": "AI-assigned from source text and declared "
                            "vocabularies; NOT human confirmed; graph "
                            "cross-check unavailable (FalkorDB down)",
                "labels_before": {f: None for f in changes},
                "fields_changed": dict(changes),
                "fields_withheld": [],
            })
            for field, value in changes.items():
                row[field] = value

    resolved = sum(1 for d in decisions if d["resolved"])
    summary = {
        "phase": "G2.3.1",
        "step": "Phase D workstream 2 - entity type backfill",
        "applied_at": BACKFILLED_ON,
        "provenance": (
            "Types were assigned from each row's own source span and the "
            "type vocabularies declared in this repository "
            "(evidence_extraction_strategy.ENTITY_TYPES and the benchmark "
            "ontology). They are AI-assigned and NOT human confirmed."),
        "graph_cross_check": (
            "UNAVAILABLE. FalkorDB was unreachable when this ran, so no "
            "assignment is corroborated against ingested entity types. "
            "This is the weakest part of the backfill and should be "
            "re-checked when the database is back."),
        "endpoint_slots_considered": len(decisions),
        "endpoint_slots_resolved": resolved,
        "endpoint_slots_left_unresolved": len(decisions) - resolved,
        "rows_changed": changed_rows,
        "policy": [
            "Cross-type ambiguous names stay unresolved.",
            "Non-entities stay unresolved rather than being forced into "
            "the nearest label.",
            "Unresolved means None, which every gate variant fails "
            "closed on.",
        ],
        "decisions": decisions,
    }

    print(json.dumps({k: v for k, v in summary.items() if k != "decisions"},
                     indent=2))
    print(f"\n--- resolved ({resolved}) ---")
    for item in decisions:
        if item["resolved"]:
            print(f"  {item['name']:34s} -> {item['assigned']}")
    print(f"\n--- left unresolved ({len(decisions) - resolved}) ---")
    for item in decisions:
        if not item["resolved"]:
            print(f"  {item['name']:34s} -> None"
                  f"{'  (cross-type ambiguous)' if item.get('cross_type_ambiguous') else ''}")

    if args.write and not args.dry_run:
        with GOLD_V2.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"\nwritten: {GOLD_V2}\nwritten: {OUT}")
    else:
        print("\n(dry run; pass --write to apply)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
