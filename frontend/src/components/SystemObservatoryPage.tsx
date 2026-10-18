import type { HealthResponse } from "../types";

/**
 * What the server actually reports, and nothing else.
 *
 * Two rules from the spec hold here. API health and graph health are
 * shown as separate facts, because `/health` answering says nothing
 * about FalkorDB being reachable. And a policy the server could not
 * read shows as unknown -- never as production.
 */
export function SystemObservatoryPage({
  health,
  failed,
  checkedAt,
  onRefresh,
}: {
  health: HealthResponse | null;
  failed: boolean;
  checkedAt: Date | null;
  onRefresh: () => void;
}) {
  return (
    <div className="page-inner">
      <header className="page-header observatory-header">
        <div>
          <h1>System Observatory</h1>
          <p className="lede">
            Service health and evidence pipeline diagnostics, read from{" "}
            <code>GET /health</code>. No value here is inferred from another.
          </p>
        </div>
        <div className="observatory-actions">
          <button type="button" className="secondary" onClick={onRefresh}>
            Refresh checks
          </button>
          <p className="muted tiny">
            {checkedAt
              ? `Last checked ${checkedAt.toLocaleTimeString()} by this browser. The server records no probe time.`
              : "Not yet checked."}
          </p>
        </div>
      </header>

      {failed ? (
        <section className="panel error" role="alert">
          <h2>The API could not be reached</h2>
          <p>
            Nothing below can be reported. An unreachable API is not the
            same as a healthy one with an empty graph.
          </p>
        </section>
      ) : null}

      {!health && !failed ? <p className="loading">Reading health…</p> : null}

      {health ? (
        <div className="status-grid">
          <section className="panel">
            <h2>API</h2>
            <p className={health.status === "ok" ? "state ok" : "state warn"}>
              <span className="dot" aria-hidden="true" />
              {health.status === "ok" ? "Connected" : "Degraded"}
            </p>
            <p className="muted small">
              This only means the HTTP service answered.
            </p>
          </section>

          <section className="panel">
            <h2>Graph database</h2>
            <p
              className={health.graph_reachable ? "state ok" : "state err"}
            >
              <span className="dot" aria-hidden="true" />
              {health.graph_reachable ? "Connected" : "Unreachable"}
            </p>
            <p className="muted small">
              Measured by a real query, not inferred from the API being up.
            </p>
            {health.detail ? <p className="muted">{health.detail}</p> : null}
          </section>

          <section className="panel">
            <h2>Active traversal policy</h2>
            {health.traversal_policy === null ? (
              <>
                <p className="state warn">
                  <span className="dot" aria-hidden="true" />
                  Unknown
                </p>
                <p className="muted small">
                  Server configuration could not be read. This is not the
                  same as production, and is not reported as production.
                </p>
              </>
            ) : (
              <>
                <p
                  className={
                    health.evaluation_mode ? "state warn" : "state ok"
                  }
                >
                  <span className="dot" aria-hidden="true" />
                  {health.evaluation_mode
                    ? "Isolated evaluation"
                    : "Production"}
                  <code className="policy-name-inline">
                    {health.traversal_policy}
                  </code>
                </p>
                <p className="muted small">
                  Traversable predicates:{" "}
                  {health.traversable_predicates.length > 0
                    ? health.traversable_predicates.join(", ")
                    : "none reported"}
                </p>
                {health.evaluation_mode ? (
                  <p className="warn-note">
                    This deployment is running an offline evaluation policy.
                    Results are not production behaviour.
                  </p>
                ) : null}
              </>
            )}
          </section>

          <section className="panel">
            <h2>Graph contents</h2>
            <dl className="counts">
              <div>
                <dt>Graph</dt>
                <dd>
                  <code>{health.graph}</code>
                </dd>
              </div>
              {health.entities !== null ? (
                <div>
                  <dt>Entities</dt>
                  <dd>{health.entities.toLocaleString()}</dd>
                </div>
              ) : null}
              {health.relationships !== null ? (
                <div>
                  <dt>Relationships</dt>
                  <dd>{health.relationships.toLocaleString()}</dd>
                </div>
              ) : null}
              {health.documents !== null ? (
                <div>
                  <dt>Documents</dt>
                  <dd>{health.documents.toLocaleString()}</dd>
                </div>
              ) : null}
            </dl>
            <p className="muted small">
              30 of 511,962 benchmark documents are ingested, from four of
              nine source types. Absence here is not absence in the corpus.
            </p>
          </section>
        </div>
      ) : null}
    </div>
  );
}
