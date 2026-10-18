import { describe, expect, it } from "vitest";
import { buildGraph, radialLayout, typeClass } from "./EntityGraph";
import { edgeKey } from "./ImpactGraph";
import { evidenceFor, findRelationship } from "./InvestigationPanels";
import type {
  EdgeEvidence,
  GraphLink,
  ImpactPath,
  Relationship,
} from "../types";

/**
 * A graph link, which is what buildGraph consumes.
 *
 * `predicateVerified` defaults to null here on purpose: that is what
 * the context endpoint supplies, and the three-valued field is the
 * thing most likely to be flattened back to a boolean by accident.
 */
function link(
  source: string,
  relType: string,
  target: string,
  predicateVerified: boolean | null = null,
): GraphLink {
  return {
    source: { id: `${source}__id`, name: source, type: "Service" },
    target: { id: `${target}__id`, name: target, type: "Data" },
    relType,
    predicateVerified,
  };
}

/**
 * Mapping from API response to what the graph draws.
 *
 * These are the joins where a quiet mistake becomes a false claim:
 * collapsing a direction, dropping a node, or attaching one edge's
 * quote to another.
 */

function rel(
  source: string,
  relType: string,
  target: string,
  extra: Partial<Relationship> = {},
): Relationship {
  return {
    source: { id: `${source}__id`, name: source, type: "Service" },
    target: { id: `${target}__id`, name: target, type: "Data" },
    rel_type: relType,
    verification_status: "extracted_not_verified",
    relationship_evidence: true,
    supports_impact_claim: true,
    evidence_id: null,
    evidence_passage: null,
    evidence_document_title: null,
    evidence_chunk_id: null,
    predicate_verified: true,
    predicate_status: null,
    predicate_reason: "",
    ...extra,
  };
}

describe("buildGraph", () => {
  it("derives one node per distinct entity", () => {
    const { nodes } = buildGraph(
      [link("A", "DEPENDS_ON", "B"), link("A", "AFFECTS", "C")],
      null,
    );
    expect(nodes.map((n) => n.name).sort()).toEqual(["A", "B", "C"]);
  });

  it("marks the focus node and only that node", () => {
    const { nodes } = buildGraph([link("A", "DEPENDS_ON", "B")], "A__id");
    expect(nodes.filter((n) => n.focus).map((n) => n.name)).toEqual(["A"]);
  });

  it("keeps direction: A->B and B->A are different edges", () => {
    const { edges } = buildGraph(
      [link("A", "CALLS", "B"), link("B", "CALLS", "A")],
      null,
    );
    expect(edges).toHaveLength(2);
    expect(new Set(edges.map((e) => e.key)).size).toBe(2);
  });

  it("deduplicates an identical edge returned twice", () => {
    const { edges } = buildGraph(
      [link("A", "DEPENDS_ON", "B"), link("A", "DEPENDS_ON", "B")],
      null,
    );
    expect(edges).toHaveLength(1);
  });

  it("keeps two predicates between the same pair apart", () => {
    const { edges } = buildGraph(
      [link("A", "DEPENDS_ON", "B"), link("A", "AFFECTS", "B")],
      null,
    );
    expect(edges.map((e) => e.relType).sort()).toEqual([
      "AFFECTS",
      "DEPENDS_ON",
    ]);
  });

  it("carries the real entity type through, and null when absent", () => {
    const edge = link("A", "DEPENDS_ON", "B");
    edge.target.type = null;
    const { nodes } = buildGraph([edge], null);
    expect(nodes.find((n) => n.name === "A")?.type).toBe("Service");
    expect(nodes.find((n) => n.name === "B")?.type).toBeNull();
  });

  it("returns nothing for no relationships", () => {
    expect(buildGraph([], null)).toEqual({ nodes: [], edges: [] });
  });
});

describe("radialLayout", () => {
  it("puts the focus at the centre", () => {
    const { nodes } = buildGraph([link("A", "DEPENDS_ON", "B")], "A__id");
    const positions = radialLayout(nodes, 1000, 600);
    expect(positions.get("A__id")).toEqual({ x: 500, y: 300 });
  });

  it("places every node exactly once", () => {
    const { nodes } = buildGraph(
      [link("A", "DEPENDS_ON", "B"), link("A", "AFFECTS", "C")],
      "A__id",
    );
    const positions = radialLayout(nodes, 1000, 600);
    expect(positions.size).toBe(nodes.length);
    for (const node of nodes) {
      const point = positions.get(node.id)!;
      expect(Number.isFinite(point.x)).toBe(true);
      expect(Number.isFinite(point.y)).toBe(true);
    }
  });

  it("does not stack neighbours on one another", () => {
    const { nodes } = buildGraph(
      [
        link("A", "DEPENDS_ON", "B"),
        link("A", "DEPENDS_ON", "C"),
        link("A", "DEPENDS_ON", "D"),
      ],
      "A__id",
    );
    const positions = radialLayout(nodes, 1000, 600);
    const keys = new Set(
      [...positions.values()].map((p) => `${Math.round(p.x)},${Math.round(p.y)}`),
    );
    expect(keys.size).toBe(nodes.length);
  });
});

describe("typeClass", () => {
  it.each([
    ["Service", "t-service"],
    ["Component", "t-service"],
    ["Pipeline", "t-pipeline"],
    ["Data", "t-data"],
    ["Team", "t-people"],
    ["Decision", "t-record"],
  ])("maps %s", (type, expected) => {
    expect(typeClass(type)).toBe(expected);
  });

  it("falls back for an unrecognised or missing type", () => {
    expect(typeClass(null)).toBe("t-unknown");
    expect(typeClass("Sasquatch")).toBe("t-unknown");
  });
});

describe("evidence joins by id, never by position", () => {
  const pool: EdgeEvidence[] = [
    {
      evidence_id: "ev_bbbb",
      edge: "B",
      passage: "the second passage",
      chunk_id: "c2",
      document_ids: [],
      document_titles: [],
      source_types: [],
    },
    {
      evidence_id: "ev_aaaa",
      edge: "A",
      passage: "the first passage",
      chunk_id: "c1",
      document_ids: [],
      document_titles: [],
      source_types: [],
    },
  ];

  it("resolves the record matching the edge's evidence_id", () => {
    const edge = rel("A", "DEPENDS_ON", "B", { evidence_id: "ev_aaaa" });
    // Deliberately out of order: index 0 is the *other* record.
    expect(evidenceFor(edge, pool)?.passage).toBe("the first passage");
  });

  it("returns nothing when the edge carries no evidence id", () => {
    expect(evidenceFor(rel("A", "DEPENDS_ON", "B"), pool)).toBeUndefined();
  });

  it("returns nothing when the id is not in the pool", () => {
    const edge = rel("A", "DEPENDS_ON", "B", { evidence_id: "ev_missing" });
    expect(evidenceFor(edge, pool)).toBeUndefined();
  });
});

describe("findRelationship", () => {
  const relationship = rel("A", "DEPENDS_ON", "B");
  const paths: ImpactPath[] = [
    {
      entities: [relationship.source, relationship.target],
      relationships: [relationship],
      supports_impact_claim: true,
    },
  ];

  it("finds an edge by its key", () => {
    expect(findRelationship(paths, edgeKey(relationship))?.rel_type).toBe(
      "DEPENDS_ON",
    );
  });

  it("returns undefined for no selection or an unknown key", () => {
    expect(findRelationship(paths, null)).toBeUndefined();
    expect(findRelationship(paths, "nope")).toBeUndefined();
  });
});
