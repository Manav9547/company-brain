import { useEffect, useRef, useState } from "react";
import { askStream, investigate, isFailure } from "./api";
import type {
  AgentEvent,
  AgentToolCall,
  ApiFailure,
  AskResponse,
  EvidenceRecord,
  ImpactPath,
  InvestigationResponse,
  Relationship,
} from "./types";

const EXAMPLES = [
  "What depends on Origin-mapper?",
  "What could break if we change Authentication?",
];

const ASK_EXAMPLES = [
  "Who owns the Redwood API?",
  "What do we know about the Dedicated throughput SLO?",
  // Deliberately unanswerable. The abstention is the demo.
  "What is our AWS root account password?",
];

/** The agent's own three outcomes, spelled out. */
const ASK_STATUS: Record<string, { label: string; detail: string }> = {
  answered: {
    label: "Answered",
    detail: "Every claim below cites evidence the tools actually returned.",
  },
  abstained: {
    label: "Abstained",
    detail:
      "The indexed documents do not answer this. The agent declined to " +
      "improvise rather than produce a plausible guess.",
  },
  refused: {
    label: "Refused",
    detail:
      "The agent cited evidence that does not exist, so its answer was " +
      "withheld. A citation that cannot be resolved is worse than no answer.",
  },
};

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

/** An entity name you can follow, turning a result into a next question. */
function EntityLink({
  name,
  onAsk,
}: {
  name: string;
  onAsk?: (question: string) => void;
}) {
  if (!onAsk) return <>{name}</>;
  return (
    <button
      type="button"
      className="entity-link"
      title={`Ask about ${name}`}
      onClick={() => onAsk(`What do we know about ${name}?`)}
    >
      {name}
    </button>
  );
}

/** One citation, rendered so a reader can judge it without leaving. */
function Citation({
  id,
  record,
  onAsk,
}: {
  id: string;
  record?: EvidenceRecord;
  onAsk?: (question: string) => void;
}) {
  const detail = record ?? {};
  const quote = detail.passage ?? detail.source_sentence ?? null;
  const title =
    detail.document_title ??
    detail.document ??
    detail.document_titles?.[0] ??
    null;
  const source = detail.source_type ?? detail.source_types?.[0] ?? null;

  return (
    <li className="citation">
      <code className="evidence-id">{id}</code>
      {quote ? (
        <blockquote className="quote">{quote}</blockquote>
      ) : detail.fact ? (
        // No source sentence exists for this edge, so the relationship
        // is shown as what it is -- extracted, not quoted.
        <p className="no-quote">
          <span className="chip chip-muted">extracted, not quoted</span>{" "}
          <EntityLink name={detail.source ?? "?"} onAsk={onAsk} /> →{" "}
          <strong>{detail.relationship}</strong> →{" "}
          <EntityLink name={detail.target ?? "?"} onAsk={onAsk} />
        </p>
      ) : null}
      <p className="citation-meta">
        {title ? <span>{title}</span> : null}
        {source ? <span className="muted"> · {source}</span> : null}
        {detail.claim_status ? (
          <span className="muted"> · {detail.claim_status}</span>
        ) : null}
        {detail.predicate_verified === false ? (
          <span className="chip chip-warn">predicate not verified</span>
        ) : null}
      </p>
      {detail.caveat ? <p className="caveat">{detail.caveat}</p> : null}
    </li>
  );
}

function AskResult({
  data,
  onAsk,
}: {
  data: AskResponse;
  onAsk?: (question: string) => void;
}) {
  const status = ASK_STATUS[data.status] ?? {
    label: data.status,
    detail: "",
  };
  const unused = data.available_evidence_ids.filter(
    (id) => !data.evidence_ids.includes(id),
  );

  return (
    <section className={`panel ask-result ${data.status}`}>
      <header className="ask-head">
        <span className={`chip chip-${data.status}`}>{status.label}</span>
        <p className="ask-status-detail">{status.detail}</p>
      </header>

      {data.status === "refused" ? (
        <p className="refused-note">{data.answer}</p>
      ) : (
        <p className="answer">{data.answer}</p>
      )}

      {data.violations.length > 0 ? (
        <ul className="violations">
          {data.violations.map((v) => (
            <li key={v}>{v}</li>
          ))}
        </ul>
      ) : null}

      {data.evidence_ids.length > 0 ? (
        <>
          <h3>Sources it cited</h3>
          <ul className="citations">
            {data.evidence_ids.map((id) => (
              <Citation key={id} id={id} record={data.evidence[id]} onAsk={onAsk} />
            ))}
          </ul>
        </>
      ) : null}

      {unused.length > 0 ? (
        <details className="unused">
          <summary>
            {unused.length} more passage{unused.length === 1 ? "" : "s"}{" "}
            retrieved but not cited
          </summary>
          <p className="muted">
            Shown so you can see what the agent chose not to rely on.
          </p>
          <ul className="citations">
            {unused.map((id) => (
              <Citation key={id} id={id} record={data.evidence[id]} onAsk={onAsk} />
            ))}
          </ul>
        </details>
      ) : null}

      <details className="trace">
        <summary>How it got there ({data.tool_calls.length} tool calls)</summary>
        <ol className="tool-calls">
          {data.tool_calls.map((call: AgentToolCall, index: number) => (
            <li key={index}>
              <code>{call.name}</code>
              <span className="muted">
                {" "}
                {JSON.stringify(call.arguments)} → {call.summary}
              </span>
            </li>
          ))}
        </ol>
      </details>
    </section>
  );
}

type Mode = "ask" | "radar";

/**
 * One question and what came back.
 *
 * Turns accumulate rather than replace. Asking a second question used
 * to erase the first, which made it impossible to see that the system
 * answers one question and refuses the next -- the comparison that
 * shows the evidence rule is real.
 */
interface Turn {
  id: number;
  question: string;
  mode: Mode;
  /** Wall clock at submission; the id is not a usable timestamp. */
  startedAt: number;
  state: "loading" | "done" | "failed";
  answer?: AskResponse;
  data?: InvestigationResponse;
  failure?: ApiFailure;
  /** Wall-clock seconds, so the cost of checking citations is visible. */
  elapsed?: number;
  /** Progress events, appended as they stream in. */
  events: AgentEvent[];
}

/** What the agent is doing, while it is doing it. */
function LiveTrace({ events }: { events: AgentEvent[] }) {
  const steps = events.filter(
    (e) => e.type === "tool_start" || e.type === "tool_end",
  );
  const running = events.filter((e) => e.type === "thinking").length;

  return (
    <ol className="live-trace">
      {steps.map((event, index) =>
        event.type === "tool_end" ? (
          <li key={index} className="step done">
            <code>{event.name}</code>
            <span className="muted">
              {" "}
              → {event.summary}
              {event.evidence_count > 0
                ? `, ${event.evidence_count} source${
                    event.evidence_count === 1 ? "" : "s"
                  }`
                : ""}
            </span>
          </li>
        ) : null,
      )}
      {running > 0 ? (
        <li className="step running">
          <span className="muted">deciding what to look up…</span>
        </li>
      ) : null}
    </ol>
  );
}

let nextTurnId = 1;

/** How long a turn has been running, ticking once a second. */
function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(timer);
  }, []);
  return <span className="elapsed">{((now - since) / 1000).toFixed(1)}s</span>;
}

function TurnView({
  turn,
  onAsk,
}: {
  turn: Turn;
  onAsk: (question: string) => void;
}) {
  return (
    <article className="turn">
      <h2 className="turn-question">
        <span className="turn-mode">{turn.mode === "ask" ? "Ask" : "Radar"}</span>
        {turn.question}
      </h2>

      {turn.state === "loading" ? (
        <div className="loading" role="status">
          <p>
            {turn.mode === "ask"
              ? "Searching the documents, then checking every citation…"
              : "Querying the graph…"}{" "}
            <Elapsed since={turn.startedAt} />
          </p>
          {turn.mode === "ask" ? <LiveTrace events={turn.events} /> : null}
        </div>
      ) : null}

      {turn.state === "failed" && turn.failure ? (
        <section className="panel error" role="alert">
          <h3>The request failed</h3>
          <p>{turn.failure.message}</p>
          <p className="error-note">
            This is a backend or connection failure, not an empty result.
            Nothing can be concluded about dependencies from it.
          </p>
        </section>
      ) : null}

      {turn.answer ? <AskResult data={turn.answer} onAsk={onAsk} /> : null}
      {turn.data ? <Results data={turn.data} /> : null}

      {turn.elapsed !== undefined && turn.state === "done" ? (
        <p className="turn-footer muted">answered in {turn.elapsed.toFixed(1)}s</p>
      ) : null}
    </article>
  );
}

export default function App() {
  // Ask is the default: it is the thing the system is for, and the
  // radar is one specialised view of the same evidence.
  const [mode, setMode] = useState<Mode>("ask");
  const [question, setQuestion] = useState(ASK_EXAMPLES[0]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const abort = useRef<AbortController | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const examples = mode === "ask" ? ASK_EXAMPLES : EXAMPLES;
  const loading = turns.some((t) => t.state === "loading");

  function switchMode(next: Mode) {
    if (next === mode) return;
    abort.current?.abort();
    setMode(next);
    setQuestion(next === "ask" ? ASK_EXAMPLES[0] : EXAMPLES[0]);
    inputRef.current?.focus();
  }

  async function run(q: string, forMode: Mode = mode) {
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;

    const id = Date.now() + nextTurnId++;
    const started = performance.now();
    setTurns((previous) => [
      {
        id,
        question: q,
        mode: forMode,
        state: "loading",
        startedAt: Date.now(),
        events: [],
      },
      ...previous,
    ]);

    // Progress events land on their own turn, so a second question
    // asked mid-flight cannot scribble on the first one's trace.
    const record = (event: AgentEvent) =>
      setTurns((previous) =>
        previous.map((t) =>
          t.id === id ? { ...t, events: [...t.events, event] } : t,
        ),
      );

    let result;
    try {
      result =
        forMode === "ask"
          ? await askStream(q, record, controller.signal)
          : await investigate(q, controller.signal);
    } catch (error) {
      // An abort throws out of the stream reader; the cleanup below
      // handles it the same way as a flagged abort.
      if ((error as Error)?.name !== "AbortError") throw error;
      setTurns((previous) => previous.filter((t) => t.id !== id));
      return;
    }
    if (controller.signal.aborted) {
      // Drop the abandoned turn rather than leaving it spinning.
      setTurns((previous) => previous.filter((t) => t.id !== id));
      return;
    }

    const elapsed = (performance.now() - started) / 1000;
    setTurns((previous) =>
      previous.map((t) =>
        t.id !== id
          ? t
          : isFailure(result)
            ? { ...t, state: "failed", failure: result, elapsed }
            : forMode === "ask"
              ? { ...t, state: "done", answer: result as AskResponse, elapsed }
              : {
                  ...t,
                  state: "done",
                  data: result as InvestigationResponse,
                  elapsed,
                },
      ),
    );
  }

  /** A follow-up from a clicked entity. Always an Ask. */
  function followUp(next: string) {
    setMode("ask");
    setQuestion(next);
    void run(next, "ask");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  return (
    <main>
      <header className="masthead">
        <h1>Company Brain</h1>
        <p className="tagline">
          {mode === "ask"
            ? "Answers that cite their source, or no answer at all"
            : "Change Impact Radar"}
        </p>
        <nav className="modes" aria-label="View">
          <button
            type="button"
            className={mode === "ask" ? "mode active" : "mode"}
            aria-pressed={mode === "ask"}
            onClick={() => switchMode("ask")}
          >
            Ask
          </button>
          <button
            type="button"
            className={mode === "radar" ? "mode active" : "mode"}
            aria-pressed={mode === "radar"}
            onClick={() => switchMode("radar")}
          >
            Impact Radar
          </button>
        </nav>
      </header>

      <form
        className="ask"
        onSubmit={(event) => {
          event.preventDefault();
          if (question.trim()) void run(question.trim());
        }}
      >
        <label htmlFor="question">
          {mode === "ask" ? "Question" : "Investigation"}
        </label>
        <div className="ask-row">
          <input
            id="question"
            ref={inputRef}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder={
              mode === "ask"
                ? "Ask anything about the company…"
                : "What could break if we change …?"
            }
            autoComplete="off"
          />
          <button type="submit" disabled={loading || !question.trim()}>
            {loading
              ? mode === "ask"
                ? "Thinking…"
                : "Investigating…"
              : mode === "ask"
                ? "Ask"
                : "Investigate"}
          </button>
        </div>
        <div className="examples">
          {examples.map((example) => (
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

      {turns.length === 0 ? (
        <section className="intro">
          <p>
            Every answer here cites the sentence it came from. When the
            documents do not contain an answer, this says so instead of
            producing a plausible one.
          </p>
          <p className="muted">
            Try the third example. It has no answer in the corpus, and
            watching the refusal is the point.
          </p>
        </section>
      ) : null}

      <div className="turns">
        {turns.map((turn) => (
          <TurnView key={turn.id} turn={turn} onAsk={followUp} />
        ))}
      </div>

      {turns.length > 1 ? (
        <button
          type="button"
          className="link clear"
          onClick={() => setTurns([])}
        >
          Clear history
        </button>
      ) : null}
    </main>
  );
}
