import { useState } from "react";
import { AppShell, useHealth } from "./components/AppShell";
import type { Page } from "./components/AppShell";
import { AskPage } from "./components/AskPage";
import { ImpactRadarPage } from "./components/ImpactRadarPage";
import { SystemStatusPage } from "./components/SystemStatusPage";

/**
 * Three screens, no router.
 *
 * A router would be a dependency and a build step for what is a
 * single piece of state. The spec's Investigations and Knowledge
 * Explorer screens are deliberately absent: history is not persisted
 * server-side, and a navigation item that implies it is would be the
 * kind of fake affordance the spec rules out. Ask keeps its turns for
 * the session, and says so.
 */
export default function App() {
  const [page, setPage] = useState<Page>("radar");
  const { health, failed } = useHealth();

  return (
    <AppShell page={page} onNavigate={setPage} health={health}>
      {page === "radar" ? <ImpactRadarPage health={health} /> : null}
      {page === "ask" ? <AskPage /> : null}
      {page === "status" ? (
        <SystemStatusPage health={health} failed={failed} />
      ) : null}
    </AppShell>
  );
}
