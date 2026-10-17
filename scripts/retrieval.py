"""Allowlisted, parameterized retrieval over the benchmark graph.

No caller-supplied Cypher reaches the database. Every query is a named
constant in this module; callers choose a query by name and supply
values as parameters. Relationship types, traversal depth and result
counts are capped here, not by the caller.

Schema this is written against, verified against the live graph:

    (Document)-[:PART_OF]->(Chunk)<-[:MENTIONED_IN]-(:__Entity__)
    (:__Entity__)-[:RELATES]->(:__Entity__)

`PART_OF` runs document-to-chunk. Semantic relation types live in
`RELATES.rel_type`; there is no `:DEPENDS_ON` physical edge type.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app_config import AppConfig, load_config  # noqa: E402
from entity_resolution import normalize_name  # noqa: E402
from evidence import (  # noqa: E402
    DEPENDENCY_PREDICATES,
    Claim,
    SourceCheck,
    EvidenceLevel,
    claim_to_dict,
    classify,
    supports_impact,
    verify_binding,
)

# Hard caps. Not overridable by a caller.
MAX_HOPS = 3
DEFAULT_HOPS = 2
MAX_RESULTS = 100
DEFAULT_RESULTS = 25
MAX_QUERY_LENGTH = 200
# A question is a haystack, not a search needle, so linking takes a
# longer cap than search does.
MAX_LINK_TEXT_LENGTH = 2000

# Semantic types a traversal may follow. RELATED_TO is absent by
# design: a weak link must not extend an impact path.
TRAVERSABLE_REL_TYPES = tuple(sorted(DEPENDENCY_PREDICATES))

# Every semantic type present in the graph, for one-hop context views.
ALL_REL_TYPES = (
    "DEPENDS_ON",
    "PART_OF_SYSTEM",
    "AFFECTS",
    "OWNS",
    "MEMBER_OF",
    "INVOLVES",
    "RELATED_TO",
)

ENTITY_TYPES = (
    "Person", "Team", "Service", "Component",
    "Project", "Customer", "Decision", "Incident", "Unknown",
)


class RetrievalError(RuntimeError):
    """Invalid input, or the graph could not answer."""


class GraphUnavailable(RetrievalError):
    """FalkorDB is unreachable or the graph is missing."""


# -- Named queries. The only Cypher this module will run. --------------

Q_SEARCH_ENTITIES = """
MATCH (e:__Entity__)
WHERE ($type IS NULL OR e.type = $type)
  AND (toLower(e.name) CONTAINS $needle
       OR any(a IN coalesce(e.aliases, []) WHERE toLower(a) CONTAINS $needle))
OPTIONAL MATCH (e)-[:MENTIONED_IN]->(:Chunk)<-[:PART_OF]-(d:Document)
RETURN e.id AS id, e.name AS name, e.type AS type,
       coalesce(e.aliases, []) AS aliases,
       e.description AS description,
       count(DISTINCT d) AS document_count
ORDER BY document_count DESC, name
LIMIT $limit
"""

Q_ENTITY_BY_ID = """
MATCH (e:__Entity__ {id: $id})
OPTIONAL MATCH (e)-[:MENTIONED_IN]->(:Chunk)<-[:PART_OF]-(d:Document)
RETURN e.id AS id, e.name AS name, e.type AS type,
       coalesce(e.aliases, []) AS aliases,
       e.description AS description,
       collect(DISTINCT d.id) AS document_ids
"""

# One hop in both directions. Provenance is collected per relationship
# from the *source* entity's chunks, which is where the fact was read.
# startNode(r) cannot appear as a node in a MATCH pattern in FalkorDB,
# so the endpoints are bound to variables in a WITH first. Provenance
# is read from the source entity's chunks, which is where the fact was
# extracted.
Q_ONE_HOP = """
MATCH (e:__Entity__ {id: $id})-[r:RELATES]-(o:__Entity__)
WHERE r.rel_type IN $rel_types
WITH r,
     CASE WHEN startNode(r) = e THEN e ELSE o END AS src,
     CASE WHEN startNode(r) = e THEN o ELSE e END AS tgt,
     CASE WHEN startNode(r) = e THEN 'outgoing' ELSE 'incoming' END AS direction
OPTIONAL MATCH (src)-[:MENTIONED_IN]->(:Chunk)<-[:PART_OF]-(d:Document)
RETURN src.id AS src_id, src.name AS src_name, src.type AS src_type,
       tgt.id AS tgt_id, tgt.name AS tgt_name, tgt.type AS tgt_type,
       r.rel_type AS rel_type, r.fact AS fact, direction,
       collect(DISTINCT d.id) AS document_ids,
       src.spans AS src_spans, tgt.spans AS tgt_spans
LIMIT $limit
"""

# Bounded traversal. Depth is interpolated as a validated integer
# because Cypher cannot parameterize a path range; the value is checked
# against MAX_HOPS before it ever reaches the string.
# Uses relationships(path) rather than a named variable-length edge
# variable: FalkorDB rejects the latter as a list ("expected List but
# was Edge"). Depth is interpolated as a validated integer because
# Cypher cannot parameterize a path range -- validate_hops() caps it at
# MAX_HOPS before it reaches this string, so no caller value is ever
# formatted in raw.
Q_IMPACT_PATHS = """
MATCH path = (start:__Entity__ {{id: $id}})-[:RELATES*1..{depth}]-(other:__Entity__)
WHERE other.id <> $id
  AND all(r IN relationships(path) WHERE r.rel_type IN $rel_types)
RETURN [n IN nodes(path) | [n.id, n.name, n.type]] AS node_chain,
       [r IN relationships(path) |
           [r.rel_type, r.fact, startNode(r).id, endNode(r).id]] AS rel_chain,
       length(path) AS hops
ORDER BY hops
LIMIT $limit
"""

Q_EVIDENCE_FOR_ENTITY = """
MATCH (e:__Entity__ {id: $id})-[:MENTIONED_IN]->(c:Chunk)<-[:PART_OF]-(d:Document)
RETURN d.id AS document_id, c.id AS chunk_id, c.index AS chunk_index,
       substring(c.text, 0, $snippet) AS snippet
ORDER BY d.id, c.index
LIMIT $limit
"""

Q_CROSS_TYPE_AMBIGUITIES = """
MATCH (e:__Entity__)
WITH e.name AS name, collect(DISTINCT e.type) AS types,
     collect(DISTINCT e.id) AS ids
WHERE size(types) > 1
RETURN name, types, ids
ORDER BY name
"""

Q_CHUNK_TEXTS_FOR_ENTITY = """
MATCH (e:__Entity__ {id: $id})-[:MENTIONED_IN]->(c:Chunk)
RETURN c.id AS chunk_id, c.text AS text
LIMIT $limit
"""

Q_ALL_ENTITY_NAMES = """
MATCH (e:__Entity__)
OPTIONAL MATCH (e)-[:MENTIONED_IN]->(:Chunk)<-[:PART_OF]-(d:Document)
RETURN e.id AS id, e.name AS name, e.type AS type,
       coalesce(e.aliases, []) AS aliases, count(DISTINCT d) AS document_count
"""

Q_DOCUMENTS_FOR_ENTITY = """
MATCH (e:__Entity__ {id: $id})-[:MENTIONED_IN]->(:Chunk)<-[:PART_OF]-(d:Document)
RETURN DISTINCT d.id AS document_id
"""

NAMED_QUERIES = {
    "search_entities": Q_SEARCH_ENTITIES,
    "entity_by_id": Q_ENTITY_BY_ID,
    "one_hop": Q_ONE_HOP,
    "impact_paths": Q_IMPACT_PATHS,
    "evidence_for_entity": Q_EVIDENCE_FOR_ENTITY,
    "documents_for_entity": Q_DOCUMENTS_FOR_ENTITY,
    "all_entity_names": Q_ALL_ENTITY_NAMES,
    "chunk_texts_for_entity": Q_CHUNK_TEXTS_FOR_ENTITY,
    "cross_type_ambiguities": Q_CROSS_TYPE_AMBIGUITIES,
}


# -- Validation --------------------------------------------------------


def validate_query_text(text: str) -> str:
    if not isinstance(text, str) or not text.strip():
        raise RetrievalError("query text must be a non-empty string")
    stripped = text.strip()
    if len(stripped) > MAX_QUERY_LENGTH:
        raise RetrievalError(
            f"query text exceeds {MAX_QUERY_LENGTH} characters"
        )
    return stripped


def validate_hops(hops: int | None) -> int:
    if hops is None:
        return DEFAULT_HOPS
    if not isinstance(hops, int) or isinstance(hops, bool):
        raise RetrievalError("hops must be an integer")
    if hops < 1:
        raise RetrievalError("hops must be at least 1")
    if hops > MAX_HOPS:
        raise RetrievalError(f"hops must not exceed {MAX_HOPS}")
    return hops


def validate_limit(limit: int | None) -> int:
    if limit is None:
        return DEFAULT_RESULTS
    if not isinstance(limit, int) or isinstance(limit, bool):
        raise RetrievalError("limit must be an integer")
    if limit < 1:
        raise RetrievalError("limit must be at least 1")
    if limit > MAX_RESULTS:
        raise RetrievalError(f"limit must not exceed {MAX_RESULTS}")
    return limit


def validate_entity_type(entity_type: str | None) -> str | None:
    if entity_type in (None, ""):
        return None
    if entity_type not in ENTITY_TYPES:
        raise RetrievalError(
            f"unknown entity type {entity_type!r}; "
            f"allowed: {', '.join(ENTITY_TYPES)}"
        )
    return entity_type


def validate_rel_types(rel_types) -> list[str]:
    if not rel_types:
        return list(TRAVERSABLE_REL_TYPES)
    unknown = [r for r in rel_types if r not in ALL_REL_TYPES]
    if unknown:
        raise RetrievalError(
            f"unknown relationship type(s): {unknown}; "
            f"allowed: {', '.join(ALL_REL_TYPES)}"
        )
    return list(rel_types)



def _path_shape(node_chain, rel_chain) -> str:
    """Classify a path's edge directions.

    * ``chain``      - every edge points the same way along the walk,
                       so the path reads as a real dependency chain.
    * ``converging`` - two edges point into a shared node. The
                       endpoints are siblings, not dependants.
    * ``diverging``  - two edges point out of a shared node.
    * ``mixed``      - anything longer that changes direction.

    Only ``chain`` may support an impact claim.
    """
    if len(rel_chain) < 2:
        return "chain"
    order = [n[0] for n in node_chain]
    directions = []
    for position, (_, _, src_id, tgt_id) in enumerate(rel_chain):
        walked_from = order[position]
        directions.append("forward" if src_id == walked_from else "backward")
    if len(set(directions)) == 1:
        return "chain"
    if len(directions) == 2:
        return "converging" if directions == ["forward", "backward"] else "diverging"
    return "mixed"



def _is_grounded(spans) -> bool:
    """True when an entity has at least one span locating it in a chunk."""
    from entity_resolution import EntityRecord

    return EntityRecord(name="x", type="x", spans=spans).grounded


# -- Results -----------------------------------------------------------


@dataclass
class EntityCandidate:
    id: str
    name: str
    type: str
    aliases: list[str] = field(default_factory=list)
    description: str = ""
    document_count: int = 0

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "aliases": self.aliases,
            "description": self.description,
            "document_count": self.document_count,
        }


# -- The retriever -----------------------------------------------------


class GraphRetriever:
    """Read-only access to one named graph via allowlisted queries."""

    def __init__(self, config: AppConfig | None = None, graph_name: str | None = None):
        self.config = config or load_config(require=False)
        self.graph_name = graph_name or self.config.falkordb_benchmark_graph_name
        self._graph = None
        self._doc_meta: dict[str, dict] | None = None

    # -- connection ----------------------------------------------------

    def connect(self):
        if self._graph is not None:
            return self._graph
        try:
            from falkordb import FalkorDB
        except ImportError as exc:  # pragma: no cover
            raise GraphUnavailable(f"falkordb client not installed: {exc}") from exc
        try:
            client = FalkorDB(
                host=self.config.falkordb_host,
                port=self.config.falkordb_port,
                username=self.config.falkordb_username,
                password=self.config.falkordb_password,
            )
            graphs = client.list_graphs()
        except Exception as exc:  # noqa: BLE001
            raise GraphUnavailable(
                f"FalkorDB unreachable at {self.config.falkordb_host}:"
                f"{self.config.falkordb_port} ({type(exc).__name__})"
            ) from exc
        if self.graph_name not in graphs:
            raise GraphUnavailable(f"graph {self.graph_name!r} does not exist")
        self._graph = client.select_graph(self.graph_name)
        return self._graph

    def health(self) -> dict:
        """Reachability and size. Never reports credentials."""
        try:
            graph = self.connect()
        except GraphUnavailable as exc:
            return {
                "graph_reachable": False,
                "graph": self.graph_name,
                "detail": str(exc),
            }
        counts = graph.query(
            "MATCH (e:__Entity__) WITH count(e) AS entities "
            "MATCH (d:Document) WITH entities, count(d) AS documents "
            "MATCH ()-[r:RELATES]->() "
            "RETURN entities, documents, count(r) AS relationships"
        ).result_set[0]
        return {
            "graph_reachable": True,
            "graph": self.graph_name,
            "entities": counts[0],
            "documents": counts[1],
            "relationships": counts[2],
        }

    def _run(self, name: str, params: dict, *, depth: int | None = None):
        """Execute a named query. Unknown names are refused."""
        if name not in NAMED_QUERIES:
            raise RetrievalError(f"no such query {name!r}")
        cypher = NAMED_QUERIES[name]
        if depth is not None:
            cypher = cypher.format(depth=validate_hops(depth))
        return self.connect().query(cypher, params).result_set

    # -- document metadata --------------------------------------------

    def document_metadata(self) -> dict[str, dict]:
        """doc_id -> {source_type, title} from the selection manifest.

        Titles and source types are not stored on Document nodes, so
        they come from the manifest written at selection time. Absent
        entries yield nothing rather than a guess.
        """
        if self._doc_meta is not None:
            return self._doc_meta
        self._doc_meta = {}
        try:
            from benchmark_adapter import MANIFEST_PATH, Manifest

            if MANIFEST_PATH.exists():
                for record in Manifest.read(MANIFEST_PATH).records:
                    self._doc_meta[record["document_id"]] = {
                        "source_type": record.get("source_type"),
                        "title": record.get("title"),
                    }
        except Exception:  # noqa: BLE001 - metadata is optional
            self._doc_meta = {}
        return self._doc_meta

    def _decorate(self, document_ids) -> tuple[tuple, tuple]:
        meta = self.document_metadata()
        source_types, titles = [], []
        for doc_id in document_ids:
            entry = meta.get(doc_id) or {}
            if entry.get("source_type"):
                source_types.append(entry["source_type"])
            if entry.get("title"):
                titles.append(entry["title"])
        return tuple(dict.fromkeys(source_types)), tuple(dict.fromkeys(titles))

    # -- capability 1: entity lookup -----------------------------------

    def search_entities(
        self, text: str, entity_type: str | None = None, limit: int | None = None
    ) -> list[EntityCandidate]:
        needle = normalize_name(validate_query_text(text))
        rows = self._run(
            "search_entities",
            {
                "needle": needle,
                "type": validate_entity_type(entity_type),
                "limit": validate_limit(limit),
            },
        )
        return [
            EntityCandidate(
                id=row[0],
                name=row[1],
                type=row[2],
                aliases=list(row[3] or []),
                description=row[4] or "",
                document_count=row[5],
            )
            for row in rows
        ]

    def get_entity(self, entity_id: str) -> dict | None:
        rows = self._run("entity_by_id", {"id": entity_id})
        if not rows:
            return None
        row = rows[0]
        return {
            "id": row[0],
            "name": row[1],
            "type": row[2],
            "aliases": list(row[3] or []),
            "description": row[4] or "",
            "document_ids": [d for d in (row[5] or []) if d],
        }

    # -- capability 5: ambiguity ---------------------------------------

    def resolve(
        self, text: str, entity_type: str | None = None
    ) -> tuple[EntityCandidate | None, list[EntityCandidate]]:
        """Resolve a name to one entity, or report the ambiguity.

        An exact normalized match on name or alias wins outright. If
        several entities match exactly -- which happens across types,
        as with 'Redwood Inference' -- none is chosen and all are
        returned as candidates.
        """
        candidates = self.search_entities(text, entity_type, limit=MAX_RESULTS)
        if not candidates:
            return None, []
        needle = normalize_name(text)
        exact = [
            c
            for c in candidates
            if normalize_name(c.name) == needle
            or any(normalize_name(a) == needle for a in c.aliases)
        ]
        if len(exact) == 1:
            return exact[0], []
        if len(exact) > 1:
            return None, exact
        if len(candidates) == 1:
            return candidates[0], []
        return None, candidates


    # -- constrained entity linking ------------------------------------

    def link_entities(self, text: str, limit: int = 10) -> list[EntityCandidate]:
        """Entities from the graph whose name occurs in `text`.

        A closed-vocabulary lookup, not text-to-Cypher: the candidate
        set is exactly the entity names already in the graph, and the
        only thing the caller's text does is select among them. No part
        of it reaches a query.

        Names of three characters or fewer are skipped -- "CS" or "SE"
        match almost any sentence by accident. Longer names win, so
        "Redwood API" is preferred over "Redwood".
        """
        if not isinstance(text, str) or not text.strip():
            raise RetrievalError("text must be a non-empty string")
        if len(text) > MAX_LINK_TEXT_LENGTH:
            raise RetrievalError(
                f"text exceeds {MAX_LINK_TEXT_LENGTH} characters"
            )
        haystack = f" {normalize_name(text)} "
        # Scans every entity, not a page of them: the vocabulary is the
        # whole graph, and missing an entity here silently loses recall.
        rows = self._run("all_entity_names", {})
        hits: list[tuple[int, EntityCandidate]] = []
        for row in rows:
            candidate = EntityCandidate(
                id=row[0], name=row[1], type=row[2],
                aliases=list(row[3] or []), description="",
                document_count=row[4],
            )
            for label in [candidate.name, *candidate.aliases]:
                needle = normalize_name(label)
                if len(needle) <= 3:
                    continue
                if f" {needle} " in haystack or haystack.strip().startswith(needle):
                    hits.append((len(needle), candidate))
                    break
        hits.sort(key=lambda pair: (-pair[0], -pair[1].document_count))
        return [candidate for _, candidate in hits[:limit]]


    # -- capability 7: report unresolved ambiguities -------------------

    def ambiguities(self) -> list[dict]:
        """Names that exist under more than one entity type.

        Reported, never resolved. R3 forbids merging across types, and
        nothing in the source says which type is right -- "Redwood
        Inference" is a Service, a Team and a Customer in different
        documents. A human decides, or it stays as it is.
        """
        report = []
        for name, types, ids in self._run("cross_type_ambiguities", {}):
            report.append(
                {
                    "name": name,
                    "types": sorted(types),
                    "entity_ids": sorted(ids),
                    "resolution": "unresolved",
                    "reason": (
                        f"{name!r} appears as {len(types)} entity types "
                        f"({', '.join(sorted(types))}). Merging across types "
                        "is forbidden by R3 and no source evidence selects "
                        "one, so all are preserved."
                    ),
                }
            )
        return report

    # -- capability 2: one-hop relationships ---------------------------

    def one_hop(
        self, entity_id: str, rel_types=None, limit: int | None = None
    ) -> list[Claim]:
        rows = self._run(
            "one_hop",
            {
                "id": entity_id,
                "rel_types": validate_rel_types(rel_types or list(ALL_REL_TYPES)),
                "limit": validate_limit(limit),
            },
        )
        claims = []
        for row in rows:
            doc_ids = tuple(d for d in (row[9] or []) if d)
            source_types, titles = self._decorate(doc_ids)
            claims.append(
                Claim(
                    source_id=row[0], source_name=row[1], source_type=row[2],
                    target_id=row[3], target_name=row[4], target_type=row[5],
                    rel_type=row[6], fact=row[7],
                    document_ids=doc_ids,
                    source_types=source_types,
                    document_titles=titles,
                    source_grounded=_is_grounded(row[10]),
                    target_grounded=_is_grounded(row[11]),
                )
            )
        return claims

    # -- capability 3: bounded traversal -------------------------------

    def impact_paths(
        self,
        entity_id: str,
        hops: int | None = None,
        rel_types=None,
        limit: int | None = None,
    ) -> list[dict]:
        """Paths whose every edge is a dependency-bearing predicate.

        `RELATED_TO` cannot appear, so a weak link can never extend a
        path. Each path carries its claims and the weakest evidence
        level along it, because a chain is only as good as its worst
        link.
        """
        depth = validate_hops(hops)
        allowed = validate_rel_types(rel_types or list(TRAVERSABLE_REL_TYPES))
        disallowed = sorted(set(allowed) - DEPENDENCY_PREDICATES)
        if disallowed:
            raise RetrievalError(
                f"{disallowed} cannot be traversed for impact; "
                f"allowed: {sorted(DEPENDENCY_PREDICATES)}"
            )

        rows = self._run(
            "impact_paths",
            {"id": entity_id, "rel_types": allowed, "limit": validate_limit(limit)},
            depth=depth,
        )

        doc_cache: dict[str, tuple] = {}

        def docs_for(node_id: str) -> tuple:
            if node_id not in doc_cache:
                found = self._run("documents_for_entity", {"id": node_id})
                doc_cache[node_id] = tuple(r[0] for r in found if r[0])
            return doc_cache[node_id]

        paths = []
        for node_chain, rel_chain, hop_count in rows:
            nodes = [
                {"id": n[0], "name": n[1], "type": n[2]} for n in node_chain
            ]
            by_id = {n["id"]: n for n in nodes}
            claims = []
            for rel_type, fact, src_id, tgt_id in rel_chain:
                src = by_id.get(src_id, {"id": src_id, "name": "", "type": ""})
                tgt = by_id.get(tgt_id, {"id": tgt_id, "name": "", "type": ""})
                doc_ids = docs_for(src_id)
                source_types, titles = self._decorate(doc_ids)
                claims.append(
                    Claim(
                        source_id=src["id"], source_name=src["name"],
                        source_type=src["type"],
                        target_id=tgt["id"], target_name=tgt["name"],
                        target_type=tgt["type"],
                        rel_type=rel_type, fact=fact,
                        document_ids=doc_ids,
                        source_types=source_types,
                        document_titles=titles,
                    )
                )
            levels = [classify(c)[0] for c in claims]
            order = list(EvidenceLevel)
            weakest = min(levels, key=order.index) if levels else EvidenceLevel.UNVERIFIABLE
            eligible = all(supports_impact(c)[0] for c in claims)

            # Direction matters. The traversal is undirected, so a
            # two-hop result can be two edges pointing *into* the same
            # middle node -- for example
            #   (Redwood API)-[PART_OF_SYSTEM]->(Redwood Inference)
            #   (Customer Success)-[PART_OF_SYSTEM]->(Redwood Inference)
            # which makes Redwood API and Customer Success siblings
            # under one system, not a dependency chain. Reporting that
            # as impact would be exactly the overclaim this layer
            # exists to prevent.
            shape = _path_shape(node_chain, rel_chain)
            notes: list[str] = []
            if shape != "chain":
                eligible = False
                notes.append(
                    "edges do not form a consistent direction along the path "
                    f"({shape}); the endpoints share a neighbour rather than "
                    "depending on one another"
                )

            paths.append(
                {
                    "hops": hop_count,
                    "entities": nodes,
                    "relationships": [claim_to_dict(c) for c in claims],
                    "evidence_level": weakest.value,
                    "supports_impact_claim": eligible,
                    "path_shape": shape,
                    "notes": notes,
                    "endpoint": nodes[-1] if nodes else None,
                }
            )
        return paths


    # -- capability 6: verify a claim against its cited source ---------

    def chunk_texts_for(self, entity_id: str, limit: int = 20) -> list[str]:
        """Raw text of the chunks an entity is mentioned in."""
        rows = self._run(
            "chunk_texts_for_entity",
            {"id": entity_id, "limit": validate_limit(limit)},
        )
        return [row[1] for row in rows if row[1]]

    def verify_claim(self, claim: Claim) -> SourceCheck:
        """Does the cited text support this exact source/predicate/target?

        Checks the chunks of *both* endpoints, since the relationship
        may have been read from either side. A claim passes only when
        both entity names occur in one sentence somewhere in that text.
        """
        texts = self.chunk_texts_for(claim.source_id)
        texts += [
            t for t in self.chunk_texts_for(claim.target_id) if t not in texts
        ]
        return verify_binding(claim.source_name, claim.target_name, texts)

    # -- capability 4: evidence ----------------------------------------

    def evidence_for(
        self, entity_id: str, limit: int | None = None, snippet: int = 400
    ) -> list[dict]:
        rows = self._run(
            "evidence_for_entity",
            {
                "id": entity_id,
                "limit": validate_limit(limit),
                "snippet": max(50, min(int(snippet), 2000)),
            },
        )
        meta = self.document_metadata()
        return [
            {
                "document_id": row[0],
                "source_type": (meta.get(row[0]) or {}).get("source_type"),
                "title": (meta.get(row[0]) or {}).get("title"),
                "chunk_id": row[1],
                "chunk_index": row[2],
                "snippet": row[3],
            }
            for row in rows
        ]
