import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { ImpactRadarPage } from "./ImpactRadarPage";
import type {
  HealthResponse,
  ImpactPath,
  InvestigationResponse,
  Relationship,
} from "../types";
import type { Investigation } from "../useInvestigation";

/**
 * The Investigation panel, after the clipping fixes.
 *
 * jsdom has no layout engine, so none of this proves pixels. What it
 * does prove is the part that was actually losing content: every tab
 * exists and is reachable, and every limitation sentence is rendered
 * whole rather than dropped or cut.
 *
 * The CSS causes are pinned separately, at the source level, because
 * a stylesheet regression is otherwise invisible to a test suite.
 */

const LONG_LIMITATION =
  "Relationships are LLM-extracted. A Day 2 audit found one of three " +
  "sampled relationships bound to the wrong target entity, so an " +
  "'extracted_not_verified' claim may be incorrect.";

const SECOND_LIMITATION =
  "The graph covers 30 of 511,962 benchmark documents, from four of nine " +
  "source types. Jira, Linear and Slack are absent.";

function rel(): Relationship {
  return {
    source: { id: "a", name: "origin-mapper", type: "Service" },
    target: {
      id: "b",
      name: "internal buildkite/jenkins/job-run APIs",
      type: "Data",
    },
    rel_type: "DEPENDS_ON",
    verification_status: "extracted_not_verified",
    relationship_evidence: true,
    supports_impact_claim: true,
    evidence_id: "ev_aaaa1111",
    evidence_passage: "origin-mapper microservice merges build metadata",
    evidence_document_title: "release note",
    evidence_chunk_id: "chunk-1",
    predicate_verified: true,
    predicate_status: "supported_by_evidence",
    predicate_reason: "the sentence states it",
  };
}

const path: ImpactPath = {
  entities: [
    { id: "a", name: "origin-mapper", type: "Service" },
    { id: "b", name: "internal buildkite/jenkins/job-run APIs", type: "Data" },
  ],
  relationships: [rel()],
  supports_impact_claim: true,
  claim_status: "source_backed",
  caveat: "Both quotations originate from the same source chunk.",
};

const response: InvestigationResponse = {
  question: "What could break if we change origin-mapper?",
  mode_used: "impact",
  routing_reason: "mode was requested explicitly",
  answer_status: "partial",
  summary: "",
  impact_paths: [path],
  edge_evidence: [],
  resolved_entity: { id: "a", name: "origin-mapper", type: "Service" },
  ambiguities: [],
  limitations: [LONG_LIMITATION, SECOND_LIMITATION],
};

const health: HealthResponse = {
  status: "ok",
  graph_reachable: true,
  graph: "CompanyBrainBenchmark",
  entities: 319,
  documents: 30,
  relationships: 186,
  detail: null,
  traversal_policy: "production",
  evaluation_mode: false,
  traversable_predicates: ["AFFECTS", "DEPENDS_ON", "PART_OF_SYSTEM"],
};

function investigation(): Investigation {
  return {
    question: response.question,
    setQuestion: () => {},
    status: "success",
    response,
    failure: null,
    ranAt: new Date(),
    selectedPath: 0,
    setSelectedPath: () => {},
    selectedEdge: null,
    setSelectedEdge: () => {},
    run: async () => {},
    loading: false,
  } as unknown as Investigation;
}

function renderRadar() {
  return render(
    <ImpactRadarPage
      health={health}
      investigation={investigation()}
      onNavigate={() => {}}
    />,
  );
}

describe("investigation panel tabs", () => {
  it("renders every tab, including Limitations", () => {
    renderRadar();
    const strip = screen.getByRole("tablist");
    for (const label of [
      "Summary",
      "Path",
      "Evidence",
      "Limitations",
      "Diagnostics",
    ]) {
      expect(within(strip).getByRole("tab", { name: label })).toBeInTheDocument();
    }
  });

  it("marks exactly one tab selected at a time", () => {
    renderRadar();
    const selected = screen
      .getAllByRole("tab")
      .filter((t) => t.getAttribute("aria-selected") === "true");
    expect(selected).toHaveLength(1);
    expect(selected[0]).toHaveTextContent("Summary");
  });

  it("switches to a tab when it is clicked", () => {
    renderRadar();
    fireEvent.click(screen.getByRole("tab", { name: "Limitations" }));
    expect(
      screen.getByRole("tab", { name: "Limitations" }),
    ).toHaveAttribute("aria-selected", "true");
  });
});

describe("limitations are readable in full", () => {
  it("renders every limitation sentence, uncut", () => {
    renderRadar();
    fireEvent.click(screen.getByRole("tab", { name: "Limitations" }));
    expect(screen.getByText(LONG_LIMITATION)).toBeInTheDocument();
    expect(screen.getByText(SECOND_LIMITATION)).toBeInTheDocument();
  });

  it("drops none of them", () => {
    renderRadar();
    fireEvent.click(screen.getByRole("tab", { name: "Limitations" }));
    const items = screen
      .getAllByRole("listitem")
      .filter((li) => li.textContent && li.textContent.length > 40);
    expect(items.length).toBeGreaterThanOrEqual(response.limitations.length);
  });

  it("shows the selected path's caveat alongside them", () => {
    renderRadar();
    fireEvent.click(screen.getByRole("tab", { name: "Limitations" }));
    expect(screen.getByText(path.caveat!)).toBeInTheDocument();
  });

  it("points at them from Summary rather than hiding them", () => {
    renderRadar();
    const link = screen.getByRole("button", { name: /2 limitations apply/i });
    fireEvent.click(link);
    expect(screen.getByText(LONG_LIMITATION)).toBeInTheDocument();
  });

  it("says so honestly when there are none", () => {
    // The path caveat is cleared too: with one present the tab
    // correctly shows that instead, which is a different case.
    const empty = {
      ...investigation(),
      response: {
        ...response,
        limitations: [],
        impact_paths: [{ ...path, caveat: null }],
      },
    } as unknown as Investigation;
    render(
      <ImpactRadarPage health={health} investigation={empty} onNavigate={() => {}} />,
    );
    fireEvent.click(screen.getByRole("tab", { name: "Limitations" }));
    expect(
      screen.getByText(/the API saying nothing, not a guarantee/i),
    ).toBeInTheDocument();
  });
});

describe("stylesheet regressions", () => {
  const raw = readFileSync(join(__dirname, "..", "shell.css"), "utf-8");
  // Comments explain why rules are absent, and would otherwise match
  // the very strings these assertions search for.
  const css = raw.replace(/\/\*[\s\S]*?\*\//g, "");

  it("does not reuse .workspace for the topbar chip", () => {
    /**
     * The root cause of the clipped panel.
     *
     * `.workspace` was both the topbar's graph-name chip and the
     * Radar's graph+inspector grid, so the mobile rule
     * `.workspace { display: none }` removed the whole workspace on a
     * phone. The chip is `.graph-chip` now.
     */
    const appShell = readFileSync(
      join(__dirname, "AppShell.tsx"),
      "utf-8",
    );
    expect(appShell).toContain('className="graph-chip"');
    expect(appShell).not.toContain('className="workspace"');
    expect(css).not.toMatch(/\.brand-name,\s*\.workspace\b/);
  });

  it("never clips document overflow instead of containing it", () => {
    // overflow-x: clip hid the overflow rather than preventing it,
    // leaving no scrollbar to reach the cut-off content.
    expect(css).not.toContain("overflow-x: clip");
  });

  it("bounds the sticky inspector so it can scroll its own content", () => {
    const block = css.slice(
      css.indexOf(".workspace-inspector {"),
      css.indexOf(".workspace-inspector .panel-head"),
    );
    expect(block).toContain("position: sticky");
    expect(block).toContain("max-height:");
    expect(css).toMatch(/\.workspace-inspector \.tab-body \{[^}]*overflow-y: auto/);
  });

  it("keeps the tab strip scrollable rather than clipping labels", () => {
    const block = css.slice(css.indexOf(".tabs {"), css.indexOf(".tabs::"));
    expect(block).toContain("overflow-x: auto");
  });
});
