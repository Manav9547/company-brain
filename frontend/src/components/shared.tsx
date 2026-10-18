import type { ApiFailure } from "../types";

/**
 * Primitives shared by Command Center and Impact Radar.
 *
 * One composer, used in both places, so the two entry points cannot
 * drift into behaving differently.
 */

export function InvestigationComposer({
  question,
  onQuestionChange,
  onSubmit,
  loading,
  examples,
  label = "What could break if we change…",
  placeholder = "Ask about a service, API, pipeline, or system…",
  action = "Investigate",
  id = "investigation-question",
}: {
  question: string;
  onQuestionChange: (value: string) => void;
  onSubmit: (question: string) => void;
  loading: boolean;
  examples: string[];
  label?: string;
  placeholder?: string;
  action?: string;
  id?: string;
}) {
  const ready = question.trim().length > 0;

  return (
    <form
      className="composer"
      onSubmit={(event) => {
        event.preventDefault();
        if (ready && !loading) onSubmit(question.trim());
      }}
    >
      <label htmlFor={id}>
        <span className="composer-spark" aria-hidden="true">
          ✦
        </span>
        {label}
      </label>
      <div className="composer-row">
        <input
          id={id}
          value={question}
          onChange={(event) => onQuestionChange(event.target.value)}
          placeholder={placeholder}
          autoComplete="off"
          spellCheck={false}
        />
        <button type="submit" className="primary" disabled={!ready || loading}>
          {loading ? (
            <>
              <span className="spinner" aria-hidden="true" />
              Working…
            </>
          ) : (
            <>{action} ↗</>
          )}
        </button>
      </div>
      {examples.length > 0 ? (
        <div className="composer-suggestions">
          <span className="muted tiny">Suggested</span>
          {examples.map((example) => (
            <button
              key={example}
              type="button"
              className="chip-button"
              onClick={() => {
                onQuestionChange(example);
                onSubmit(example);
              }}
            >
              {example}
            </button>
          ))}
        </div>
      ) : null}
    </form>
  );
}

/**
 * A backend failure, shown as a failure.
 *
 * A 500 `invalid_configuration` is the server's problem, so the copy
 * does not suggest rewording the question -- nothing the user types
 * will fix it.
 */
export function ErrorPanel({
  failure,
  onRetry,
}: {
  failure: ApiFailure;
  onRetry?: () => void;
}) {
  // The server's own code. Message text is prose and gets reworded;
  // an earlier version sniffed it for "configuration" and silently
  // stopped recognising the case.
  const serverConfig =
    failure.code === "invalid_configuration" ||
    (failure.kind === "http" &&
      failure.status === 500 &&
      /configuration/i.test(failure.message));

  return (
    <section className="panel error-panel" role="alert">
      <h2>
        {serverConfig ? "Server configuration is invalid" : "The request failed"}
      </h2>
      <p>{failure.message}</p>
      <p className="muted small">
        {serverConfig
          ? "The deployment's traversal configuration could not be resolved. Rewording the question will not help."
          : "This is a backend or connection failure, not an empty result. Nothing can be concluded about dependencies from it."}
      </p>
      {onRetry && !serverConfig ? (
        <button type="button" className="secondary" onClick={onRetry}>
          Retry
        </button>
      ) : null}
    </section>
  );
}

export function EmptyState({
  glyph = "◇",
  title,
  body,
  action,
}: {
  glyph?: string;
  title: string;
  body: string;
  action?: { label: string; onClick: () => void };
}) {
  return (
    <div className="empty-state">
      <span className="empty-glyph" aria-hidden="true">
        {glyph}
      </span>
      <h3>{title}</h3>
      <p>{body}</p>
      {action ? (
        <button type="button" className="primary" onClick={action.onClick}>
          {action.label} ↗
        </button>
      ) : null}
    </div>
  );
}

/** Panel-shaped placeholder. Matches the geometry it replaces. */
export function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <div className="skeleton" aria-hidden="true">
      {Array.from({ length: lines }, (_, index) => (
        <span key={index} className="skeleton-line" />
      ))}
    </div>
  );
}

/** Spec section 2.4. The word is always present; colour is secondary. */
export const CLAIM_LABEL: Record<string, string> = {
  source_backed: "Source-backed",
  inferred_hypothesis: "Inferred hypothesis",
  insufficient_evidence: "Insufficient evidence",
};

export const ANSWER_LABEL: Record<
  string,
  { label: string; tone: string; detail: string }
> = {
  answered: {
    label: "Answered",
    tone: "ok",
    detail: "At least one returned path is supported by source evidence.",
  },
  partial: {
    label: "Partial result",
    tone: "warn",
    detail:
      "Paths were returned, but not every one is fully supported. Read each path's own label before relying on it.",
  },
  abstained: {
    label: "No supported conclusion",
    tone: "muted",
    detail:
      "The system declined to answer rather than guess. No eligible path was found under the active policy.",
  },
  insufficient_evidence: {
    label: "Insufficient evidence",
    tone: "warn",
    detail:
      "A connection exists in the graph, but the evidence does not support an impact claim.",
  },
};

export function StatusBadge({ status }: { status: string }) {
  const meta = ANSWER_LABEL[status];
  return (
    <span className={`status-badge ${meta?.tone ?? "muted"}`}>
      <span className="status-dot" aria-hidden="true" />
      {meta?.label ?? status}
    </span>
  );
}

export function claimTone(status?: string | null): string {
  if (status === "source_backed") return "ok";
  if (status === "inferred_hypothesis") return "warn";
  return "muted";
}
