import { useState } from "react";
import { edgeKey } from "./ImpactGraph";
import type { EdgeEvidence, ImpactPath, Relationship } from "../types";

/** Copies real text. Never rendered for a value we do not have. */
export function CopyButton({ value, label }: { value: string; label: string }) {
  const [copied, setCopied] = useState(false);
  const [failed, setFailed] = useState(false);

  return (
    <button
      type="button"
      className="copy"
      aria-label={`Copy ${label}`}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value);
          setCopied(true);
          setFailed(false);
          window.setTimeout(() => setCopied(false), 1400);
        } catch {
          // Clipboard access can be refused; say so rather than
          // showing a success state for something that did not happen.
          setFailed(true);
        }
      }}
    >
      {failed ? "copy failed" : copied ? "copied" : "copy"}
    </button>
  );
}

const CLAIM_LABEL: Record<string, string> = {
  source_backed: "Source-backed",
  inferred_hypothesis: "Inferred hypothesis",
  insufficient_evidence: "Insufficient evidence",
};

function claimClass(status?: string | null) {
  if (status === "source_backed") return "chip chip-ok";
  if (status === "inferred_hypothesis") return "chip chip-warn";
  return "chip chip-muted";
}

/**
 * The ordered, accessible equivalent of the graph.
 *
 * Required by the spec, not a fallback: selecting a path here and
 * clicking it on the canvas must select the same thing, and a
 * keyboard or screen-reader user gets the whole result without the
 * SVG.
 */
export function PathList({
  paths,
  selected,
  onSelect,
}: {
  paths: ImpactPath[];
  selected: number | null;
  onSelect: (index: number | null) => void;
}) {
  if (paths.length === 0) return null;

  return (
    <section className="panel">
      <h2>Paths ({paths.length})</h2>
      <ul className="path-list">
        {paths.map((path, index) => {
          const chain = path.entities.map((e) => e.name).join(" → ");
          const hops = path.relationships.length;
          const isSelected = selected === index;
          return (
            <li key={index}>
              <button
                type="button"
                className={isSelected ? "path-card selected" : "path-card"}
                aria-pressed={isSelected}
                onClick={() => onSelect(isSelected ? null : index)}
              >
                <span className="path-chain">{chain}</span>
                <span className="path-meta">
                  <span className={claimClass(path.claim_status)}>
                    {CLAIM_LABEL[path.claim_status ?? ""] ??
                      path.claim_status ??
                      "unlabelled"}
                  </span>
                  <span className="muted">
                    {hops} hop{hops === 1 ? "" : "s"}
                  </span>
                  {path.contains_unverified_edges ? (
                    <span className="chip chip-warn">
                      contains unverified edges
                    </span>
                  ) : null}
                  {!path.supports_impact_claim ? (
                    <span className="chip chip-muted">
                      not an impact candidate
                    </span>
                  ) : null}
                </span>
                {path.caveat ? (
                  <span className="path-caveat">{path.caveat}</span>
                ) : null}
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/**
 * What one edge claims, and on what basis.
 *
 * The three questions are kept apart on purpose, because conflating
 * them is the failure this project is built against:
 *
 *  1. Does a source passage exist for this edge?
 *  2. Did the validator accept the sentence as asserting the predicate?
 *  3. Is the edge eligible to carry an impact claim under the policy?
 *
 * None of the three is human review, and the panel says so.
 */
export function RelationshipInspector({
  rel,
  evidence,
}: {
  rel: Relationship;
  evidence?: EdgeEvidence;
}) {
  const [open, setOpen] = useState(false);

  return (
    <section className="panel">
      <h2>Selected relationship</h2>

      <p className="rel-statement">
        <strong>{rel.source.name}</strong>
        {rel.source.type ? (
          <span className="muted"> ({rel.source.type})</span>
        ) : null}{" "}
        <span className="rel-predicate">{rel.rel_type}</span>{" "}
        <strong>{rel.target.name}</strong>
        {rel.target.type ? (
          <span className="muted"> ({rel.target.type})</span>
        ) : null}
      </p>

      <dl className="rel-facts">
        <div>
          <dt>Source passage</dt>
          <dd>
            {evidence?.passage || rel.evidence_passage ? (
              <span className="chip chip-ok">present</span>
            ) : (
              <span className="chip chip-muted">none recorded</span>
            )}
          </dd>
        </div>
        <div>
          <dt>Predicate checked by validator</dt>
          <dd>
            {rel.predicate_verified ? (
              <span className="chip chip-ok">verified</span>
            ) : (
              <span className="chip chip-warn">not verified</span>
            )}
          </dd>
        </div>
        <div>
          <dt>Impact eligible under active policy</dt>
          <dd>
            {rel.supports_impact_claim ? (
              <span className="chip chip-ok">yes</span>
            ) : (
              <span className="chip chip-muted">no</span>
            )}
          </dd>
        </div>
        <div>
          <dt>Human reviewed</dt>
          <dd>
            <span className="chip chip-muted">no</span>
          </dd>
        </div>
      </dl>

      <p className="muted small">
        Machine-validated against a single sentence. That is not human
        review, and it does not guarantee a change here causes an
        outage.
      </p>

      <button
        type="button"
        className="disclosure"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        {open ? "Hide" : "Show"} technical details
      </button>
      {open ? (
        <dl className="rel-technical">
          <div>
            <dt>Source id</dt>
            <dd>
              <code>{rel.source.id}</code>
              <CopyButton value={rel.source.id} label="source id" />
            </dd>
          </div>
          <div>
            <dt>Target id</dt>
            <dd>
              <code>{rel.target.id}</code>
              <CopyButton value={rel.target.id} label="target id" />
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
              <dd className="reason">{rel.predicate_reason}</dd>
            </div>
          ) : null}
        </dl>
      ) : null}
    </section>
  );
}

/**
 * The exact persisted passage for one edge.
 *
 * Joined by `evidence_id`, never by array position -- the same edge
 * can appear in several paths and the orders do not correspond. The
 * generated `fact` string is deliberately not rendered here or
 * anywhere: Phase G measured 0 of 186 as verbatim source text, so
 * showing it as a quotation would be the exact dishonesty this panel
 * exists to prevent.
 */
export function EvidencePanel({
  rel,
  evidence,
}: {
  rel: Relationship;
  evidence?: EdgeEvidence;
}) {
  const passage = evidence?.passage ?? rel.evidence_passage ?? null;
  const chunkId = evidence?.chunk_id ?? rel.evidence_chunk_id ?? null;
  const title =
    evidence?.document_titles?.[0] ?? rel.evidence_document_title ?? null;
  const sourceType = evidence?.source_types?.[0] ?? null;
  const evidenceId = rel.evidence_id ?? evidence?.evidence_id ?? null;

  return (
    <section className="panel evidence-panel">
      <h2>Source evidence</h2>

      {passage ? (
        <blockquote className="passage">{passage}</blockquote>
      ) : (
        <p className="no-evidence">
          No source passage is recorded for this edge. That is different
          from an empty quotation: nothing was stored to show.
        </p>
      )}

      <dl className="evidence-meta">
        {title ? (
          <div>
            <dt>Document</dt>
            <dd>
              {title}
              {sourceType ? <span className="muted"> · {sourceType}</span> : null}
            </dd>
          </div>
        ) : null}
        {chunkId ? (
          <div>
            <dt>Chunk</dt>
            <dd>
              <code>{chunkId}</code>
              <CopyButton value={chunkId} label="chunk id" />
            </dd>
          </div>
        ) : null}
        {evidenceId ? (
          <div>
            <dt>Evidence</dt>
            <dd>
              <code>{evidenceId}</code>
              <CopyButton value={evidenceId} label="evidence id" />
            </dd>
          </div>
        ) : null}
        {passage ? (
          <div>
            <dt>Quotation</dt>
            <dd>
              <CopyButton value={passage} label="passage" />
            </dd>
          </div>
        ) : null}
      </dl>

      <p className="muted small">
        This passage supports this hop only. A quote on one edge says
        nothing about the others.
      </p>
    </section>
  );
}

/** Find the evidence record for an edge, by id. Never by position. */
export function evidenceFor(
  rel: Relationship,
  pool: EdgeEvidence[],
): EdgeEvidence | undefined {
  if (!rel.evidence_id) return undefined;
  return pool.find((item) => item.evidence_id === rel.evidence_id);
}

export function findRelationship(
  paths: ImpactPath[],
  key: string | null,
): Relationship | undefined {
  if (!key) return undefined;
  for (const path of paths) {
    for (const rel of path.relationships) {
      if (edgeKey(rel) === key) return rel;
    }
  }
  return undefined;
}
