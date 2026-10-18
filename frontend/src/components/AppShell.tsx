import { useEffect, useState } from "react";
import { getHealth, isFailure } from "../api";
import type { HealthResponse } from "../types";

export type Page = "radar" | "ask" | "status";

/**
 * The navigation frame, and the two indicators the spec insists on.
 *
 * Both are read from `GET /health`, never guessed:
 *
 *  - API health and graph health are shown separately, because this
 *    endpoint answering says nothing about FalkorDB being reachable.
 *  - The policy badge renders what the server reports. When
 *    configuration cannot be read the server sends null, and that
 *    shows as "Policy unknown" -- labelling it Production would be
 *    exactly the lie this badge exists to prevent.
 */
export function HealthIndicator({ health }: { health: HealthResponse | null }) {
  if (!health) {
    return (
      <span className="health unknown" title="Health has not been read yet">
        <span className="dot" aria-hidden="true" /> API unknown
      </span>
    );
  }
  const graphOk = health.graph_reachable;
  return (
    <span className="health-group">
      <span className="health ok">
        <span className="dot" aria-hidden="true" /> API connected
      </span>
      <span className={graphOk ? "health ok" : "health down"}>
        <span className="dot" aria-hidden="true" />{" "}
        {graphOk ? "Graph connected" : "Graph unreachable"}
      </span>
    </span>
  );
}

export function PolicyBadge({ health }: { health: HealthResponse | null }) {
  if (!health || health.traversal_policy === null) {
    return (
      <span className="policy unknown" title="Server configuration unreadable">
        Policy unknown
      </span>
    );
  }
  const evaluation = health.evaluation_mode === true;
  return (
    <span
      className={evaluation ? "policy evaluation" : "policy production"}
      title={`Traversable: ${health.traversable_predicates.join(", ")}`}
    >
      {evaluation ? "Evaluation policy" : "Production policy"}
      <span className="policy-name">{health.traversal_policy}</span>
    </span>
  );
}

/** Polls health on mount. One request, not a heartbeat. */
export function useHealth() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      const result = await getHealth(controller.signal);
      if (controller.signal.aborted) return;
      if (isFailure(result)) setFailed(true);
      else setHealth(result);
    })();
    return () => controller.abort();
  }, []);

  return { health, failed };
}

const NAV: { id: Page; label: string }[] = [
  { id: "radar", label: "Impact Radar" },
  { id: "ask", label: "Ask" },
  { id: "status", label: "System Status" },
];

export function AppShell({
  page,
  onNavigate,
  health,
  children,
}: {
  page: Page;
  onNavigate: (page: Page) => void;
  health: HealthResponse | null;
  children: React.ReactNode;
}) {
  return (
    <>
      <header className="shell">
        <div className="shell-inner">
          <button
            type="button"
            className="brand"
            onClick={() => onNavigate("radar")}
            title="Back to the Impact Radar"
          >
            <span className="brand-mark" aria-hidden="true" />
            Company Brain
          </button>

          <nav className="shell-nav" aria-label="Sections">
            {NAV.map((item) => (
              <button
                key={item.id}
                type="button"
                className={page === item.id ? "nav-item active" : "nav-item"}
                aria-current={page === item.id ? "page" : undefined}
                onClick={() => onNavigate(item.id)}
              >
                {item.label}
              </button>
            ))}
          </nav>

          <HealthIndicator health={health} />
        </div>
      </header>
      <main className="page">{children}</main>
    </>
  );
}
