import { InvestigationComposer, EmptyState, ErrorPanel } from "./shared";
import type { Page } from "./AppShell";
import type { HealthResponse } from "../types";
import type { Investigation } from "../useInvestigation";

/**
 * The landing screen. Question in under ten seconds.
 *
 * The three status cards report what the server actually tells us.
 * Where a thing is not measured, the card says it is not measured
 * rather than showing a confident green dot.
 */

const SUGGESTIONS = [
  "What could break if we change origin-mapper?",
  "What depends on Redwood API?",
  "What could break if we change Authentication?",
];

const STARTERS = [
  {
    n: "01",
    title: "Trace a service dependency",
    body: "Name a service and follow what the documents say depends on it.",
  },
  {
    n: "02",
    title: "Inspect an ambiguous entity",
    body: "See where the graph holds several candidates and refuses to merge them.",
  },
  {
    n: "03",
    title: "Review a source-backed path",
    body: "Open each hop and read the exact sentence it rests on.",
  },
];

export function CommandCenterPage({
  health,
  failed,
  investigation,
  onNavigate,
}: {
  health: HealthResponse | null;
  failed: boolean;
  investigation: Investigation;
  onNavigate: (page: Page) => void;
}) {
  function submit(question: string) {
    void investigation.run(question);
    onNavigate("radar");
  }

  return (
    <div className="page-inner">
      <header className="page-header">
        <h1>Command Center</h1>
        <p className="lede">
          Understand how your systems connect. Investigate the impact before
          the change.
        </p>
      </header>

      <div className="hero">
        <InvestigationComposer
          question={investigation.question}
          onQuestionChange={investigation.setQuestion}
          onSubmit={submit}
          loading={investigation.loading}
          examples={SUGGESTIONS}
          id="command-question"
          action="Run"
        />
      </div>

      {investigation.failure ? (
        <ErrorPanel
          failure={investigation.failure}
          onRetry={
            investigation.question
              ? () => void investigation.run(investigation.question)
              : undefined
          }
        />
      ) : null}

      <div className="status-cards">
        <section className="panel card">
          <h2 className="card-title">Graph connectivity</h2>
          {failed ? (
            <p className="state offline">
              <span className="status-dot" aria-hidden="true" />
              API unreachable
            </p>
          ) : health ? (
            <p
              className={`state ${health.graph_reachable ? "connected" : "offline"}`}
            >
              <span className="status-dot" aria-hidden="true" />
              {health.graph_reachable ? "Connected" : "Unreachable"}
            </p>
          ) : (
            <p className="state unknown">
              <span className="status-dot" aria-hidden="true" />
              Unknown
            </p>
          )}
          <p className="muted tiny">
            {health
              ? "Measured by a real query against FalkorDB, not inferred from the API answering."
              : "Not yet checked in this browser session."}
          </p>
        </section>

        <section className="panel card">
          <h2 className="card-title">Active policy</h2>
          {health?.traversal_policy ? (
            <>
              <p
                className={`state ${health.evaluation_mode ? "degraded" : "connected"}`}
              >
                <span className="status-dot" aria-hidden="true" />
                {health.evaluation_mode ? "Evaluation mode" : "Production"}
              </p>
              <p className="muted tiny">
                Traversable: {health.traversable_predicates.join(", ") || "none"}.
                {health.evaluation_mode
                  ? " This is an isolated evaluation configuration, not production behaviour."
                  : " CALLS is not traversable under this policy."}
              </p>
            </>
          ) : (
            <>
              <p className="state unknown">
                <span className="status-dot" aria-hidden="true" />
                Unknown
              </p>
              <p className="muted tiny">
                Server configuration could not be resolved. This is not the
                same as production.
              </p>
            </>
          )}
        </section>

        <section className="panel card">
          <h2 className="card-title">Evidence mode</h2>
          <p className="state connected">
            <span className="status-dot" aria-hidden="true" />
            Source passages
          </p>
          <p className="muted tiny">
            Each returned edge links to the exact sentence it was extracted
            from, where one was persisted.
          </p>
        </section>
      </div>

      <div className="split">
        <section className="panel">
          <h2>Start an investigation</h2>
          <ol className="starters">
            {STARTERS.map((item) => (
              <li key={item.n}>
                <span className="starter-n">{item.n}</span>
                <div>
                  <strong>{item.title}</strong>
                  <p className="muted small">{item.body}</p>
                </div>
              </li>
            ))}
          </ol>
        </section>

        <section className="panel">
          <h2>Recent investigations</h2>
          {investigation.response ? (
            <div className="recent">
              <button
                type="button"
                className="recent-row"
                onClick={() => onNavigate("radar")}
              >
                <span className="recent-q">{investigation.question}</span>
                <span className="muted tiny">
                  {investigation.response.impact_paths.length} path
                  {investigation.response.impact_paths.length === 1 ? "" : "s"}
                  {" · "}
                  {investigation.response.answer_status}
                </span>
              </button>
              <p className="muted tiny">
                This session only. Nothing is persisted server-side, so this
                list empties when you reload.
              </p>
            </div>
          ) : (
            <EmptyState
              title="Your investigation space"
              body="Ask a question to reveal the dependency path behind a change. History is not persisted in this build."
              action={{
                label: "Start an investigation",
                onClick: () => onNavigate("radar"),
              }}
            />
          )}
        </section>
      </div>
    </div>
  );
}
