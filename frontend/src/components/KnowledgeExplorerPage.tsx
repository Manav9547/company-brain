import { useMemo, useRef, useState } from "react";
import { entityNeighbourhood, isFailure, searchEntities } from "../api";
import { CopyButton } from "./InvestigationPanels";
import { EmptyState, ErrorPanel, Skeleton } from "./shared";
import { EntityGraph, buildGraph, typeClass } from "./EntityGraph";
import type {
  ApiFailure,
  ContextRelationship,
  EntityHit,
  GraphLink,
  NeighbourhoodResponse,
} from "../types";

/**
 * Context relationships to what the graph draws.
 *
 * `predicateVerified` is null, not false. This endpoint does not run
 * or report a predicate check, and rendering "not verified" would
 * state a verdict the API never gave.
 */
function toLinks(rels: ContextRelationship[]): GraphLink[] {
  return rels.map((rel) => ({
    source: rel.source,
    target: rel.target,
    relType: rel.rel_type,
    predicateVerified: null,
  }));
}

/**
 * Search the graph, then explore it.
 *
 * The graph is the page, not a decoration beside a table. Everything
 * it draws comes from two real endpoints: `GET /entities/search` for
 * the result list, and the impact endpoint's `context_relationships`
 * for a bounded one-hop neighbourhood.
 *
 * Expansion re-queries that same endpoint for the chosen node, so
 * "expand" means a real second request rather than revealing hidden
 * local state. There is no multi-hop neighbourhood route, which is
 * the honest limit of what this screen can do.
 */
export function KnowledgeExplorerPage() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<EntityHit[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [failure, setFailure] = useState<ApiFailure | null>(null);

  const [focus, setFocus] = useState<EntityHit | null>(null);
  const [neighbours, setNeighbours] = useState<NeighbourhoodResponse | null>(null);
  const [loadingGraph, setLoadingGraph] = useState(false);
  const [graphFailure, setGraphFailure] = useState<ApiFailure | null>(null);

  const [selectedNode, setSelectedNode] = useState<string | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<string | null>(null);
  const [typeFilter, setTypeFilter] = useState<string>("all");
  const [predicateFilter, setPredicateFilter] = useState<string>("all");

  const searchAbort = useRef<AbortController | null>(null);
  const graphAbort = useRef<AbortController | null>(null);

  const all: ContextRelationship[] = neighbours?.context_relationships ?? [];

  // Filter options come from the data actually returned, so the UI
  // never offers a filter that can only ever match nothing.
  const entityTypes = useMemo(() => {
    const set = new Set<string>();
    for (const rel of all) {
      if (rel.source.type) set.add(rel.source.type);
      if (rel.target.type) set.add(rel.target.type);
    }
    return [...set].sort((a, b) => a.localeCompare(b));
  }, [all]);

  const predicates = useMemo(
    () => [...new Set(all.map((r) => r.rel_type))].sort(),
    [all],
  );

  const relationships = useMemo(
    () =>
      all.filter((rel) => {
        if (predicateFilter !== "all" && rel.rel_type !== predicateFilter)
          return false;
        if (typeFilter !== "all") {
          const touches =
            rel.source.type === typeFilter || rel.target.type === typeFilter;
          if (!touches) return false;
        }
        return true;
      }),
    [all, typeFilter, predicateFilter],
  );

  const links = useMemo(() => toLinks(relationships), [relationships]);
  const { nodes, edges } = useMemo(
    () => buildGraph(links, focus?.id ?? null),
    [links, focus],
  );
  /** Look the full record back up by the key the graph uses. */
  const recordFor = (key: string) =>
    relationships.find(
      (r) => r.source.id + "|" + r.rel_type + "|" + r.target.id === key,
    );

  const node = nodes.find((n) => n.id === selectedNode);
  const edge = edges.find((e) => e.key === selectedEdge);
  const nodeEdges = edges.filter(
    (e) => e.source === selectedNode || e.target === selectedNode,
  );

  async function runSearch(q: string) {
    searchAbort.current?.abort();
    const controller = new AbortController();
    searchAbort.current = controller;
    setSearching(true);
    setFailure(null);
    try {
      const result = await searchEntities(q, controller.signal);
      if (controller.signal.aborted) return;
      if (isFailure(result)) {
        setFailure(result);
        setResults(null);
      } else {
        setResults(result.entities);
        // One unambiguous hit goes straight to the graph.
        if (result.entities.length === 1) void load(result.entities[0]);
      }
    } catch {
      return;
    } finally {
      if (!controller.signal.aborted) setSearching(false);
    }
  }

  async function load(entity: EntityHit) {
    graphAbort.current?.abort();
    const controller = new AbortController();
    graphAbort.current = controller;
    setFocus(entity);
    setSelectedNode(entity.id);
    setSelectedEdge(null);
    setTypeFilter("all");
    setPredicateFilter("all");
    setLoadingGraph(true);
    setGraphFailure(null);
    setNeighbours(null);
    try {
      const result = await entityNeighbourhood(entity.id, controller.signal);
      if (controller.signal.aborted) return;
      if (isFailure(result)) setGraphFailure(result);
      else setNeighbours(result);
    } catch {
      return;
    } finally {
      if (!controller.signal.aborted) setLoadingGraph(false);
    }
  }

  /** Expand re-centres on a node already in the graph. */
  function expand(id: string) {
    const known = nodes.find((n) => n.id === id);
    if (!known || id === focus?.id) return;
    void load({
      id,
      name: known.name,
      type: known.type,
      aliases: [],
      description: null,
      document_count: null,
    });
  }

  return (
    <div className="page-inner explorer">
      <header className="page-header">
        <h1>Knowledge Explorer</h1>
        <p className="lede">
          Search the graph and follow what connects to what. Every
          relationship shown was returned by the API.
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
        <div className="composer-suggestions">
          <span className="muted tiny">Try</span>
          {["Redwood", "origin-mapper", "Authentication"].map((term) => (
            <button
              key={term}
              type="button"
              className="chip-button"
              onClick={() => {
                setQuery(term);
                void runSearch(term);
              }}
            >
              {term}
            </button>
          ))}
        </div>
      </form>

      {failure ? <ErrorPanel failure={failure} /> : null}

      <div className="explorer-layout">
        <section className="panel explorer-results">
          <div className="panel-head">
            <h2>Results</h2>
            {results ? <span className="muted tiny">{results.length}</span> : null}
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
                  className={`result-row${focus?.id === entity.id ? " selected" : ""}`}
                  aria-pressed={focus?.id === entity.id}
                  onClick={() => void load(entity)}
                >
                  <span className="result-name">{entity.name}</span>
                  <span className="result-row-meta">
                    {entity.type ? (
                      <span className={`type-tag ${typeClass(entity.type)}`}>
                        {entity.type}
                      </span>
                    ) : null}
                    {entity.document_count !== null ? (
                      <span className="muted tiny">
                        {entity.document_count} doc
                        {entity.document_count === 1 ? "" : "s"}
                      </span>
                    ) : null}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>

        <section className="panel explorer-canvas">
          <div className="panel-head">
            <h2>
              {focus ? `Neighbourhood of ${focus.name}` : "Neighbourhood"}
            </h2>
            {all.length > 0 ? (
              <div className="graph-filters">
                <label className="sr-only" htmlFor="type-filter">
                  Filter by entity type
                </label>
                <select
                  id="type-filter"
                  value={typeFilter}
                  onChange={(event) => setTypeFilter(event.target.value)}
                >
                  <option value="all">All entity types</option>
                  {entityTypes.map((type) => (
                    <option key={type} value={type}>
                      {type}
                    </option>
                  ))}
                </select>
                <label className="sr-only" htmlFor="predicate-filter">
                  Filter by relationship
                </label>
                <select
                  id="predicate-filter"
                  value={predicateFilter}
                  onChange={(event) => setPredicateFilter(event.target.value)}
                >
                  <option value="all">All relationships</option>
                  {predicates.map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </select>
              </div>
            ) : null}
          </div>

          {graphFailure ? (
            <ErrorPanel failure={graphFailure} />
          ) : loadingGraph ? (
            <div className="graph-loading">
              <Skeleton lines={6} />
              <p className="muted small">Loading the neighbourhood…</p>
            </div>
          ) : !focus ? (
            <EmptyState
              glyph="◇"
              title="Nothing selected yet"
              body="Search for an entity and pick a result. Its one-hop neighbourhood will be drawn here."
            />
          ) : relationships.length === 0 && all.length > 0 ? (
            <EmptyState
              glyph="◌"
              title="No relationships match these filters"
              body="Clear the entity-type or relationship filter to see the full neighbourhood again."
            />
          ) : (
            <>
              <EntityGraph
                relationships={links}
                focusId={focus.id}
                selectedNode={selectedNode}
                selectedEdge={selectedEdge}
                onSelectNode={(id) => {
                  setSelectedNode(id);
                  setSelectedEdge(null);
                }}
                onSelectEdge={(key) => {
                  setSelectedEdge(key);
                  setSelectedNode(null);
                }}
                onExpand={expand}
              />

              {edges.length > 0 ? (
                <details className="graph-alt">
                  <summary>
                    Relationships as a list ({edges.length})
                  </summary>
                  <ul className="neighbour-list">
                    {edges.map((e) => (
                      <li key={e.key}>
                        <button
                          type="button"
                          className="neighbour-row"
                          aria-pressed={selectedEdge === e.key}
                          onClick={() => {
                            setSelectedEdge(e.key);
                            setSelectedNode(null);
                          }}
                        >
                          <span className="neighbour-line">
                            <strong>{e.link.source.name}</strong>
                            <span className="predicate">{e.relType}</span>
                            <strong>{e.link.target.name}</strong>
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </details>
              ) : null}
            </>
          )}
        </section>

        <aside className="panel explorer-inspector">
          {edge ? (
            <RelationshipDetail record={recordFor(edge.key)} edgeKey={edge.key} />
          ) : node ? (
            <EntityDetail
              name={node.name}
              type={node.type}
              id={node.id}
              isFocus={node.focus}
              profile={focus?.id === node.id ? focus : null}
              connections={nodeEdges.map((e) => ({
                key: e.key,
                other:
                  e.source === node.id ? e.link.target.name : e.link.source.name,
                predicate: e.relType,
                outgoing: e.source === node.id,
              }))}
              onExpand={() => expand(node.id)}
            />
          ) : (
            <>
              <div className="panel-head">
                <h2>Inspector</h2>
              </div>
              <p className="muted small">
                Select a node or a relationship in the graph. Node details and
                the exact evidence behind a relationship appear here.
              </p>
            </>
          )}
        </aside>
      </div>
    </div>
  );
}

function EntityDetail({
  name,
  type,
  id,
  isFocus,
  profile,
  connections,
  onExpand,
}: {
  name: string;
  type: string | null;
  id: string;
  isFocus: boolean;
  profile: EntityHit | null;
  connections: {
    key: string;
    other: string;
    predicate: string;
    outgoing: boolean;
  }[];
  onExpand: () => void;
}) {
  return (
    <>
      <div className="panel-head">
        <h2>Entity</h2>
        {!isFocus ? (
          <button type="button" className="secondary small-button" onClick={onExpand}>
            Expand ↗
          </button>
        ) : null}
      </div>

      <h3 className="entity-name">
        <span className={`entity-dot ${typeClass(type)}`} aria-hidden="true" />
        {name}
      </h3>

      <dl className="facts tight">
        <div>
          <dt>Type</dt>
          <dd>{type ?? "not recorded"}</dd>
        </div>
        <div>
          <dt>Entity ID</dt>
          <dd>
            <code>{id}</code>
            <CopyButton value={id} label="entity id" />
          </dd>
        </div>
        {profile?.document_count !== null && profile ? (
          <div>
            <dt>Documents</dt>
            <dd>{profile.document_count}</dd>
          </div>
        ) : null}
        {profile && profile.aliases.length > 0 ? (
          <div>
            <dt>Aliases</dt>
            <dd>{profile.aliases.join(", ")}</dd>
          </div>
        ) : null}
      </dl>

      {profile?.description ? (
        <>
          <h3 className="sub">Description</h3>
          <p className="small">{profile.description}</p>
          <p className="muted tiny">
            Generated during extraction. This is not a source quotation.
          </p>
        </>
      ) : null}

      <h3 className="sub">Connected entities ({connections.length})</h3>
      {connections.length === 0 ? (
        <p className="muted small">No connections in the loaded neighbourhood.</p>
      ) : (
        <ul className="connection-list">
          {connections.map((c) => (
            <li key={c.key}>
              <span className="conn-dir" aria-hidden="true">
                {c.outgoing ? "→" : "←"}
              </span>
              <span className="predicate">{c.predicate}</span>
              <span className="conn-name">{c.other}</span>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
function RelationshipDetail({
  record,
  edgeKey,
}: {
  record?: ContextRelationship;
  edgeKey: string;
}) {
  if (!record) {
    return (
      <>
        <div className="panel-head">
          <h2>Relationship</h2>
        </div>
        <p className="muted small">
          This edge is no longer in the loaded neighbourhood.
        </p>
      </>
    );
  }

  const title = record.provenance?.document_titles?.[0] ?? null;
  const grounded = record.source_grounded && record.target_grounded;

  return (
    <>
      <div className="panel-head">
        <h2>Relationship</h2>
      </div>

      <p className="edge-statement">
        <strong>{record.source.name}</strong>
        <span className="predicate">{record.rel_type}</span>
        <strong>{record.target.name}</strong>
      </p>

      <dl className="facts tight">
        <div>
          <dt>Direction</dt>
          <dd className="small">
            {record.source.name} to {record.target.name}, as stated by the
            source
          </dd>
        </div>
        <div>
          <dt>Evidence level</dt>
          <dd>
            <code>{record.evidence_level}</code>
          </dd>
        </div>
        <div>
          <dt>Predicate check</dt>
          <dd>
            <span className="status-badge muted">
              <span className="status-dot" aria-hidden="true" />
              Not reported for context edges
            </span>
          </dd>
        </div>
        <div>
          <dt>Impact eligible</dt>
          <dd>
            <span
              className={
                record.supports_impact_claim
                  ? "status-badge ok"
                  : "status-badge muted"
              }
            >
              <span className="status-dot" aria-hidden="true" />
              {record.supports_impact_claim ? "Yes" : "No"}
            </span>
          </dd>
        </div>
        <div>
          <dt>Endpoints grounded</dt>
          <dd>
            <span
              className={grounded ? "status-badge ok" : "status-badge warn"}
            >
              <span className="status-dot" aria-hidden="true" />
              {grounded ? "Both" : "Not both"}
            </span>
          </dd>
        </div>
        <div>
          <dt>Human reviewed</dt>
          <dd>
            <span className="status-badge muted">
              <span className="status-dot" aria-hidden="true" />
              No
            </span>
          </dd>
        </div>
      </dl>

      <h3 className="sub">Source passage</h3>
      {record.source_quote ? (
        <blockquote className="quote">{record.source_quote}</blockquote>
      ) : (
        <p className="no-evidence">
          No source passage is stored for this relationship. The graph
          records the edge and its document, but no sentence was persisted
          for it.
        </p>
      )}

      {record.evidence_reasons.length > 0 ? (
        <>
          <h3 className="sub">How it is graded</h3>
          <ul className="limitation-list">
            {record.evidence_reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </>
      ) : null}

      <dl className="facts tight">
        {title ? (
          <div>
            <dt>Document</dt>
            <dd>{title}</dd>
          </div>
        ) : null}
        {record.quote_chunk_id ? (
          <div>
            <dt>Chunk ID</dt>
            <dd>
              <code>{record.quote_chunk_id}</code>
              <CopyButton value={record.quote_chunk_id} label="chunk id" />
            </dd>
          </div>
        ) : null}
        <div>
          <dt>Edge</dt>
          <dd>
            <code>{edgeKey}</code>
            <CopyButton value={edgeKey} label="edge key" />
          </dd>
        </div>
      </dl>

      <p className="warning-line">
        Extracted by a model and not independently human-reviewed.
      </p>
    </>
  );
}
