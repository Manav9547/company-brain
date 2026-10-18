import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import {
  EvidencePanel,
  PathList,
  RelationshipInspector,
} from "./InvestigationPanels";
import { EmptyState, ErrorPanel, StatusBadge } from "./shared";
import { EntityGraph } from "./EntityGraph";
import type {
  EdgeEvidence,
  GraphLink,
  ImpactPath,
  Relationship,
} from "../types";

function link(predicateVerified: boolean | null = true): GraphLink {
  return {
    source: { id: "a", name: "origin-mapper", type: "Service" },
    target: { id: "b", name: "job metadata APIs", type: "Data" },
    relType: "DEPENDS_ON",
    predicateVerified,
  };
}

/**
 * What the screens actually put in front of a reader.
 *
 * The assertions people usually skip are the ones here: that the
 * generated `fact` string never reaches the page as a quotation, that
 * a missing passage reads differently from an empty one, and that
 * "validator accepted this" is never worded as human review.
 */

const GENERATED_FACT =
  "(origin-mapper, DEPENDS_ON, APIs): the service depends on the APIs.";
const REAL_PASSAGE =
  "origin-mapper microservice (lightweight Go lambda) that merges build metadata";

function rel(extra: Partial<Relationship> = {}): Relationship {
  return {
    source: { id: "a", name: "origin-mapper", type: "Service" },
    target: { id: "b", name: "job metadata APIs", type: "Data" },
    rel_type: "DEPENDS_ON",
    verification_status: "extracted_not_verified",
    relationship_evidence: true,
    supports_impact_claim: true,
    evidence_id: "ev_aaaa1111",
    evidence_passage: REAL_PASSAGE,
    evidence_document_title: "release note",
    evidence_chunk_id: "chunk-1",
    predicate_verified: true,
    predicate_status: "supported_by_evidence",
    predicate_reason: "the sentence states it",
    ...extra,
  };
}

const pool: EdgeEvidence[] = [
  {
    evidence_id: "ev_aaaa1111",
    edge: "origin-mapper -[DEPENDS_ON]-> job metadata APIs",
    passage: REAL_PASSAGE,
    chunk_id: "chunk-1",
    document_ids: ["doc-1"],
    document_titles: ["release note"],
    source_types: ["github"],
  },
];

describe("evidence rendering", () => {
  it("renders the exact persisted passage", () => {
    render(<EvidencePanel rel={rel()} evidence={pool[0]} />);
    expect(screen.getByText(REAL_PASSAGE)).toBeInTheDocument();
  });

  it("never renders the generated fact as a quotation", () => {
    // `fact` is not even declared on the type; this pins that a future
    // change cannot quietly start showing it.
    const withFact = { ...rel(), fact: GENERATED_FACT } as Relationship;
    const { container } = render(
      <EvidencePanel rel={withFact} evidence={pool[0]} />,
    );
    expect(container.textContent).not.toContain(GENERATED_FACT);
    expect(container.querySelector("blockquote")?.textContent).toBe(
      REAL_PASSAGE,
    );
  });

  it("distinguishes a missing passage from an empty quotation", () => {
    render(
      <EvidencePanel
        rel={rel({ evidence_passage: null, evidence_id: null })}
        evidence={undefined}
      />,
    );
    expect(
      screen.getByText(/nothing was stored to show/i),
    ).toBeInTheDocument();
    expect(document.querySelector("blockquote")).toBeNull();
  });

  it("shows the chunk and evidence identifiers when present", () => {
    render(<EvidencePanel rel={rel()} evidence={pool[0]} />);
    expect(screen.getByText("chunk-1")).toBeInTheDocument();
    expect(screen.getByText("ev_aaaa1111")).toBeInTheDocument();
  });

  it("omits identifier rows entirely when the API did not return them", () => {
    render(
      <EvidencePanel
        rel={rel({ evidence_chunk_id: null, evidence_id: null })}
        evidence={{ ...pool[0], chunk_id: null, evidence_id: "" }}
      />,
    );
    expect(screen.queryByText(/chunk id/i)).not.toBeInTheDocument();
  });

  it("says the passage supports this hop only", () => {
    render(<EvidencePanel rel={rel()} evidence={pool[0]} />);
    expect(
      screen.getByText(/says nothing about the others/i),
    ).toBeInTheDocument();
  });
});

describe("status rendering", () => {
  it("separates validator acceptance from human review", () => {
    render(<RelationshipInspector rel={rel()} evidence={pool[0]} />);
    expect(screen.getByText(/predicate checked by validator/i)).toBeInTheDocument();
    expect(screen.getByText(/human reviewed/i)).toBeInTheDocument();
    expect(screen.getByText(/not human review/i)).toBeInTheDocument();
  });

  it("reports an unverified predicate as unverified", () => {
    render(
      <RelationshipInspector
        rel={rel({ predicate_verified: false })}
        evidence={pool[0]}
      />,
    );
    expect(screen.getByText("not verified")).toBeInTheDocument();
  });

  it("reports impact ineligibility separately from evidence", () => {
    render(
      <RelationshipInspector
        rel={rel({ supports_impact_claim: false })}
        evidence={pool[0]}
      />,
    );
    // Two rows legitimately read "no" -- impact eligibility and human
    // review -- so assert against the row, not the bare word.
    const row = screen
      .getByText(/impact eligible under active policy/i)
      .closest("div")!;
    expect(row).toHaveTextContent("no");
    // Evidence is still present; ineligibility is a separate fact.
    expect(screen.getByText("present")).toBeInTheDocument();
  });

  it.each([
    ["answered", "Answered"],
    ["partial", "Partial result"],
    ["abstained", "No supported conclusion"],
    ["insufficient_evidence", "Insufficient evidence"],
  ])("labels %s", (status, label) => {
    render(<StatusBadge status={status} />);
    expect(screen.getByText(label)).toBeInTheDocument();
  });
});

describe("path list", () => {
  const path = (claim: string, extra: Partial<ImpactPath> = {}): ImpactPath => ({
    entities: [
      { id: "a", name: "origin-mapper" },
      { id: "b", name: "job metadata APIs" },
    ],
    relationships: [rel()],
    supports_impact_claim: true,
    claim_status: claim,
    ...extra,
  });

  it("labels source-backed and inferred paths differently", () => {
    render(
      <PathList
        paths={[path("source_backed"), path("inferred_hypothesis")]}
        selected={null}
        onSelect={() => {}}
      />,
    );
    expect(screen.getByText("Source-backed")).toBeInTheDocument();
    expect(screen.getByText("Inferred hypothesis")).toBeInTheDocument();
  });

  it("does not hide a path that is not an impact candidate", () => {
    render(
      <PathList
        paths={[path("insufficient_evidence", { supports_impact_claim: false })]}
        selected={null}
        onSelect={() => {}}
      />,
    );
    expect(screen.getByText("not an impact candidate")).toBeInTheDocument();
  });

  it("flags unverified edges on the path", () => {
    render(
      <PathList
        paths={[path("inferred_hypothesis", { contains_unverified_edges: true })]}
        selected={null}
        onSelect={() => {}}
      />,
    );
    expect(screen.getByText("contains unverified edges")).toBeInTheDocument();
  });

  it("renders nothing when there are no paths", () => {
    const { container } = render(
      <PathList paths={[]} selected={null} onSelect={() => {}} />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});

describe("empty and error states", () => {
  it("shows an empty state with its action", () => {
    render(
      <EmptyState
        title="Nothing here"
        body="Run something first."
        action={{ label: "Go", onClick: () => {} }}
      />,
    );
    expect(screen.getByText("Nothing here")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /go/i })).toBeInTheDocument();
  });

  it("reports a network failure as a failure, not an empty result", () => {
    render(
      <ErrorPanel failure={{ kind: "network", message: "Could not reach the API." }} />,
    );
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByText(/not an empty result/i)).toBeInTheDocument();
  });

  it("does not blame the user for a server configuration error", () => {
    render(
      <ErrorPanel
        failure={{
          kind: "http",
          status: 500,
          code: "invalid_configuration",
          message: "TRAVERSAL_POLICY is invalid: unknown traversal policy",
        }}
        onRetry={() => {}}
      />,
    );
    expect(screen.getByText(/server configuration is invalid/i)).toBeInTheDocument();
    expect(screen.getByText(/rewording the question will not help/i)).toBeInTheDocument();
    // Retry is pointless for a misconfiguration, so it is not offered.
    expect(screen.queryByRole("button", { name: /retry/i })).not.toBeInTheDocument();
  });

  it("offers retry for a recoverable failure", () => {
    render(
      <ErrorPanel
        failure={{ kind: "network", message: "offline" }}
        onRetry={() => {}}
      />,
    );
    expect(screen.getByRole("button", { name: /retry/i })).toBeInTheDocument();
  });

  it("explains an entity with no connections rather than drawing nothing", () => {
    render(
      <EntityGraph
        relationships={[]}
        focusId="a"
        selectedNode={null}
        selectedEdge={null}
        onSelectNode={() => {}}
        onSelectEdge={() => {}}
        onExpand={() => {}}
      />,
    );
    expect(
      screen.getByText(/no connected relationships returned/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/not proof there are none/i)).toBeInTheDocument();
  });
});

describe("entity graph rendering", () => {
  it("draws a node per entity and labels edges with the semantic predicate", () => {
    render(
      <EntityGraph
        relationships={[link()]}
        focusId="a"
        selectedNode={null}
        selectedEdge={null}
        onSelectNode={() => {}}
        onSelectEdge={() => {}}
        onExpand={() => {}}
      />,
    );
    expect(screen.getByText("origin-mapper")).toBeInTheDocument();
    expect(screen.getByText("DEPENDS_ON")).toBeInTheDocument();
    // Never the physical storage type.
    expect(screen.queryByText("RELATES")).not.toBeInTheDocument();
  });

  it("flags an unverified predicate in the edge label, not just by colour", () => {
    render(
      <EntityGraph
        relationships={[link(false)]}
        focusId="a"
        selectedNode={null}
        selectedEdge={null}
        onSelectNode={() => {}}
        onSelectEdge={() => {}}
        onExpand={() => {}}
      />,
    );
    expect(screen.getByText(/DEPENDS_ON ⚠/)).toBeInTheDocument();
  });

  it("exposes nodes and edges to the keyboard", () => {
    render(
      <EntityGraph
        relationships={[link()]}
        focusId="a"
        selectedNode={null}
        selectedEdge={null}
        onSelectNode={() => {}}
        onSelectEdge={() => {}}
        onExpand={() => {}}
      />,
    );
    const focusable = screen.getAllByRole("button");
    expect(focusable.length).toBeGreaterThanOrEqual(3);
    for (const element of focusable) {
      if (element.tagName.toLowerCase() === "g") {
        expect(element).toHaveAttribute("tabindex", "0");
      }
    }
  });
});

describe("verification is three-valued, not a boolean", () => {
  /**
   * The bug this pins.
   *
   * `context_relationships` carries no `predicate_verified` field at
   * all. Treating its absence as `false` made every edge in the
   * Knowledge Explorer render "⚠ predicate not verified", asserting a
   * verdict the API never gave. Unknown and rejected must look and
   * read differently.
   */
  const draw = (predicateVerified: boolean | null) =>
    render(
      <EntityGraph
        relationships={[link(predicateVerified)]}
        focusId="a"
        selectedNode={null}
        selectedEdge={null}
        onSelectNode={() => {}}
        onSelectEdge={() => {}}
        onExpand={() => {}}
      />,
    );

  it("flags only an explicit false", () => {
    const { unmount } = draw(false);
    expect(screen.getByText(/DEPENDS_ON ⚠/)).toBeInTheDocument();
    unmount();
  });

  it("does not flag an unreported check", () => {
    const { unmount } = draw(null);
    expect(screen.queryByText(/⚠/)).not.toBeInTheDocument();
    expect(screen.getByText("DEPENDS_ON")).toBeInTheDocument();
    unmount();
  });

  it("does not flag a verified predicate", () => {
    draw(true);
    expect(screen.queryByText(/⚠/)).not.toBeInTheDocument();
  });

  it("says 'not reported' to a screen reader, not 'not verified'", () => {
    draw(null);
    const edge = screen
      .getAllByRole("button")
      .find((element) =>
        element.getAttribute("aria-label")?.includes("DEPENDS_ON"),
      );
    expect(edge?.getAttribute("aria-label")).toContain(
      "verification not reported",
    );
    expect(edge?.getAttribute("aria-label")).not.toContain(
      "predicate not verified",
    );
  });
});
