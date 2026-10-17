"""Persist evidence occurrences. Writes only to the Phase G2 graph.

This is the narrow custom component Phase G2 concluded is unavoidable.
Two measured facts force it, both verified against graphrag_sdk 1.4.0
by writing to a throwaway graph and reading back:

1. ``GraphStore.upsert_relationships`` MERGEs on (a, type, b) and then
   ``SET r += item.properties``. Writing the same logical relationship
   twice with different quotes left one edge carrying only the second
   quote. Only ``source_chunk_ids`` is special-cased to union.

2. ``GraphStore.upsert_nodes`` adds ``__Entity__`` to every label that
   is not ``Chunk`` or ``Document`` (``_STRUCTURAL_LABELS``). Routing
   evidence through it produced a node labelled
   ``['__Entity__', 'RelationshipEvidence']``, which would corrupt
   every ``:__Entity__`` count and query in the existing retrieval
   layer.

So evidence is written here instead, with named parameterized Cypher
following the same allowlist discipline as ``retrieval.py``. The SDK
still owns documents, chunks, entities and RELATES edges; this module
adds a parallel evidence layer and rewrites none of them.
"""

from __future__ import annotations

import json
from pathlib import Path

from relationship_evidence import EvidenceRecord

G2_GRAPH = "CompanyBrainPhaseG2"

# Guard against ever pointing this writer at real data.
PROTECTED_GRAPHS = frozenset({
    "CompanyBrainBenchmark", "CompanyBrainSmokeTest",
    "CompanyBrainBenchmark__ontology", "CompanyBrainSmokeTest__ontology",
})


class ProtectedGraphError(RuntimeError):
    """Raised on any attempt to write outside the experimental graph."""


# MERGE on evidence_id makes a repeated identical write idempotent.
# The id is derived from chunk, resolved entity ids, predicate and
# quote offsets, so a genuinely different occurrence gets a different
# id and is stored alongside rather than overwriting.
Q_WRITE_EVIDENCE = """
MERGE (e:RelationshipEvidence {evidence_id: $evidence_id})
SET e += $properties
RETURN e.evidence_id AS evidence_id
"""

# Links are created only to nodes that already exist. A missing
# endpoint leaves the evidence stored but unlinked, which read-back
# surfaces as incomplete provenance rather than a silent success.
Q_LINK_SUBJECT = """
MATCH (s:__Entity__ {id: $subject_id})
MATCH (e:RelationshipEvidence {evidence_id: $evidence_id})
MERGE (s)-[:SUBJECT_OF]->(e)
RETURN count(*) AS linked
"""

Q_LINK_OBJECT = """
MATCH (e:RelationshipEvidence {evidence_id: $evidence_id})
MATCH (o:__Entity__ {id: $object_id})
MERGE (e)-[:OBJECT_OF]->(o)
RETURN count(*) AS linked
"""

Q_LINK_CHUNK = """
MATCH (e:RelationshipEvidence {evidence_id: $evidence_id})
MATCH (c:Chunk {id: $chunk_id})
MERGE (e)-[:EVIDENCED_IN]->(c)
RETURN count(*) AS linked
"""

Q_READ_EVIDENCE = """
MATCH (e:RelationshipEvidence {evidence_id: $evidence_id})
RETURN e
"""

Q_EVIDENCE_FOR_PAIR = """
MATCH (s:__Entity__ {id: $subject_id})-[:SUBJECT_OF]->
      (e:RelationshipEvidence)-[:OBJECT_OF]->(o:__Entity__ {id: $object_id})
RETURN e
ORDER BY e.evidence_id
"""

Q_COUNT_EVIDENCE = """
MATCH (e:RelationshipEvidence) RETURN count(e) AS n
"""

Q_ALL_EVIDENCE = """
MATCH (e:RelationshipEvidence) RETURN e ORDER BY e.evidence_id
"""

# Full provenance: evidence that resolves to both endpoints and a chunk
# whose document is known. Anything missing a hop is excluded, so a
# partially written record can never look complete.
Q_COMPLETE_PROVENANCE = """
MATCH (s:__Entity__)-[:SUBJECT_OF]->(e:RelationshipEvidence)-[:OBJECT_OF]->(o:__Entity__)
MATCH (e)-[:EVIDENCED_IN]->(c:Chunk)<-[:PART_OF]-(d:Document)
RETURN e.evidence_id AS evidence_id, s.id AS subject_id, o.id AS object_id,
       c.id AS chunk_id, d.id AS document_id, c.text AS chunk_text,
       e.source_quote AS source_quote, e.verification_status AS verification_status,
       e.strong_impact_eligible AS strong_impact_eligible
ORDER BY e.evidence_id
"""

NAMED_QUERIES = {
    "write_evidence": Q_WRITE_EVIDENCE,
    "link_subject": Q_LINK_SUBJECT,
    "link_object": Q_LINK_OBJECT,
    "link_chunk": Q_LINK_CHUNK,
    "read_evidence": Q_READ_EVIDENCE,
    "evidence_for_pair": Q_EVIDENCE_FOR_PAIR,
    "count_evidence": Q_COUNT_EVIDENCE,
    "all_evidence": Q_ALL_EVIDENCE,
    "complete_provenance": Q_COMPLETE_PROVENANCE,
}

# FalkorDB stores scalars and lists of scalars. Lists are joined rather
# than dropped: the SDK's cleaner discards an empty list entirely, and
# a silently absent property is worse than an empty string.
LIST_PROPERTIES = frozenset({"reasons"})


def to_properties(record: EvidenceRecord) -> dict:
    """Flatten a record for storage, keeping every field readable back."""
    payload = record.to_dict()
    out = {}
    for key, value in payload.items():
        if key in LIST_PROPERTIES:
            out[key] = json.dumps(value)
        elif isinstance(value, (str, int, float, bool)):
            out[key] = value
        elif value is None:
            out[key] = ""
        else:
            out[key] = json.dumps(value)
    return out


class EvidenceStore:
    """Read/write evidence in the experimental graph only."""

    def __init__(self, graph_name: str = G2_GRAPH, config=None):
        if graph_name in PROTECTED_GRAPHS:
            raise ProtectedGraphError(
                f"{graph_name!r} is protected; the evidence store writes "
                "only to the experimental Phase G2 graph"
            )
        self.graph_name = graph_name
        self._config = config
        self._graph = None

    def connect(self):
        if self._graph is None:
            from falkordb import FalkorDB

            from app_config import load_config

            cfg = self._config or load_config()
            db = FalkorDB(host=cfg.falkordb_host, port=cfg.falkordb_port)
            self._graph = db.select_graph(self.graph_name)
        return self._graph

    def _run(self, name: str, params: dict):
        if name not in NAMED_QUERIES:
            raise RuntimeError(f"no such query {name!r}")
        return self.connect().query(NAMED_QUERIES[name], params).result_set

    def write(self, record: EvidenceRecord) -> dict:
        """Store one occurrence and link what can be linked.

        Returns which links were made, so a caller can tell complete
        provenance from partial rather than assuming success.
        """
        self._run("write_evidence", {
            "evidence_id": record.evidence_id,
            "properties": to_properties(record)})

        linked = {}
        for name, params in (
            ("link_subject", {"evidence_id": record.evidence_id,
                              "subject_id": record.subject_entity_id}),
            ("link_object", {"evidence_id": record.evidence_id,
                             "object_id": record.object_entity_id}),
            ("link_chunk", {"evidence_id": record.evidence_id,
                            "chunk_id": record.chunk_id}),
        ):
            rows = self._run(name, params)
            linked[name] = bool(rows and rows[0][0])
        return {"evidence_id": record.evidence_id, "links": linked,
                "fully_linked": all(linked.values())}

    def write_many(self, records) -> list[dict]:
        return [self.write(r) for r in records]

    def read(self, evidence_id: str) -> dict | None:
        rows = self._run("read_evidence", {"evidence_id": evidence_id})
        if not rows:
            return None
        return dict(rows[0][0].properties)

    def evidence_for_pair(self, subject_id: str, object_id: str) -> list[dict]:
        rows = self._run("evidence_for_pair",
                         {"subject_id": subject_id, "object_id": object_id})
        return [dict(r[0].properties) for r in rows]

    def count(self) -> int:
        rows = self._run("count_evidence", {})
        return rows[0][0] if rows else 0

    def all_evidence(self) -> list[dict]:
        return [dict(r[0].properties) for r in self._run("all_evidence", {})]

    def complete_provenance(self) -> list[dict]:
        rows = self._run("complete_provenance", {})
        keys = ("evidence_id", "subject_id", "object_id", "chunk_id",
                "document_id", "chunk_text", "source_quote",
                "verification_status", "strong_impact_eligible")
        return [dict(zip(keys, row)) for row in rows]

    def snapshot(self, path: Path) -> Path:
        """Write a stable snapshot for the reload comparison."""
        payload = sorted(self.all_evidence(),
                         key=lambda r: r.get("evidence_id", ""))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2, sort_keys=True),
                        encoding="utf-8")
        return path

    def reset(self) -> None:
        """Clear the experimental graph only. Never the protected ones."""
        if self.graph_name in PROTECTED_GRAPHS:
            raise ProtectedGraphError("refusing to reset a protected graph")
        self.connect().query("MATCH (n) DETACH DELETE n")
