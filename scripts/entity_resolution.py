"""Evidence-based entity canonicalization and alias rules.

Name similarity alone is never a reason to merge. Every rule here is
anchored to something the source document actually supports.

Motivating case, from the Day 1 smoke graph
-------------------------------------------
Extraction produced six entities for a document describing five:

    Authentication     Service   spans 41-55    -> "Authentication"
    Checkout           Project   spans 32-40    -> "Checkout"
    Checkout Service   Service   spans None     -> nowhere in the text
    DEC-SMOKE-001      Decision  spans 70-83
    Maya Chen          Person    spans 349-358
    Platform team      Team      spans 390-403

Every genuine entity carries character offsets into its chunk, verified
to quote the entity exactly. ``Checkout Service`` carries none, and the
string does not occur in the source at any casing. It is an inference
the model made from the title "Checkout Authentication", not a fact in
the document.

That is the distinction this module is built on. ``Checkout`` and
``Checkout Service`` share a word and must NOT merge. ``Authentication``
and ``Authentication service`` differ by a word and MUST merge. Name
distance gets both wrong; evidence gets both right.

The rules
---------
R1  Groundedness. An entity needs to be located in a chunk, by a
    character span or by a verified mention -- its name found as whole
    words in the text of a chunk it cites. Merely citing a chunk is not
    enough: "Checkout Service" cites the same chunk as every real
    entity below and still does not appear in it. Ungrounded entities
    are quarantined for review -- never merged into a grounded one, in
    either direction, because a merge would launder an unsupported
    claim into a supported entity.

R2  Type-suffix canonicalization. A trailing word that merely repeats
    the entity's own type carries no information: a Service named
    "Authentication service" is the Service "Authentication". The
    suffix is stripped only when it matches that entity's own type.
    "microservice" is listed for Service on the same reasoning, after a
    release note introduced one component as both "the new origin-mapper
    service" and "origin-mapper microservice" 31 characters apart.

R3  Same type required. Entities of different types never merge,
    whatever their names. A Checkout *project* and a Checkout *service*
    are different things.

R4  A merge needs an identical canonical key and groundedness on both
    sides. Nothing merges on similarity.

R5  Non-specific references never merge. A name that is just a common
    noun -- "Team", "the team", "customer", "the service" -- is a
    reference, not an identity. Found by running R1-R4 over 30 benchmark
    documents: it proposed merging a ``Team`` named "Team" (which ran a
    marketplace walkthrough) with one named "The team" (an engineering
    team shipping a perf PR). Both canonicalize to "team", both are
    grounded, both are Teams -- and they are different groups. The
    evidence that makes a merge safe is a *distinguishing* name, so a
    name carrying no distinguishing content disqualifies the merge.

Read-only by default. ``--apply`` is deliberately not implemented here:
rewriting a graph is a separate decision from detecting that it should
be rewritten.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app_config import ConfigError, load_config  # noqa: E402

# Words that merely restate an entity's own type. Keyed by the ontology
# label so a suffix is only ever stripped from its own type: "service"
# comes off a Service, never off a Project.
TYPE_SUFFIX_WORDS: dict[str, tuple[str, ...]] = {
    "Service": ("service", "services", "svc", "microservice", "microservices"),
    "Project": ("project", "projects"),
    "Team": ("team", "teams"),
    "Person": (),
    "Decision": ("decision", "decisions", "adr"),
    "Document": ("document", "documents", "doc", "docs"),
    "System": ("system", "systems"),
    "Component": ("component", "components"),
}

# Leading words that carry no identity.
LEADING_STOPWORDS = ("the", "a", "an")

# Common nouns that name a *kind* of thing rather than a particular one.
# Two entities both called "customer" are not evidence of one customer.
# Every entry is a bare noun; a name containing one of these plus
# anything else ("Support Ops", "Platform team") is still specific.
GENERIC_REFERENCES = frozenset(
    {
        # Category nouns: they name a kind, not a particular one.
        "team", "teams", "service", "services", "customer", "customers",
        "client", "clients", "project", "projects", "component",
        "components", "system", "systems", "user", "users", "person",
        "people", "group", "groups", "org", "organisation", "organization",
        "company", "companies", "vendor", "vendors", "partner", "partners",
        "decision", "decisions", "incident", "incidents", "document",
        "documents",
        # Pronouns and deictic references.
        "it", "they", "we", "us", "this", "that", "these", "those",
        "the above", "the following", "everyone", "someone",
    }
)
# Deliberately NOT listed: "Support", "Platform", "Product",
# "Engineering", "API". Those are ordinary team and service names at
# this company ("Support" appears as a Team across five documents), and
# blocking them would discard real merges. Only words that name a
# category rather than a thing belong above.

_WS = re.compile(r"\s+")
_EDGE_PUNCT = re.compile(r"^[\W_]+|[\W_]+$", re.UNICODE)
# Chunk text has carried literal backslash-n as well as real newlines.
_LITERAL_NEWLINE = re.compile(r"\\n")


def name_occurs_in(name: str, text: str) -> bool:
    """True when ``name`` appears in ``text`` as whole words on one line.

    Two false positives this has to refuse, both found against real
    corpus text rather than imagined:

    *Word boundaries.* A bare substring test grounds an entity called
    "API" on the word "rapid". Hence the boundary assertions -- the
    same fix the predicate cues needed.

    *Line breaks.* Collapsing newlines into spaces grounds the
    hallucinated "Checkout Service" on the smoke document's metadata
    header, where the line "Project: Checkout" is followed by
    "Service: Authentication". Joining those lines manufactures a
    phrase the document never says. So a name must match within one
    line: runs of spaces and tabs inside it stay flexible, a newline
    is a hard boundary.

    The conservative direction is deliberate. Failing to match a name
    wrapped across a line break only quarantines an entity for review,
    which is R1's documented safe state; matching across one would
    launder an unsupported entity into a supported one.
    """
    if not name or not text:
        return False
    needle = _WS.sub(" ", name).strip().casefold()
    if not needle:
        return False
    haystack = _LITERAL_NEWLINE.sub("\n", text).casefold()
    pattern = r"[ \t]+".join(re.escape(part) for part in needle.split(" "))
    return re.search(rf"(?<!\w){pattern}(?!\w)", haystack) is not None


def normalize_name(name: str) -> str:
    """Casefold, strip accents, collapse whitespace, trim edge punctuation.

    Deliberately conservative: it removes only noise that cannot
    distinguish two entities. It does not stem, abbreviate, or reorder.
    """
    if not name:
        return ""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = _WS.sub(" ", text).strip().casefold()
    text = _EDGE_PUNCT.sub("", text)
    for stop in LEADING_STOPWORDS:
        prefix = f"{stop} "
        if text.startswith(prefix):
            text = text[len(prefix) :]
            break
    return text.strip()


def strip_type_suffix(name: str, entity_type: str) -> str:
    """Drop a trailing word that only repeats this entity's own type.

    "Authentication service" as a Service -> "authentication".
    "Checkout Service" as a Service       -> "checkout".
    "Checkout" as a Project               -> "checkout" (unchanged).

    Note the middle case still will not merge with the Project
    "Checkout": R3 blocks it on type, and R1 blocks it on evidence.
    """
    normalized = normalize_name(name)
    suffixes = TYPE_SUFFIX_WORDS.get(entity_type, ())
    for suffix in suffixes:
        tail = f" {suffix}"
        if normalized.endswith(tail):
            stripped = normalized[: -len(tail)].strip()
            # Never strip the whole name away: a Service genuinely
            # called "Service" keeps its name.
            if stripped:
                return stripped
    return normalized


def canonical_key(name: str, entity_type: str) -> tuple[str, str]:
    """The identity two entities must share to be merge candidates."""
    return (strip_type_suffix(name, entity_type), entity_type or "")


@dataclass(frozen=True)
class EntityRecord:
    """One entity as it exists in the graph."""

    name: str
    type: str
    entity_id: str = ""
    spans: object = None
    description: str = ""
    source_chunk_ids: tuple[str, ...] = ()
    verified_mentions: tuple[str, ...] = ()

    @property
    def grounded(self) -> bool:
        """True when the entity is located in a chunk, by either signal.

        Character spans are the stronger signal and stay authoritative.
        A verified mention -- the name found as whole words in the text
        of a chunk the entity itself cites -- is the weaker one, and it
        exists because the evidence extractor records occurrence-level
        evidence instead of spans, leaving every entity it writes
        span-less.

        Citing a chunk is NOT sufficient on its own. The hallucinated
        "Checkout Service" cites the same chunk as every real entity in
        the smoke graph; what separates it is that its name does not
        occur in that chunk's text. R1 quarantines it either way.
        """
        return bool(_span_count(self.spans)) or bool(self.verified_mentions)

    @property
    def specific(self) -> bool:
        """False when the name is a bare common noun (R5).

        Also false when the name is just the entity's own type word,
        which is what ``strip_type_suffix`` leaves behind for a Service
        literally called "Service".
        """
        normalized = normalize_name(self.name)
        if not normalized:
            return False
        # Tested before the type suffix is stripped: "Platform team"
        # is specific even though it canonicalizes to "platform".
        if normalized in GENERIC_REFERENCES:
            return False
        return normalized != (self.type or "").casefold()

    @property
    def key(self) -> tuple[str, str]:
        return canonical_key(self.name, self.type)


def _span_count(spans: object) -> int:
    """Number of character spans recorded, across all chunks.

    FalkorDB returns the property as a JSON string; tolerate both that
    and an already-decoded mapping.
    """
    if not spans:
        return 0
    if isinstance(spans, str):
        try:
            spans = json.loads(spans)
        except (ValueError, TypeError):
            return 0
    if isinstance(spans, dict):
        return sum(len(v or []) for v in spans.values())
    if isinstance(spans, list):
        return len(spans)
    return 0


@dataclass
class MergeGroup:
    """Entities that should become one."""

    key: tuple[str, str]
    members: list[EntityRecord] = field(default_factory=list)

    @property
    def canonical_name(self) -> str:
        """Shortest grounded name wins; ties broken deterministically.

        The shortest form is the one without the redundant type suffix,
        which is what R2 says is the real name.
        """
        return sorted((m.name for m in self.members), key=lambda n: (len(n), n))[0]

    @property
    def reason(self) -> str:
        return (
            f"same canonical key {self.key!r}; "
            f"{len(self.members)} grounded entities of type {self.key[1]}"
        )


def propose_merges(entities: list[EntityRecord]) -> list[MergeGroup]:
    """Merge groups justified by R1-R5. Never similarity-based."""
    buckets: dict[tuple[str, str], list[EntityRecord]] = {}
    for entity in entities:
        if not entity.grounded:
            continue  # R1: ungrounded entities never participate
        if not entity.specific:
            continue  # R5: a common noun is a reference, not an identity
        buckets.setdefault(entity.key, []).append(entity)
    return [
        MergeGroup(key=key, members=members)
        for key, members in sorted(buckets.items())
        if len(members) > 1
    ]


def find_non_specific(entities: list[EntityRecord]) -> list[EntityRecord]:
    """Entities whose name is a bare common noun (R5)."""
    return sorted(
        (e for e in entities if e.grounded and not e.specific),
        key=lambda e: (e.type, e.name),
    )


def find_ungrounded(entities: list[EntityRecord]) -> list[EntityRecord]:
    """Entities with no span -- unsupported by the source text."""
    return sorted(
        (e for e in entities if not e.grounded), key=lambda e: (e.type, e.name)
    )


def explain_non_merge(a: EntityRecord, b: EntityRecord) -> list[str]:
    """Why two entities are not merged. Empty list means they would be."""
    reasons: list[str] = []
    if a.type != b.type:
        reasons.append(
            f"R3 different types ({a.type} vs {b.type}) -- never merged "
            "regardless of name"
        )
    if not a.grounded:
        reasons.append(f"R1 {a.name!r} has no span; not supported by the source")
    if not b.grounded:
        reasons.append(f"R1 {b.name!r} has no span; not supported by the source")
    if not a.specific:
        reasons.append(
            f"R5 {a.name!r} is a non-specific reference, not an identity"
        )
    if not b.specific:
        reasons.append(
            f"R5 {b.name!r} is a non-specific reference, not an identity"
        )
    if not reasons and a.key != b.key:
        reasons.append(
            f"R4 canonical keys differ ({a.key[0]!r} vs {b.key[0]!r})"
        )
    return reasons


# -- Reporting ---------------------------------------------------------


def load_entities_from_graph(graph) -> list[EntityRecord]:
    """Read every entity out of a FalkorDB graph. Read-only."""
    rows = graph.query(
        "MATCH (e:__Entity__) "
        "OPTIONAL MATCH (e)-[:MENTIONED_IN]->(c:Chunk) "
        "RETURN e.name, e.type, e.id, e.spans, e.description, "
        "e.source_chunk_ids, collect([c.id, c.text]) ORDER BY e.name"
    ).result_set
    records = []
    for row in rows:
        name = row[0] or ""
        # A mention counts only where the name is actually in the text.
        verified = tuple(
            cid for cid, text in (row[6] or ())
            if cid and name_occurs_in(name, text or "")
        )
        records.append(
            EntityRecord(
                name=name,
                type=row[1] or "",
                entity_id=row[2] or "",
                spans=row[3],
                description=row[4] or "",
                source_chunk_ids=tuple(row[5] or ()),
                verified_mentions=verified,
            )
        )
    return records


def main() -> int:
    try:
        config = load_config()
    except ConfigError as exc:
        print(f"FAIL - {exc}")
        return 1
    try:
        from falkordb import FalkorDB
    except ImportError as exc:
        print(f"FAIL - falkordb client not installed: {exc}")
        return 1

    try:
        client = FalkorDB(
            host=config.falkordb_host,
            port=config.falkordb_port,
            username=config.falkordb_username,
            password=config.falkordb_password,
        )
        graphs = client.list_graphs()
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL - cannot reach FalkorDB: {type(exc).__name__}: {exc}")
        return 1

    if config.falkordb_graph_name not in graphs:
        print(f"FAIL - graph {config.falkordb_graph_name!r} does not exist")
        return 1

    entities = load_entities_from_graph(
        client.select_graph(config.falkordb_graph_name)
    )

    print("=" * 66)
    print("Entity resolution report (read-only)")
    print("=" * 66)
    print(f"\nGraph     {config.falkordb_graph_name}")
    print(f"Entities  {len(entities)}")

    print("\nCanonical keys")
    print("-" * 66)
    for entity in sorted(entities, key=lambda e: (e.type, e.name)):
        mark = "grounded" if entity.grounded else "UNGROUNDED"
        spans = _span_count(entity.spans)
        print(f"  {entity.name:<22} {entity.type:<10} -> {entity.key[0]:<18} "
              f"{mark} ({spans} span{'s' if spans != 1 else ''})")

    ungrounded = find_ungrounded(entities)
    print("\nR1 - ungrounded entities (quarantine, do not merge)")
    print("-" * 66)
    if not ungrounded:
        print("  none")
    for entity in ungrounded:
        print(f"  {entity.name!r} ({entity.type})")
        print(f"    no span in any chunk; not located in the source text")
        print(f"    desc: {entity.description[:80]}")

    merges = propose_merges(entities)
    print("\nR2/R4 - proposed merges")
    print("-" * 66)
    if not merges:
        print("  none")
    for group in merges:
        names = ", ".join(repr(m.name) for m in group.members)
        print(f"  {names}")
        print(f"    -> canonical {group.canonical_name!r}")
        print(f"    reason: {group.reason}")

    print("\nR3 - cross-type pairs sharing a canonical name (NOT merged)")
    print("-" * 66)
    by_name: dict[str, list[EntityRecord]] = {}
    for entity in entities:
        by_name.setdefault(entity.key[0], []).append(entity)
    found_cross = False
    for canon, group in sorted(by_name.items()):
        types = {e.type for e in group}
        if len(types) > 1:
            found_cross = True
            print(f"  canonical {canon!r} appears as {sorted(types)}")
            for a, b in [(group[i], group[j])
                         for i in range(len(group))
                         for j in range(i + 1, len(group))]:
                for reason in explain_non_merge(a, b):
                    print(f"    {a.name!r} vs {b.name!r}: {reason}")
    if not found_cross:
        print("  none")

    print("\n" + "=" * 66)
    print(f"Summary: {len(entities)} entities, {len(merges)} merge group(s), "
          f"{len(ungrounded)} ungrounded")
    print("This report makes no changes to the graph.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
