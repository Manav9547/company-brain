import { useEffect, useState } from "react";
import { getHealth, isFailure } from "../api";
import type { HealthResponse } from "../types";

export type Page =
  | "command"
  | "radar"
  | "report"
  | "ask"
  | "explorer"
  | "observatory"
  | "library";

/**
 * The shell: 248px sidebar, 64px topbar, per spec section 3.
 *
 * Every nav item leads to a screen backed by real endpoints, with one
 * deliberate exception: Library, which carries an honest "history is
 * not persisted in this build" state because the spec describes that
 * state explicitly. Nothing here is a placeholder pretending to work.
 */

/** Polls health once on mount. Not a heartbeat. */
export function useHealth() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const [checkedAt, setCheckedAt] = useState<Date | null>(null);

  const refresh = async (signal?: AbortSignal) => {
    const result = await getHealth(signal);
    if (signal?.aborted) return;
    if (isFailure(result)) {
      setFailed(true);
    } else {
      setHealth(result);
      setFailed(false);
      // Recorded by the client, so it is only ever described as "last
      // checked in this browser" -- the server tracks no probe time.
      setCheckedAt(new Date());
    }
  };

  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    return () => controller.abort();
  }, []);

  return { health, failed, checkedAt, refresh: () => void refresh() };
}

/** API reachability. Says nothing about the graph; that is separate. */
export function ApiStatus({
  health,
  failed,
}: {
  health: HealthResponse | null;
  failed: boolean;
}) {
  const state = failed
    ? { cls: "offline", label: "API offline" }
    : !health
      ? { cls: "unknown", label: "Checking API" }
      : health.status === "ok"
        ? { cls: "connected", label: "API connected" }
        : { cls: "degraded", label: "API degraded" };

  return (
    <span className={`status-pill ${state.cls}`}>
      <span className="status-dot" aria-hidden="true" />
      {state.label}
    </span>
  );
}

/**
 * The active traversal policy, read from the server.
 *
 * Null means configuration could not be resolved. That renders as
 * "Policy unknown" -- labelling it production would be the single
 * most consequential lie this interface could tell.
 */
export function PolicyBadge({ health }: { health: HealthResponse | null }) {
  if (!health || health.traversal_policy === null) {
    return (
      <span className="policy-badge unknown" title="Server configuration could not be resolved">
        Policy unknown
      </span>
    );
  }
  const evaluation = health.evaluation_mode === true;
  return (
    <span
      className={`policy-badge ${evaluation ? "evaluation" : "production"}`}
      title={`Traversable predicates: ${health.traversable_predicates.join(", ")}`}
    >
      {evaluation ? "Evaluation mode" : "Production policy"}
      <code>{health.traversal_policy}</code>
    </span>
  );
}

const NAV: { id: Page; label: string; glyph: string; note?: string }[] = [
  { id: "command", label: "Command Center", glyph: "◈" },
  { id: "radar", label: "Impact Radar", glyph: "◎" },
  { id: "report", label: "Report", glyph: "◷" },
  { id: "ask", label: "Ask", glyph: "✦" },
  { id: "explorer", label: "Knowledge Explorer", glyph: "◇" },
  { id: "observatory", label: "Observatory", glyph: "⚙" },
  { id: "library", label: "Library", glyph: "▤", note: "no history yet" },
];

export function AppShell({
  page,
  onNavigate,
  health,
  failed,
  reportReady,
  children,
}: {
  page: Page;
  onNavigate: (page: Page) => void;
  health: HealthResponse | null;
  failed: boolean;
  /** Report is only reachable once an investigation has actually run. */
  reportReady: boolean;
  children: React.ReactNode;
}) {
  const [drawerOpen, setDrawerOpen] = useState(false);

  return (
    <div className="shell-root">
      <header className="topbar">
        <button
          type="button"
          className="drawer-toggle"
          aria-expanded={drawerOpen}
          aria-label="Toggle navigation"
          onClick={() => setDrawerOpen((v) => !v)}
        >
          ☰
        </button>
        <button
          type="button"
          className="brand"
          onClick={() => onNavigate("command")}
        >
          <span className="brand-mark" aria-hidden="true">
            ◈
          </span>
          <span className="brand-name">Company Brain</span>
        </button>
        <span className="graph-chip" title="The graph this deployment reads">
          {health?.graph ?? "graph unknown"}
        </span>
        <div className="topbar-right">
          <ApiStatus health={health} failed={failed} />
        </div>
      </header>

      <div className="shell-body">
        <nav
          className={drawerOpen ? "sidebar open" : "sidebar"}
          aria-label="Sections"
        >
          <ul className="nav-list">
            {NAV.map((item) => {
              const disabled = item.id === "report" && !reportReady;
              return (
                <li key={item.id}>
                  <button
                    type="button"
                    className={`nav-item${page === item.id ? " active" : ""}`}
                    aria-current={page === item.id ? "page" : undefined}
                    disabled={disabled}
                    title={
                      disabled
                        ? "Run an investigation first"
                        : item.note ?? item.label
                    }
                    onClick={() => {
                      onNavigate(item.id);
                      setDrawerOpen(false);
                    }}
                  >
                    <span className="nav-glyph" aria-hidden="true">
                      {item.glyph}
                    </span>
                    <span className="nav-label">{item.label}</span>
                  </button>
                </li>
              );
            })}
          </ul>

          <div className="sidebar-footer">
            <ApiStatus health={health} failed={failed} />
            <p className="muted tiny">
              {health
                ? `${health.graph_reachable ? "Graph connected" : "Graph unreachable"}`
                : "Graph status unknown"}
            </p>
          </div>
        </nav>

        <main className="content">{children}</main>
      </div>
    </div>
  );
}
