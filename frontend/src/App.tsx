import { useState } from "react";
import { AppShell, useHealth } from "./components/AppShell";
import type { Page } from "./components/AppShell";
import { AskPage } from "./components/AskPage";
import { CommandCenterPage } from "./components/CommandCenterPage";
import { ImpactRadarPage } from "./components/ImpactRadarPage";
import { InvestigationLibraryPage } from "./components/InvestigationLibraryPage";
import { InvestigationReportPage } from "./components/InvestigationReportPage";
import { KnowledgeExplorerPage } from "./components/KnowledgeExplorerPage";
import { SystemObservatoryPage } from "./components/SystemObservatoryPage";
import { useInvestigation } from "./useInvestigation";

/**
 * Seven screens, one piece of routing state.
 *
 * No router library: the spec warns against adding dependencies for
 * visual polish, and this is a single `useState`.
 *
 * The investigation lives here rather than inside a page, so Command
 * Center can start one, Impact Radar can explore it and Report can
 * format it — all from the same response. A Report that re-ran the
 * query could show something different from the graph you were just
 * looking at.
 */
export default function App() {
  const [page, setPage] = useState<Page>("command");
  const { health, failed, checkedAt, refresh } = useHealth();
  const investigation = useInvestigation();

  return (
    <AppShell
      page={page}
      onNavigate={setPage}
      health={health}
      failed={failed}
      reportReady={investigation.response !== null}
    >
      {page === "command" ? (
        <CommandCenterPage
          health={health}
          failed={failed}
          investigation={investigation}
          onNavigate={setPage}
        />
      ) : null}
      {page === "radar" ? (
        <ImpactRadarPage
          health={health}
          investigation={investigation}
          onNavigate={setPage}
        />
      ) : null}
      {page === "report" ? (
        <InvestigationReportPage
          investigation={investigation}
          health={health}
          onNavigate={setPage}
        />
      ) : null}
      {page === "ask" ? <AskPage /> : null}
      {page === "explorer" ? <KnowledgeExplorerPage /> : null}
      {page === "observatory" ? (
        <SystemObservatoryPage
          health={health}
          failed={failed}
          checkedAt={checkedAt}
          onRefresh={refresh}
        />
      ) : null}
      {page === "library" ? (
        <InvestigationLibraryPage onNavigate={setPage} />
      ) : null}
    </AppShell>
  );
}
