import { EmptyState } from "./shared";
import type { Page } from "./AppShell";

/**
 * Prior investigations — which this build does not have.
 *
 * The spec describes a search/filter table over persisted runs. No
 * persistence exists, so the honest state is shown instead. There are
 * deliberately no filter controls, no column headers and no sample
 * rows: a disabled search box over nothing is the kind of dead
 * affordance the spec rules out, and placeholder rows would be
 * fabricated history.
 *
 * What it takes to make this real is stated plainly, so the gap is
 * legible rather than hidden behind a "coming soon" badge.
 */
export function InvestigationLibraryPage({
  onNavigate,
}: {
  onNavigate: (page: Page) => void;
}) {
  return (
    <div className="page-inner">
      <header className="page-header">
        <h1>Investigation Library</h1>
        <p className="lede">Revisit previous dependency investigations.</p>
      </header>

      <section className="panel">
        <EmptyState
          glyph="▤"
          title="History isn't persisted in this build"
          body="Investigations run against the graph and are held in memory for the session. Nothing is written to storage, so there is no history to search, filter or reopen."
          action={{
            label: "Run an investigation",
            onClick: () => onNavigate("radar"),
          }}
        />
      </section>

      <section className="panel prose">
        <h2>What this screen needs</h2>
        <ul className="limitation-list">
          <li>
            A store for completed investigations, keyed by question, holding
            the response, its evidence references and the policy in force at
            the time.
          </li>
          <li>
            Reopening must serve the stored response rather than silently
            re-running the query — a rerun under a different policy would
            quietly show a different answer under an old question.
          </li>
          <li>
            Filters by status, date and policy only once those fields are
            actually recorded.
          </li>
        </ul>
        <p className="muted small">
          Until then the Command Center shows the current session's run, and
          says that it is session-only.
        </p>
      </section>
    </div>
  );
}
