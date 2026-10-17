import { useRef, useState } from "react";
import { investigate, isFailure } from "./api";
import type {
  ApiFailure,
  ImpactPath,
  InvestigationResponse,
  Relationship,
} from "./types";

const EXAMPLES = [
  "What depends on Origin-mapper?",
  "What could break if we change Authentication?",
];

/** Plain-language gloss for the backend's own status values. */
const ANSWER_STATUS: Record<string, { label: string; detail: string }> = {
  answered: {
    label: "Answered",
    detail: "At least one supported impact path was found.",
  },
  partial: {
    label: "Partial",
    detail:
      "Some paths were found, but not every one is fully supported by source evidence.",
  },
  abstained: {
    label: "Abstained",
    detail:
      "The system declined to answer rather than guess. No eligible path was found.",
  },
  insufficient_evidence: {
    label: "Insufficient evidence",
    detail:
      "The target is known, but no path can be supported from the source documents.",
  },
};

function PathStatus({ path }: { path: ImpactPath }) {
  const claim = path.claim_status ?? "unknown";
  const verified = path.relationships.filter((r) => r.predicate_verified).length;
  const total = path.relationships.length;
  return (
    <div className="path-status">
      <span className={`chip chip-${claim}`}>{claim.replace(/_/g, " ")}</span>
      <span className="chip chip-muted">
        {verified} of {total} edge{total === 1 ? "" : "s"} predicate-verified
      </span>
      {path.contains_unverified_edges ? (
        <span className="chip chip-warn">contains unverified edges</span>
      ) : null}
    </div>
  );
}

function EdgeCard({ rel }: { rel: Relationship }) {
  return (
    <li className="edge">
      <div className="edge-head">
        <span className="entity">{rel.source.name}</span>
        <span className="predicate" aria-label={`relationship ${rel.rel_type}`}>
          —{rel.rel_type}→
        </span>
        <span className="entity">{rel.target.name}</span>
      </div>

      <div className="edge-chips">
        <span
          className={rel.predicate_verified ? "chip chip-ok" : "chip chip-warn"}
        >
          {rel.predicate_verified
            ? "predicate verified"
            : "predicate not verified"}
        </span>
        <span className="chip chip-muted">{rel.verification_status}</span>
      </div>

      <p className="reason">{rel.predicate_reason}</p>

      {rel.evidence_passage ? (
        <details className="evidence" open>
          <summary>Source evidence</summary>
          {/* Only ever evidence_passage. The generated `fact` is not
              source text and is not even present in our types. */}
          <blockquote>{rel.evidence_passage}</blockquote>
          <p className="provenance">
            {rel.evidence_document_title ?? "Untitled document"}
            {rel.evidence_chunk_id ? (
              <span className="chunk"> · chunk {rel.evidence_chunk_id}</span>
            ) : null}
          </p>
        </details>
      ) : (
        <p className="no-evidence">
          No source passage is attached to this edge, so it cannot be audited
          here.
        </p>
      )}
    </li>
  );
}

function Results({ data }: { data: InvestigationResponse }) {
  const status = ANSWER_STATUS[data.answer_status] ?? {
    label: data.answer_status,
    detail: "",
  };
  const supported = data.impact_paths.filter((p) => p.supports_impact_claim);

  if (data.resolved_entity === null && data.ambiguities.length > 0) {
    return (
      <section className="panel" aria-live="polite">
        <h2>Which one did you mean?</h2>
        <p>
          That name matches more than one entity, so nothing was resolved
          automatically.
        </p>
        <ul className="ambiguities">
          {data.ambiguities.map((a) => (
            <li key={a.id}>
              <strong>{a.name}</strong>
              {a.type ? <span className="chip chip-muted">{a.type}</span> : null}
              <code>{a.id}</code>
            </li>
          ))}
        </ul>
      </section>
    );
  }

  return (
    <section className="panel" aria-live="polite">
      <header className="result-head">
        <span className={`chip chip-${data.answer_status}`}>
          {status.label}
        </span>
        {data.resolved_entity ? (
          <span className="resolved">
            Target: <strong>{data.resolved_entity.name}</strong>
          </span>
        ) : null}
      </header>
      <p className="status-detail">{status.detail}</p>
      {data.summary ? <p className="summary">{data.summary}</p> : null}

      {supported.length === 0 ? (
        <p className="empty">
          No supported impact path was returned. This is the system declining
          to answer, not an error — and not a claim that nothing depends on
          this entity.
        </p>
      ) : (
        <>
          <p className="caveat-note">
            A path marked <em>source_backed</em> means every hop had both
            endpoints in one sentence. It does <strong>not</strong> mean every
            edge&rsquo;s predicate was verified — check each edge below.
          </p>
          {supported.map((path, index) => (
            <article className="path" key={index}>
              <h3>
                {path.entities.map((e) => e.name).join("  →  ")}
              </h3>
              <PathStatus path={path} />
              <ul className="edges">
                {path.relationships.map((rel, i) => (
                  <EdgeCard rel={rel} key={rel.evidence_id ?? i} />
                ))}
              </ul>
              {path.caveat ? <p className="caveat">{path.caveat}</p> : null}
            </article>
          ))}
        </>
      )}

      {data.limitations.length > 0 ? (
        <details className="limitations">
          <summary>Limitations reported by the backend</summary>
          <ul>
            {data.limitations.map((l, i) => (
              <li key={i}>{l}</li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}

export default function App() {
  const [question, setQuestion] = useState(EXAMPLES[0]);
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<InvestigationResponse | null>(null);
  const [failure, setFailure] = useState<ApiFailure | null>(null);
  const abort = useRef<AbortController | null>(null);

  async function run(q: string) {
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;
    setLoading(true);
    setFailure(null);
    setData(null);

    const result = await investigate(q, controller.signal);
    if (controller.signal.aborted) return;
    if (isFailure(result)) {
      setFailure(result);
    } else {
      setData(result);
    }
    setLoading(false);
  }

  return (
    <main>
      <header className="masthead">
        <h1>Company Brain</h1>
        <p className="tagline">Change Impact Radar</p>
      </header>

      <form
        className="ask"
        onSubmit={(event) => {
          event.preventDefault();
          if (question.trim()) void run(question.trim());
        }}
      >
        <label htmlFor="question">Investigation</label>
        <div className="ask-row">
          <input
            id="question"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="What could break if we change …?"
            autoComplete="off"
          />
          <button type="submit" disabled={loading || !question.trim()}>
            {loading ? "Investigating…" : "Investigate"}
          </button>
        </div>
        <div className="examples">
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

      {loading ? (
        <p className="loading" role="status">
          Querying the graph…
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
        </section>
      ) : null}

      {data ? <Results data={data} /> : null}
    </main>
  );
}
