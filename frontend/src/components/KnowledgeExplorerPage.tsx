import { useRef, useState } from "react";
import { entityNeighbourhood, isFailure, searchEntities } from "../api";
import { CopyButton } from "./InvestigationPanels";
import { EmptyState, ErrorPanel, Skeleton } from "./shared";
import type {
  ApiFailure,
  EntityHit,
  NeighbourhoodResponse,
} from "../types";

/**
 * Search the graph and inspect what it knows about an entity.
 *
 * Backed by two real endpoints — `GET /entities/search` and the
 * impact endpoint's `context_relationships`. There is no dedicated
 * neighbourhood route, so the second is used honestly rather than a
 * new one being implied.
 *
 * Fields the API does not return are omitted, not filled in. An
 * entity with no stored aliases shows no alias row; it does not show
 * "none".
 */
export function KnowledgeExplorerPage() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<EntityHit[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [failure, setFailure] = useState<ApiFailure | null>(null);
  const [selected, setSelected] = useState<EntityHit | null>(null);
  const [neighbours, setNeighbours] = useState<NeighbourhoodResponse | null>(
    null,
  );
  const [loadingNeighbours, setLoadingNeighbours] = useState(false);
  const searchAbort = useRef<AbortController | null>(null);
  const neighbourAbort = useRef<AbortController | null>(null);

  async function runSearch(q: string) {
    searchAbort.current?.abort();
    const controller = new AbortController();
    searchAbort.current = controller;
    setSearching(true);
    setFailure(null);
    setSelected(null);
    setNeighbours(null);
    try {
      const result = await searchEntities(q, controller.signal);
      if (controller.signal.aborted) return;
      if (isFailure(result)) {
        setFailure(result);
        setResults(null);
      } else {
        setResults(result.entities);
      }
    } catch {
      return; // aborted
    } finally {
      if (!controller.signal.aborted) setSearching(false);
    }
  }

  async function select(entity: EntityHit) {
    setSelected(entity);
    neighbourAbort.current?.abort();
    const controller = new AbortController();
    neighbourAbort.current = controller;
    setLoadingNeighbours(true);
    setNeighbours(null);
    try {
      const result = await entityNeighbourhood(entity.id, controller.signal);
      if (controller.signal.aborted) return;
      if (!isFailure(result)) setNeighbours(result);
    } catch {
      return;
    } finally {
      if (!controller.signal.aborted) setLoadingNeighbours(false);
    }
  }

  return (
    <div className="page-inner">
      <header className="page-header">
        <h1>Knowledge Explorer</h1>
        <p className="lede">
          Search the graph and inspect the evidence behind each entity.
        </p>
      </header>

      <form
        className="composer"
        onSubmit={(event) => {
          event.preventDefault();
          if (query.trim()) void runSearch(query.trim());
        }}
      >
        <label htmlFor="explorer-query">Search entities</label>
        <div className="composer-row">
          <input
            id="explorer-query"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="origin-mapper, Redwood, Authentication…"
            autoComplete="off"
          />
          <button
            type="submit"
            className="primary"
            disabled={!query.trim() || searching}
          >
            {searching ? "Searching…" : "Search ⌕"}
          </button>
        </div>
      </form>

      {failure ? <ErrorPanel failure={failure} /> : null}

      <div className="explorer-grid">
        <section className="panel">
          <div className="panel-head">
            <h2>Results</h2>
            {results ? (
              <span className="muted tiny">{results.length}</span>
            ) : null}
          </div>
          {searching ? <Skeleton lines={4} /> : null}
          {!searching && results && results.length === 0 ? (
            <p className="muted small">
              No entity matched. The graph holds 30 of 511,962 benchmark
              documents, so absence here is not absence in the corpus.
            </p>
          ) : null}
          {!searching && !results ? (
            <p className="muted small">
              Search for a service, team, pipeline or document name.
            </p>
          ) : null}
          <ul className="result-list">
            {(results ?? []).map((entity) => (
              <li key={entity.id}>
                <button
                  type="button"
                  className={`result-row${selected?.id === entity.id ? " selected" : ""}`}
                  aria-pressed={selected?.id === entity.id}
                  onClick={() => void select(entity)}
                >
                  <span className="result-name">{entity.name}</span>
                  {entity.type ? (
                    <span className="result-type">{entity.type}</span>
                  ) : null}
                </button>
              </li>
            ))}
          </ul>
        </section>

        <section className="panel">
          <div className="panel-head">
            <h2>Entity profile</h2>
          </div>
          {!selected ? (
            <p className="muted small">Select a result to inspect it.</p>
          ) : (
            <>
              <h3 className="entity-name">
                <span className="entity-mark" aria-hidden="true">
                  ◈
                </span>
                {selected.name}
              </h3>
              <dl className="facts tight">
                {selected.type ? (
                  <div>
                    <dt>Type</dt>
                    <dd>{selected.type}</dd>
                  </div>
                ) : null}
                {selected.aliases.length > 0 ? (
                  <div>
                    <dt>Aliases</dt>
                    <dd>{selected.aliases.join(", ")}</dd>
                  </div>
                ) : null}
                {selected.document_count !== null ? (
                  <div>
                    <dt>Documents</dt>
                    <dd>{selected.document_count}</dd>
                  </div>
                ) : null}
                <div>
                  <dt>Entity ID</dt>
                  <dd>
                    <code>{selected.id}</code>
                    <CopyButton value={selected.id} label="entity id" />
                  </dd>
                </div>
              </dl>
              {selected.description ? (
                <>
                  <h3 className="sub">Description</h3>
                  <p className="small">{selected.description}</p>
                  <p className="muted tiny">
                    Generated during extraction. Not a source quotation.
                  </p>
                </>
              ) : null}
            </>
          )}
        </section>

        <section className="panel">
          <div className="panel-head">
            <h2>Relationships</h2>
          </div>
          {!selected ? (
            <p className="muted small">
              Relationships appear once an entity is selected.
            </p>
          ) : loadingNeighbours ? (
            <Skeleton lines={3} />
          ) : neighbours && neighbours.context_relationships.length > 0 ? (
            <ul className="neighbour-list">
              {neighbours.context_relationships.map((rel, index) => (
                <li key={index}>
                  <span className="neighbour-line">
                    <strong>{rel.source.name}</strong>
                    <span className="predicate">{rel.rel_type}</span>
                    <strong>{rel.target.name}</strong>
                  </span>
                  <span
                    className={`status-badge ${rel.relationship_evidence ? "ok" : "muted"}`}
                  >
                    <span className="status-dot" aria-hidden="true" />
                    {rel.relationship_evidence
                      ? "Evidence linked"
                      : "No stored passage"}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState
              glyph="◌"
              title="No connected relationships returned"
              body="The graph holds this entity, but returned no one-hop context for it."
            />
          )}
        </section>
      </div>
    </div>
  );
}
