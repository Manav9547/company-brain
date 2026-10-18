import { useRef, useState } from "react";
import { investigate, isFailure } from "../api";
import { ImpactGraph } from "./ImpactGraph";
import {
  EvidencePanel,
  PathList,
  RelationshipInspector,
  evidenceFor,
  findRelationship,
} from "./InvestigationPanels";
import type { ApiFailure, HealthResponse, InvestigationResponse } from "../types";

const EXAMPLES = [
  "What could break if we change origin-mapper?",
  "What depends on Redwood API?",
  "What could break if we change Authentication?",
];

/** `answer_status`, spelled out. No status is invented. */
const STATUS: Record<string, { label: string; tone: string; detail: string }> = {
  answered: {
    label: "Answered",
    tone: "ok",
    detail: "At least one path is supported by source evidence.",
  },
  partial: {
    label: "Partial result",
    tone: "warn",
    detail:
      "Paths were found, but not every one is fully supported. Read each " +
      "path's label before relying on it.",
  },
  abstained: {
    label: "No supported conclusion",
    tone: "muted",
    detail:
      "The system declined to answer rather than guess. No eligible path " +
      "was found under the active policy.",
  },
  insufficient_evidence: {
    label: "Insufficient evidence",
    tone: "warn",
    detail: "A connection exists, but the evidence does not support a claim.",
  },
};

export function ImpactRadarPage({ health }: { health: HealthResponse | null }) {
  const [question, setQuestion] = useState(EXAMPLES[0]);
  const [submitted, setSubmitted] = useState<string | null>(null);
  const [data, setData] = useState<InvestigationResponse | null>(null);
  const [failure, setFailure] = useState<ApiFailure | null>(null);
  const [loading, setLoading] = useState(false);
  const [selectedPath, setSelectedPath] = useState<number | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);

  async function run(q: string) {
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;
    setLoading(true);
    setFailure(null);
    setSelectedPath(null);
    setSelectedEdge(null);
    // The question survives a failed retry.
    setSubmitted(q);

    const result = await investigate(q, controller.signal);
    if (controller.signal.aborted) return;
    if (isFailure(result)) {
      setFailure(result);
      setData(null);
    } else {
      setData(result);
      // Preselect the single path, so the common case needs no click.
      if (result.impact_paths.length === 1) setSelectedPath(0);
    }
    setLoading(false);
  }

  const paths = data?.impact_paths ?? [];
  const pool = data?.edge_evidence ?? [];
  const rel = findRelationship(paths, selectedEdge);
  const status = data ? STATUS[data.answer_status] : null;

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Change Impact Radar</h1>
          <p className="subtitle">
            Trace potential downstream effects through source-backed
            dependencies.
          </p>
        </div>
        {health?.traversal_policy ? (
          <span
            className={
              health.evaluation_mode ? "policy evaluation" : "policy production"
            }
            title={`Traversable: ${health.traversable_predicates.join(", ")}`}
          >
            {health.evaluation_mode ? "Evaluation policy" : "Production policy"}
            <span className="policy-name">{health.traversal_policy}</span>
          </span>
        ) : null}
      </header>

      <form
        className="composer"
        onSubmit={(event) => {
          event.preventDefault();
          if (question.trim()) void run(question.trim());
        }}
      >
        <label htmlFor="impact-question">What could break if we change…</label>
        <div className="composer-row">
          <input
            id="impact-question"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="origin-mapper"
            autoComplete="off"
          />
          <button type="submit" disabled={loading || !question.trim()}>
            {loading ? "Investigating…" : "Investigate"}
          </button>
        </div>
        <div className="examples">
          <span className="muted">Try:</span>
          {EXAMPLES.map((example) => (
            <button
              type="button"
              key={example}
              className="link"
              onClick={() => {
                setQuestion(example);
                void run(example);
              }}
            >
              {example}
            </button>
          ))}
        </div>
      </form>

      <div aria-live="polite">
        {loading ? (
          <p className="loading">
            Tracing dependencies and checking evidence…
          </p>
        ) : null}

        {failure ? (
          <section className="panel error" role="alert">
            <h2>The request failed</h2>
            <p>{failure.message}</p>
            <p className="error-note">
              This is a backend or connection failure, not an empty result.
              Nothing can be concluded about dependencies from it.
            </p>
            {submitted ? (
              <button type="button" onClick={() => void run(submitted)}>
                Retry
              </button>
            ) : null}
          </section>
        ) : null}
      </div>

      {data && status ? (
        <section className={`panel banner ${status.tone}`}>
          <h2>
            <span className={`chip chip-${status.tone}`}>{status.label}</span>
          </h2>
          <p>{status.detail}</p>
          {data.resolved_entity ? (
            <p className="muted">
              Resolved to <strong>{data.resolved_entity.name}</strong>
              {data.resolved_entity.type
                ? ` (${data.resolved_entity.type})`
                : ""}
              .
            </p>
          ) : null}
          {data.ambiguities.length > 0 ? (
            <div className="ambiguity">
              <h3>The name was ambiguous</h3>
              <p>
                More than one entity matched, and none was chosen. Forcing a
                choice would invent a dependency.
              </p>
              <ul>
                {data.ambiguities.map((candidate) => (
                  <li key={candidate.id}>
                    {candidate.name}
                    {candidate.type ? (
                      <span className="muted"> ({candidate.type})</span>
                    ) : null}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </section>
      ) : null}

      {data ? (
        <div className="radar-grid">
          <div className="radar-main">
            <ImpactGraph
              paths={paths}
              selectedPath={selectedPath}
              selectedEdge={selectedEdge}
              onSelectEdge={setSelectedEdge}
              onSelectNode={(id) => {
                // Selecting a node highlights the first path it is on.
                const index = paths.findIndex((p) =>
                  p.entities.some((e) => e.id === id),
                );
                setSelectedPath(index >= 0 ? index : null);
              }}
            />
            <PathList
              paths={paths}
              selected={selectedPath}
              onSelect={setSelectedPath}
            />
          </div>

          <aside className="radar-side">
            {rel ? (
              <>
                <RelationshipInspector
                  rel={rel}
                  evidence={evidenceFor(rel, pool)}
                />
                <EvidencePanel rel={rel} evidence={evidenceFor(rel, pool)} />
              </>
            ) : (
              <section className="panel muted-panel">
                <h2>No relationship selected</h2>
                <p className="muted">
                  Click an edge on the graph, or a path below it, to read the
                  exact sentence that relationship rests on.
                </p>
              </section>
            )}

            {data.limitations.length > 0 ? (
              <section className="panel">
                <h2>Limitations</h2>
                <ul className="limitations">
                  {data.limitations.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              </section>
            ) : null}
          </aside>
        </div>
      ) : null}
    </>
  );
}
