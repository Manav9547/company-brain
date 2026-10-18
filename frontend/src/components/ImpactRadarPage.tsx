import { useState } from "react";
import { ImpactGraph, edgeKey } from "./ImpactGraph";
import {
  CopyButton,
  evidenceFor,
  findRelationship,
} from "./InvestigationPanels";
import {
  ANSWER_LABEL,
  CLAIM_LABEL,
  EmptyState,
  ErrorPanel,
  InvestigationComposer,
  Skeleton,
  StatusBadge,
  claimTone,
} from "./shared";
import { PolicyBadge } from "./AppShell";
import type { Page } from "./AppShell";
import type { EdgeEvidence, HealthResponse, Relationship } from "../types";
import type { Investigation } from "../useInvestigation";

const EXAMPLES = [
  "What could break if we change origin-mapper?",
  "What depends on Redwood API?",
  "What could break if we change Authentication?",
];

type Tab = "summary" | "path" | "evidence" | "limitations" | "diagnostics";

/**
 * The signature screen: graph workspace, right inspector, bottom path
 * tray, evidence drawer.
 *
 * The graph is a hand-laid SVG rather than a library. The spec warns
 * against writing a renderer against a deadline; this one already
 * exists and is tested, so adopting a dependency now would be the
 * riskier move, not the safer one.
 */
export function ImpactRadarPage({
  health,
  investigation,
  onNavigate,
}: {
  health: HealthResponse | null;
  investigation: Investigation;
  onNavigate: (page: Page) => void;
}) {
  const [tab, setTab] = useState<Tab>("summary");
  const [trayOpen, setTrayOpen] = useState(true);
  const {
    question,
    setQuestion,
    response,
    failure,
    loading,
    selectedPath,
    setSelectedPath,
    selectedEdge,
    setSelectedEdge,
    run,
  } = investigation;

  const paths = response?.impact_paths ?? [];
  const pool = response?.edge_evidence ?? [];
  const rel = findRelationship(paths, selectedEdge);
  const active = selectedPath !== null ? paths[selectedPath] : undefined;
  const meta = response ? ANSWER_LABEL[response.answer_status] : null;

  function selectEdge(key: string) {
    setSelectedEdge(key);
    setTab("evidence");
    // Selecting an edge also selects the path it belongs to, so the
    // graph highlight and the tray agree.
    const index = paths.findIndex((p) =>
      p.relationships.some((r) => edgeKey(r) === key),
    );
    if (index >= 0) setSelectedPath(index);
  }

  return (
    <div className="page-inner radar">
      <header className="page-header radar-header">
        <div>
          <h1>Impact Radar</h1>
          <p className="lede">
            Investigate the downstream impact of a change across connected
            systems.
          </p>
        </div>
        <PolicyBadge health={health} />
      </header>

      <InvestigationComposer
        question={question}
        onQuestionChange={setQuestion}
        onSubmit={(q) => void run(q)}
        loading={loading}
        examples={EXAMPLES}
        id="radar-question"
      />

      <div aria-live="polite">
        {loading ? (
          <section className="panel">
            <p className="loading-text">
              <span className="spinner" aria-hidden="true" /> Tracing
              dependencies and checking evidence…
            </p>
            <Skeleton lines={4} />
          </section>
        ) : null}

        {failure ? (
          <ErrorPanel
            failure={failure}
            onRetry={question ? () => void run(question) : undefined}
          />
        ) : null}
      </div>

      {response && meta ? (
        <>
          <section className={`panel banner tone-${meta.tone}`}>
            <div className="banner-head">
              <StatusBadge status={response.answer_status} />
              {response.resolved_entity ? (
                <span className="muted small">
                  Resolved to <strong>{response.resolved_entity.name}</strong>
                  {response.resolved_entity.type
                    ? ` · ${response.resolved_entity.type}`
                    : ""}
                </span>
              ) : null}
              {paths.length > 0 ? (
                <button
                  type="button"
                  className="secondary small-button"
                  onClick={() => onNavigate("report")}
                >
                  Open report ↗
                </button>
              ) : null}
            </div>
            <p>{meta.detail}</p>

            {response.ambiguities.length > 0 ? (
              <div className="ambiguity-panel">
                <h3>Entity identity needs review</h3>
                <p className="small">
                  Several entities may match this mention. They were not
                  merged automatically, and no impact path is asserted from
                  the ambiguity.
                </p>
                <ul className="candidates">
                  {response.ambiguities.map((c) => (
                    <li key={c.id}>
                      <strong>{c.name}</strong>
                      {c.type ? <span className="muted"> · {c.type}</span> : null}
                      <code className="tiny">{c.id}</code>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </section>

          {paths.length === 0 ? (
            <section className="panel">
              <EmptyState
                glyph="◌"
                title="No supported path found"
                body="The active policy or the available evidence did not support a dependency chain for this question. That is a result, not a failure."
              />
            </section>
          ) : (
            <>
              <div className="workspace">
                <div className="workspace-graph panel">
                  <div className="panel-head">
                    <h2>Dependency topology</h2>
                  </div>
                  <ImpactGraph
                    paths={paths}
                    selectedPath={selectedPath}
                    selectedEdge={selectedEdge}
                    onSelectEdge={selectEdge}
                    onSelectNode={(id) => {
                      const index = paths.findIndex((p) =>
                        p.entities.some((e) => e.id === id),
                      );
                      setSelectedPath(index >= 0 ? index : null);
                    }}
                  />
                </div>

                <aside className="workspace-inspector panel">
                  <div className="panel-head">
                    <h2>Investigation</h2>
                  </div>
                  <div className="tabs" role="tablist">
                    {(
                      [
                        "summary",
                        "path",
                        "evidence",
                        "limitations",
                        "diagnostics",
                      ] as Tab[]
                    ).map((id) => (
                      <button
                        key={id}
                        type="button"
                        role="tab"
                        aria-selected={tab === id}
                        className={tab === id ? "tab active" : "tab"}
                        onClick={() => setTab(id)}
                      >
                        {id[0].toUpperCase() + id.slice(1)}
                      </button>
                    ))}
                  </div>

                  <div className="tab-body">
                    {tab === "summary" ? (
                      <SummaryTab
                        pathCount={paths.length}
                        active={active}
                        limitationCount={response.limitations.length}
                        onSeeLimitations={() => setTab("limitations")}
                      />
                    ) : null}
                    {tab === "limitations" ? (
                      <LimitationsTab
                        limitations={response.limitations}
                        caveat={active?.caveat ?? null}
                      />
                    ) : null}
                    {tab === "path" ? (
                      <PathTab active={active} />
                    ) : null}
                    {tab === "evidence" ? (
                      <EvidenceTab rel={rel} pool={pool} />
                    ) : null}
                    {tab === "diagnostics" ? (
                      <DiagnosticsTab rel={rel} response={response} />
                    ) : null}
                  </div>
                </aside>
              </div>

              <section className={`path-tray panel${trayOpen ? "" : " closed"}`}>
                <button
                  type="button"
                  className="tray-head"
                  aria-expanded={trayOpen}
                  onClick={() => setTrayOpen((v) => !v)}
                >
                  <span>
                    Paths
                    <span className="muted">
                      {" "}
                      · {paths.length} returned
                      {selectedPath !== null
                        ? ` · ${String(selectedPath + 1).padStart(2, "0")} selected`
                        : ""}
                    </span>
                  </span>
                  <span aria-hidden="true">{trayOpen ? "▾" : "▴"}</span>
                </button>
                {trayOpen ? (
                  <ul className="tray-list">
                    {paths.map((path, index) => (
                      <li key={index}>
                        <button
                          type="button"
                          className={`tray-item${selectedPath === index ? " selected" : ""}`}
                          aria-pressed={selectedPath === index}
                          onClick={() =>
                            setSelectedPath(selectedPath === index ? null : index)
                          }
                        >
                          <span className="tray-n">
                            {String(index + 1).padStart(2, "0")}
                          </span>
                          <span className="tray-chain">
                            {path.entities.map((e) => e.name).join(" → ")}
                          </span>
                          <span className="tray-meta">
                            <span className="muted tiny">
                              {path.relationships.length} hop
                              {path.relationships.length === 1 ? "" : "s"}
                            </span>
                            <span
                              className={`status-badge ${claimTone(path.claim_status)}`}
                            >
                              <span className="status-dot" aria-hidden="true" />
                              {CLAIM_LABEL[path.claim_status ?? ""] ??
                                path.claim_status ??
                                "unlabelled"}
                            </span>
                            {path.contains_unverified_edges ? (
                              <span className="status-badge warn">
                                <span className="status-dot" aria-hidden="true" />
                                Predicate not verified
                              </span>
                            ) : null}
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : null}
              </section>
            </>
          )}
        </>
      ) : null}
    </div>
  );
}

function SummaryTab({
  pathCount,
  active,
  limitationCount,
  onSeeLimitations,
}: {
  pathCount: number;
  active?: {
    relationships: Relationship[];
    claim_status?: string | null;
    caveat?: string | null;
  };
  limitationCount: number;
  onSeeLimitations: () => void;
}) {
  return (
    <>
      <dl className="facts">
        <div>
          <dt>Paths returned</dt>
          <dd>{pathCount}</dd>
        </div>
        {active ? (
          <>
            <div>
              <dt>Selected path hops</dt>
              <dd>{active.relationships.length}</dd>
            </div>
            <div>
              <dt>Claim status</dt>
              <dd>
                <span className={`status-badge ${claimTone(active.claim_status)}`}>
                  <span className="status-dot" aria-hidden="true" />
                  {CLAIM_LABEL[active.claim_status ?? ""] ??
                    active.claim_status ??
                    "unlabelled"}
                </span>
              </dd>
            </div>
          </>
        ) : null}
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

      {active?.caveat ? <p className="caveat-line">{active.caveat}</p> : null}

      {limitationCount > 0 ? (
        <button type="button" className="disclosure" onClick={onSeeLimitations}>
          {limitationCount} limitation{limitationCount === 1 ? "" : "s"} apply
          to this result
        </button>
      ) : null}
    </>
  );
}

/**
 * Limitations in full.
 *
 * Their own tab because they are long sentences and were the tallest
 * thing in Summary -- which is what pushed the panel past the
 * viewport and left them unreadable. Nothing here is truncated.
 */
function LimitationsTab({
  limitations,
  caveat,
}: {
  limitations: string[];
  caveat: string | null;
}) {
  if (limitations.length === 0 && !caveat) {
    return (
      <p className="muted small">
        No limitations were reported for this result. That is the API
        saying nothing, not a guarantee.
      </p>
    );
  }
  return (
    <>
      {caveat ? (
        <>
          <h3 className="sub">Caveat on the selected path</h3>
          <p className="caveat-line">{caveat}</p>
        </>
      ) : null}
      {limitations.length > 0 ? (
        <>
          <h3 className="sub">Applies to this investigation</h3>
          <ul className="limitation-list">
            {limitations.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </>
      ) : null}
    </>
  );
}

function PathTab({
  active,
}: {
  active?: { entities: { id: string; name: string; type?: string | null }[]; relationships: Relationship[] };
}) {
  if (!active) {
    return (
      <p className="muted small">
        Select a path in the tray below, or a node on the graph.
      </p>
    );
  }
  const text = active.entities
    .map((e, i) =>
      i < active.relationships.length
        ? `${e.name} -[${active.relationships[i].rel_type}]->`
        : e.name,
    )
    .join(" ");

  return (
    <>
      <ol className="hop-chain">
        {active.entities.map((entity, index) => (
          <li key={entity.id}>
            <span className="hop-entity">
              {entity.name}
              {entity.type ? (
                <span className="hop-type">{entity.type}</span>
              ) : null}
            </span>
            {index < active.relationships.length ? (
              <span
                className={`hop-arrow${
                  active.relationships[index].predicate_verified
                    ? ""
                    : " unverified"
                }`}
              >
                {active.relationships[index].rel_type}
                {active.relationships[index].predicate_verified ? "" : " ⚠"}
              </span>
            ) : null}
          </li>
        ))}
      </ol>
      <CopyButton value={text} label="path" />
    </>
  );
}

function EvidenceTab({
  rel,
  pool,
}: {
  rel?: Relationship;
  pool: EdgeEvidence[];
}) {
  if (!rel) {
    return (
      <p className="muted small">
        Click an edge on the graph to read the exact sentence that
        relationship rests on.
      </p>
    );
  }
  const evidence = evidenceFor(rel, pool);
  const passage = evidence?.passage ?? rel.evidence_passage ?? null;
  const chunkId = evidence?.chunk_id ?? rel.evidence_chunk_id ?? null;
  const title =
    evidence?.document_titles?.[0] ?? rel.evidence_document_title ?? null;
  const sourceType = evidence?.source_types?.[0] ?? null;

  return (
    <>
      <p className="edge-statement">
        <strong>{rel.source.name}</strong>
        <span className="predicate">{rel.rel_type}</span>
        <strong>{rel.target.name}</strong>
      </p>

      <dl className="facts">
        <div>
          <dt>Predicate status</dt>
          <dd>
            <span
              className={`status-badge ${rel.predicate_verified ? "ok" : "warn"}`}
            >
              <span className="status-dot" aria-hidden="true" />
              {rel.predicate_verified
                ? "Supported by validator"
                : "Predicate not verified"}
            </span>
          </dd>
        </div>
        <div>
          <dt>Impact eligibility</dt>
          <dd>
            <span
              className={`status-badge ${rel.supports_impact_claim ? "ok" : "muted"}`}
            >
              <span className="status-dot" aria-hidden="true" />
              {rel.supports_impact_claim
                ? "Eligible under active policy"
                : "Not eligible"}
            </span>
          </dd>
        </div>
      </dl>

      <h3 className="sub">Source passage</h3>
      {passage ? (
        <blockquote className="quote">{passage}</blockquote>
      ) : (
        <p className="no-evidence">
          No source passage is available for this relationship. That is not
          the same as an empty quotation — nothing was stored to show.
        </p>
      )}

      <dl className="facts tight">
        {title ? (
          <div>
            <dt>Source</dt>
            <dd>
              {title}
              {sourceType ? <span className="muted"> · {sourceType}</span> : null}
            </dd>
          </div>
        ) : null}
        {chunkId ? (
          <div>
            <dt>Chunk ID</dt>
            <dd>
              <code>{chunkId}</code>
              <CopyButton value={chunkId} label="chunk id" />
            </dd>
          </div>
        ) : null}
        {rel.evidence_id ? (
          <div>
            <dt>Evidence ID</dt>
            <dd>
              <code>{rel.evidence_id}</code>
              <CopyButton value={rel.evidence_id} label="evidence id" />
            </dd>
          </div>
        ) : null}
      </dl>

      <p className="warning-line">
        ⚠ Machine-validated against one sentence; not independently
        human-reviewed.
      </p>
    </>
  );
}

function DiagnosticsTab({
  rel,
  response,
}: {
  rel?: Relationship;
  response: { mode_used: string; routing_reason: string };
}) {
  return (
    <dl className="facts tight">
      <div>
        <dt>Mode used</dt>
        <dd>
          <code>{response.mode_used}</code>
        </dd>
      </div>
      <div>
        <dt>Routing reason</dt>
        <dd className="small">{response.routing_reason}</dd>
      </div>
      {rel ? (
        <>
          <div>
            <dt>Source id</dt>
            <dd>
              <code>{rel.source.id}</code>
            </dd>
          </div>
          <div>
            <dt>Target id</dt>
            <dd>
              <code>{rel.target.id}</code>
            </dd>
          </div>
          <div>
            <dt>Verification status</dt>
            <dd>
              <code>{rel.verification_status}</code>
            </dd>
          </div>
          {rel.predicate_status ? (
            <div>
              <dt>Predicate status</dt>
              <dd>
                <code>{rel.predicate_status}</code>
              </dd>
            </div>
          ) : null}
          {rel.predicate_reason ? (
            <div>
              <dt>Validator reasoning</dt>
              <dd className="small">{rel.predicate_reason}</dd>
            </div>
          ) : null}
        </>
      ) : (
        <div>
          <dt>Edge</dt>
          <dd className="muted small">None selected</dd>
        </div>
      )}
    </dl>
  );
}
