# Evidence policy

How the retrieval layer decides what a graph edge is allowed to claim.
Implemented in [`scripts/evidence.py`](../scripts/evidence.py) and enforced
by [`scripts/retrieval.py`](../scripts/retrieval.py).

## The problem this exists to prevent

A graph path is a lead to investigate, not proof that a change will break
something. Two measured facts from this project make that concrete:

1. **A plausible sentence can accompany a wrong binding.** The Day 2 audit
   checked three relationships against their source documents. Two were
   correct. The third — `(Oncall SRE) -[OWNS]-> (Redwood API)` — carried
   the supporting sentence *"Live monitoring dashboard (owner: Oncall
   SRE)"*. The predicate is right and the object is wrong: Oncall SRE owns
   the dashboard, not the API. So **a non-empty `fact` is not evidence that
   the fact supports the stated triple.**

2. **`RELATED_TO` never carries dependency language.** All 85 `RELATED_TO`
   edges in `CompanyBrainBenchmark` were read and matched against
   dependency vocabulary (`depends on`, `requires`, `relies on`, `needed
   by`, `prerequisite`, `breaks if`, `blocked by`, …). **Zero matched.**
   What they contain instead:

   | Pattern | Example |
   | --- | --- |
   | Collaboration | "Finance Ops and CSM work together to review token consumption" |
   | Someone speaking | "Diane Cho inquires about the feasibility of the demo" |
   | Co-occurrence | "Console and billing can be part of a ticket that spans multiple systems" |
   | Contact channel | "Priya Patel can be reached on Slack via the handle @priya.cs" |

   None of these says anything breaks.

## Evidence levels

| Level | Meaning | May support an impact claim? |
| --- | --- | --- |
| `source_supported` | Has a fact and provenance, **and** a reviewer or test has confirmed the source, predicate and target against the document | Yes |
| `extracted_not_verified` | Has a fact and provenance under a specific predicate, but the binding has not been checked | Yes, labelled as unverified |
| `weak_contextual` | Generic predicate (`RELATED_TO`), or a fact that describes collaboration, speech or co-occurrence | **No** |
| `unverifiable` | No fact, or no reachable source document | **No** |

Assignment order, from `classify()`:

1. No `fact` → `unverifiable`. Nothing to check.
2. No reachable `Document` → `unverifiable`. An uncitable claim cannot be
   audited, whatever it says.
3. `rel_type` is `RELATED_TO`, empty or missing → `weak_contextual`.
4. `rel_type` is specific but the fact reads as collaboration, speech or
   co-occurrence → `weak_contextual`.
5. Reviewer-confirmed → `source_supported`.
6. Otherwise → `extracted_not_verified`.

`source_supported` is never assigned automatically. It requires
`verified=True`, which only a human review or a test sets. Nothing in the
graph earns it on its own.

## Which predicates can carry impact

```python
DEPENDENCY_PREDICATES = {"DEPENDS_ON", "PART_OF_SYSTEM", "AFFECTS"}
```

- `DEPENDS_ON` — A needs B; changing B can break A.
- `PART_OF_SYSTEM` — A is a constituent of B; a change to B can reach A.
- `AFFECTS` — A changes B, stated directly in the source.

Excluded, deliberately:

- `OWNS`, `MEMBER_OF` — who is responsible, or who belongs where. Useful for
  routing a question to a person; says nothing about what breaks.
- `INVOLVES` — who or what was present. Context, not causation.
- `RELATED_TO` — generic by construction, and measured above to contain no
  dependency language at all.

An impact result requires **both** an eligible predicate **and** an evidence
level of at least `extracted_not_verified`. Either one alone is insufficient.

## `RELATED_TO` policy

- **Not deleted.** 85 edges, 46% of all semantic relationships, carry real
  contextual information. They remain queryable and are returned under
  `weak_contextual`, clearly marked.
- **Never a dependency on its own.** A `RELATED_TO` edge cannot appear in an
  impact result and cannot extend an impact traversal.
- **Not bulk-converted.** No edge is rewritten to a specific predicate by
  guesswork. Where a fact *does* use dependency language, the claim's
  reasons say so and invite a reviewer to reclassify it — the graph is not
  changed automatically.
- **Weakness is explained, not just flagged.** `describe_weakness()` returns
  the reason a fact fails ("describes collaboration, not dependency"), so a
  reader can judge the call rather than trust a label.

## Citation requirements

Every returned claim carries:

- source and target entity — stable `id`, `name`, `type`
- `rel_type` (semantic) and `physical_type` (always `RELATES` here)
- the supporting `fact` string
- `document_ids`, `source_types` and document titles where available
- `evidence_level` and the `evidence_reasons` behind it

A claim with no reachable document is returned as `unverifiable` and
excluded from impact results. It is never silently dropped — a caller can
see that something was found but could not be cited.

**Never fabricated.** The EnterpriseRAG-Bench corpus publishes only
`doc_id`, `source_type`, `title` and `content`. There are no timestamps,
URLs, authors or permissions in the data, so the API never emits them. A
missing field is absent or `null`, never invented.

## Language rules for any text built from these claims

- Say "may be affected" or "is a candidate for review", never "will break".
- State the evidence level alongside the claim.
- When evidence is insufficient, say so and return no impact rather than a
  speculative one.
- Never present a `weak_contextual` link as a dependency, in any phrasing.

## Known limitations

- The schema has no confidence score. `extracted_not_verified` covers
  everything from a near-certain extraction to a mis-bound one; only review
  separates them.
- `verified=True` is set per reviewed claim. Only the edges audited in the
  Day 3 evaluation carry it; the rest stay unverified even when correct.
- Weakness detection is lexical. A fact phrased unusually may be classified
  as weak when it is strong, or the reverse. It is a describer to help a
  reader, not a substitute for reading the source.
