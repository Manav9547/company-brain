import { useEffect, useRef, useState } from "react";
import { askStream, isFailure } from "../api";
import type { AgentEvent, AgentToolCall, ApiFailure, AskResponse, EvidenceRecord } from "../types";

/**
 * The agent view: plain-language questions, answers that cite their
 * sources, and abstentions when the documents do not answer.
 *
 * Turns accumulate rather than replace, so a judge can see the system
 * answer one question and refuse the next on the same screen.
 */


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

interface Turn {
  id: number;
  question: string;
  /** Wall clock at submission; the id is not a usable timestamp. */
  startedAt: number;
  state: "loading" | "done" | "failed";
  answer?: AskResponse;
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
      <h2 className="turn-question">{turn.question}</h2>

      {turn.state === "loading" ? (
        <div className="loading" role="status">
          <p>
            Searching the documents, then checking every citation…{" "}
            <Elapsed since={turn.startedAt} />
          </p>
          <LiveTrace events={turn.events} />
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

      {turn.elapsed !== undefined && turn.state === "done" ? (
        <p className="turn-footer muted">answered in {turn.elapsed.toFixed(1)}s</p>
      ) : null}
    </article>
  );
}


export function AskPage() {
  const [question, setQuestion] = useState(ASK_EXAMPLES[0]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const abort = useRef<AbortController | null>(null);

  const loading = turns.some((t) => t.state === "loading");

  async function run(q: string) {
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;

    const id = Date.now() + nextTurnId++;
    const started = performance.now();
    setTurns((previous) => [
      { id, question: q, state: "loading", startedAt: Date.now(), events: [] },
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
      result = await askStream(q, record, controller.signal);
    } catch (error) {
      if ((error as Error)?.name !== "AbortError") throw error;
      setTurns((previous) => previous.filter((t) => t.id !== id));
      return;
    }
    if (controller.signal.aborted) {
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
            : { ...t, state: "done", answer: result as AskResponse, elapsed },
      ),
    );
  }

  function followUp(next: string) {
    setQuestion(next);
    void run(next);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Ask</h1>
          <p className="subtitle">
            Answers that cite the sentence they came from, or no answer at
            all.
          </p>
        </div>
      </header>

      <form
        className="composer"
        onSubmit={(event) => {
          event.preventDefault();
          if (question.trim()) void run(question.trim());
        }}
      >
        <label htmlFor="ask-question">Question</label>
        <div className="composer-row">
          <input
            id="ask-question"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="Ask anything about the company…"
            autoComplete="off"
          />
          <button type="submit" disabled={loading || !question.trim()}>
            {loading ? "Thinking…" : "Ask"}
          </button>
        </div>
        <div className="examples">
          <span className="muted">Try:</span>
          {ASK_EXAMPLES.map((example) => (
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
        <section className="intro prose">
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

      <div className="turns" aria-live="polite">
        {turns.map((turn) => (
          <TurnView key={turn.id} turn={turn} onAsk={followUp} />
        ))}
      </div>

      {turns.length > 1 ? (
        <button type="button" className="link clear" onClick={() => setTurns([])}>
          Clear history
        </button>
      ) : null}
    </>
  );
}
