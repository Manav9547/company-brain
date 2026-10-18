import { CopyButton, evidenceFor } from "./InvestigationPanels";
import {
  ANSWER_LABEL,
  CLAIM_LABEL,
  EmptyState,
  StatusBadge,
  claimTone,
} from "./shared";
import type { Page } from "./AppShell";
import type { HealthResponse } from "../types";
import type { Investigation } from "../useInvestigation";

/**
 * A live investigation, formatted as a reviewable artifact.
 *
 * Composed entirely from the response already in memory — it does not
 * re-run the query, so the report shows the run you looked at rather
 * than a second one that might differ.
 *
 * There is no Export PDF button. Export is not implemented, and the
 * spec is explicit that a working-looking control for an unimplemented
 * action is worse than its absence. "Copy report summary" is real: it
 * builds Markdown from the actual response fields.
 */
export function InvestigationReportPage({
  investigation,
  health,
  onNavigate,
}: {
  investigation: Investigation;
  health: HealthResponse | null;
  onNavigate: (page: Page) => void;
}) {
  const { response, question, ranAt, selectedPath } = investigation;

  if (!response) {
    return (
      <div className="page-inner">
        <header className="page-header">
          <h1>Investigation report</h1>
        </header>
        <section className="panel">
          <EmptyState
            glyph="◷"
            title="No investigation to report"
            body="Run a question on the Impact Radar and its result will be formatted here."
            action={{ label: "Open Impact Radar", onClick: () => onNavigate("radar") }}
          />
        </section>
      </div>
    );
  }

  const paths = response.impact_paths;
  const pool = response.edge_evidence;
  const meta = ANSWER_LABEL[response.answer_status];
  const focus = selectedPath !== null ? [paths[selectedPath]] : paths;

  const markdown = buildMarkdown();

  function buildMarkdown(): string {
    const lines: string[] = [];
    lines.push(`# Investigation: ${question}`, "");
    lines.push(`- Status: ${response!.answer_status}`);
    lines.push(
      `- Policy: ${health?.traversal_policy ?? "unknown"}${
        health?.evaluation_mode ? " (isolated evaluation mode)" : ""
      }`,
    );
    lines.push(`- Paths returned: ${paths.length}`);
    if (ranAt) lines.push(`- Run in this browser at ${ranAt.toISOString()}`);
    lines.push("");

    focus.forEach((path, index) => {
      if (!path) return;
      lines.push(
        `## Path ${index + 1}: ${path.entities.map((e) => e.name).join(" -> ")}`,
      );
      lines.push(`- Claim status: ${path.claim_status ?? "unlabelled"}`);
      lines.push(`- Hops: ${path.relationships.length}`);
      if (path.caveat) lines.push(`- Caveat: ${path.caveat}`);
      lines.push("");
      path.relationships.forEach((rel, hop) => {
        const evidence = evidenceFor(rel, pool);
        const passage = evidence?.passage ?? rel.evidence_passage;
        lines.push(
          `### Hop ${hop + 1}: ${rel.source.name} -[${rel.rel_type}]-> ${rel.target.name}`,
        );
        lines.push(
          `- Predicate verified: ${rel.predicate_verified ? "yes" : "no"}`,
        );
        lines.push(
          `- Impact eligible: ${rel.supports_impact_claim ? "yes" : "no"}`,
        );
        if (rel.evidence_id) lines.push(`- Evidence ID: ${rel.evidence_id}`);
        if (evidence?.chunk_id ?? rel.evidence_chunk_id)
          lines.push(
            `- Chunk ID: ${evidence?.chunk_id ?? rel.evidence_chunk_id}`,
          );
        lines.push(
          passage ? `> ${passage}` : "> No source passage recorded for this edge.",
        );
        lines.push("");
      });
    });

    lines.push("## Limitations", "");
    response!.limitations.forEach((line) => lines.push(`- ${line}`));
    lines.push(
      "- Relationship bindings are machine-validated against a single sentence, not independently human-reviewed.",
    );
    return lines.join("\n");
  }

  return (
    <div className="page-inner report">
      <header className="page-header report-header">
        <div>
          <button
            type="button"
            className="back-link"
            onClick={() => onNavigate("radar")}
          >
            ← Impact Radar
          </button>
          <h1>Investigation report</h1>
          <p className="report-question">{question}</p>
          <p className="muted small">
            {ranAt
              ? `Run in this browser at ${ranAt.toLocaleTimeString()}. Not persisted — reloading loses it.`
              : "Run time not recorded."}
            {" · Policy: "}
            {health?.traversal_policy ?? "unknown"}
            {health?.evaluation_mode ? " (evaluation mode)" : ""}
          </p>
        </div>
        <CopyButton value={markdown} label="report summary" />
      </header>

      <section className={`panel banner tone-${meta?.tone ?? "muted"}`}>
        <div className="banner-head">
          <StatusBadge status={response.answer_status} />
        </div>
        <p>{meta?.detail}</p>
      </section>

      {focus.filter(Boolean).map((path, index) => (
        <section className="panel" key={index}>
          <div className="panel-head">
            <h2>
              Path {selectedPath !== null ? selectedPath + 1 : index + 1}
            </h2>
            <span className={`status-badge ${claimTone(path.claim_status)}`}>
              <span className="status-dot" aria-hidden="true" />
              {CLAIM_LABEL[path.claim_status ?? ""] ??
                path.claim_status ??
                "unlabelled"}
            </span>
          </div>

          <p className="report-chain">
            {path.entities.map((entity, i) => (
              <span key={entity.id}>
                <strong>{entity.name}</strong>
                {i < path.relationships.length ? (
                  <span
                    className={`chain-arrow${
                      path.relationships[i].predicate_verified
                        ? ""
                        : " unverified"
                    }`}
                  >
                    {" ──"}
                    {path.relationships[i].rel_type}
                    {path.relationships[i].predicate_verified ? "" : " ⚠"}
                    {"──▶ "}
                  </span>
                ) : null}
              </span>
            ))}
          </p>

          <div className="hops">
            {path.relationships.map((rel, hop) => {
              const evidence = evidenceFor(rel, pool);
              const passage = evidence?.passage ?? rel.evidence_passage ?? null;
              const title =
                evidence?.document_titles?.[0] ??
                rel.evidence_document_title ??
                null;
              return (
                <div className="hop" key={hop}>
                  <h3>
                    Hop {hop + 1}
                    <span className="muted small">
                      {" "}
                      {rel.source.name} → {rel.target.name}
                    </span>
                  </h3>
                  <div className="hop-badges">
                    <span
                      className={`status-badge ${rel.predicate_verified ? "ok" : "warn"}`}
                    >
                      <span className="status-dot" aria-hidden="true" />
                      {rel.predicate_verified
                        ? "Predicate supported"
                        : "Predicate not verified"}
                    </span>
                    <span
                      className={`status-badge ${rel.supports_impact_claim ? "ok" : "muted"}`}
                    >
                      <span className="status-dot" aria-hidden="true" />
                      {rel.supports_impact_claim
                        ? "Impact eligible"
                        : "Not impact eligible"}
                    </span>
                  </div>
                  {passage ? (
                    <blockquote className="quote">{passage}</blockquote>
                  ) : (
                    <p className="no-evidence">
                      No source passage recorded for this edge.
                    </p>
                  )}
                  <p className="muted tiny">
                    {title ? `${title} · ` : ""}
                    {rel.evidence_id ? `evidence ${rel.evidence_id}` : ""}
                    {evidence?.chunk_id ? ` · chunk ${evidence.chunk_id}` : ""}
                  </p>
                </div>
              );
            })}
          </div>
        </section>
      ))}

      <section className="panel">
        <h2>Limitations</h2>
        <ul className="limitation-list">
          {response.limitations.map((line) => (
            <li key={line}>{line}</li>
          ))}
          <li>
            Relationship bindings are machine-validated against a single
            sentence, not independently human-reviewed.
          </li>
          {health?.evaluation_mode ? (
            <li>
              This ran under an isolated evaluation policy. Production
              defaults do not traverse CALLS.
            </li>
          ) : null}
        </ul>
      </section>
    </div>
  );
}
