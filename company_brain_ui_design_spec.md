# Company Brain --- Complete UI/UX Design Specification

**Core experience:** Change Impact Radar\
**Stack:** React 18 + Vite + TypeScript, FastAPI, FalkorDB\
**Goal:** Make enterprise dependency investigations understandable,
traceable, and honest about uncertainty.

## 1. Design principles

1.  Evidence before explanation: display the exact
    `edge_evidence[].passage`; never present a generated relationship
    `fact` as a source quotation.
2.  The graph is an explanation, not decoration. Display returned paths
    and clearly labelled context only.
3.  Separate evidence status from impact conclusions. "Source-backed"
    does not mean human-reviewed or guaranteed to cause an outage.
4.  Make partial results, ambiguity, unverified predicates, and
    abstentions visible.
5.  Optimize for one exceptional workflow: "What could break if we
    change X?"
6.  Production policy is the default. Do not expose arbitrary traversal
    policy selection to normal users.
7.  Progressive disclosure: summary first; evidence and technical IDs
    one click away.

## 2. Information architecture

``` mermaid
flowchart TD
  A[Company Brain] --> B[Change Impact Radar]
  A --> C[Investigations]
  A --> D[Knowledge Explorer]
  A --> E[System Status]
  B --> F[Question composer]
  F --> G[Impact summary]
  G --> H[Dependency graph and path list]
  G --> I[Evidence drawer]
  G --> J[Ambiguity and limitations]
```

  -----------------------------------------------------------------------
  Navigation item                     Purpose
  ----------------------------------- -----------------------------------
  Company Brain logo                  Return to the primary investigation
                                      screen.

  Change Impact Radar                 Main question-to-impact workflow.

  Investigations                      Previously run questions, only if
                                      history is actually persisted.

  Knowledge Explorer                  Search entities/documents and
                                      inspect relationships, only if
                                      supported by existing endpoints.

  System Status                       API and graph health, active
                                      policy, safe diagnostics.

  Policy indicator                    Explicitly label Production or
                                      Evaluation mode using actual server
                                      configuration.

  Health indicator                    Distinguish API health from graph
                                      connectivity; never infer one from
                                      the other.
  -----------------------------------------------------------------------

## 3. Main screen: Change Impact Radar

### Desktop wireframe

``` text
┌──────────────────────────────────────────────────────────────────────────────┐
│ ◉ COMPANY BRAIN     Impact Radar  Investigations  Explorer    ● API Connected│
├──────────────────────────────────────────────────────────────────────────────┤
│ CHANGE IMPACT RADAR                                       [Production policy]│
│ Trace potential downstream effects through source-backed dependencies.       │
│                                                                              │
│ ┌──────────────────────────────────────────────────────────────────────────┐ │
│ │ What could break if we change...                                         │ │
│ │ [ origin-mapper                                                   ] [→]  │ │
│ │ Try: [Authentication] [job metadata APIs] [origin-mapper]                 │ │
│ └──────────────────────────────────────────────────────────────────────────┘ │
│                                                                              │
│ ┌────────────────────────────────────────────┐ ┌───────────────────────────┐ │
│ │ IMPACT PATH                                │ │ INVESTIGATION SUMMARY     │ │
│ │                                            │ │ Result: Partial           │ │
│ │ [Release Pipeline]                         │ │ Paths: response-derived   │ │
│ │        │ CALLS                             │ │ Evidence: inspect each hop│ │
│ │        ▼                                   │ │ Limitations: visible      │ │
│ │ [Origin Mapper] ──DEPENDS_ON──► [APIs]     │ │                           │ │
│ │                                            │ │ [Caveats and ambiguity]   │ │
│ │ [Zoom −] [Zoom +] [Fit graph]              │ └───────────────────────────┘ │
│ └────────────────────────────────────────────┘                               │
│                                                                              │
│ ┌────────────────────────────────────────────┐ ┌───────────────────────────┐ │
│ │ SELECTED EDGE                              │ │ SOURCE EVIDENCE            │ │
│ │ Origin Mapper → Build Metadata APIs        │ │ “...merges build metadata” │ │
│ │ Predicate: DEPENDS_ON                      │ │ Source: actual title/path  │ │
│ │ Predicate check: actual response value     │ │ Chunk ID: [copy]           │ │
│ │ [Technical details ▾]                      │ │ Evidence ID: [copy]        │ │
│ └────────────────────────────────────────────┘ └───────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────┘
```

*Wireframe values are illustrative. Render real API values only; omit
unavailable fields rather than inventing metrics or titles.*

### Main components

**A. Page heading** - Title: "Change Impact Radar". - Subtitle: "Trace
potential downstream effects through source-backed dependencies." - Show
the active policy only when known from server configuration. - Keep the
primary action and results visually dominant.

**B. Investigation composer** - Large natural-language question field,
e.g. "What could break if we change origin-mapper?" - Primary
"Investigate" button; Enter submits. - Example question chips based on
known demo corpus. - Empty input disables submission; validation errors
are actionable. - Loading message: "Tracing dependencies and checking
evidence...". - Never accept raw Cypher or let ordinary users select
arbitrary relationship types/policies.

**C. Investigation summary** - Map `answer_status` to Answered, Partial,
Abstained, or Insufficient evidence. - Show path count and hop count
only from actual response data. - Show predicate/evidence coverage only
when the required fields are available. - Explain the top limitation
(ambiguity, unverified edge, missing source, or source concentration).

**D. Dependency graph** - Nodes represent returned entities; edges use
semantic predicates such as `DEPENDS_ON` or `CALLS`, not physical
`RELATES`. - Arrows communicate direction. - Click a node to highlight
adjacent edges; click an edge to open its evidence. - Provide
fit-to-screen, zoom, reset, and selected-path highlighting. - Render the
returned investigation subgraph, not the entire enterprise graph. -
Empty state: "No supported path found under the active policy." - Always
provide an ordered path list as an accessible alternative to the visual
graph.

**E. Path list and path cards** - Show start entity, ordered hops,
terminal entity, hop count, evidence state, and caveats. - Selecting a
path highlights it on the graph. - Do not silently hide inferred paths;
label their status clearly. - Keep multiple candidate paths visually
distinct.

**F. Relationship inspector** - Display source/target entity names and
types, semantic predicate, and direction. - Separate "predicate verified
by validator" from "human reviewed". - Display impact eligibility under
the active policy separately from evidence presence. - Put entity IDs
and raw diagnostics under collapsible technical details.

**G. Evidence drawer** - Display the exact persisted
`edge_evidence[].passage`, joined to the edge by `evidence_id`. -
Include document title/path, chunk ID, evidence ID, and quote-validation
status only when supplied. - Each hop gets its own evidence panel. One
quote must never imply support for every hop. - Copy buttons copy real
IDs/quotes. "Open source" appears only if a real URL/open action
exists. - If context is unavailable, say so instead of fabricating it.

**H. Ambiguity and abstention** - Show unresolved candidates and why the
system cannot safely select one. - Explain what evidence is missing. -
Offer candidate inspection/search only if those actions exist. - Never
force an entity merge to make a path look complete.

## 4. Secondary screens

### Investigations

``` text
┌──────────────────────────────────────────────────────────────────────┐
│ INVESTIGATIONS                                      [Search history] │
├──────────────────────────────────────────────────────────────────────┤
│ Question                         Status       Paths   Updated         │
│ What could break if...           Partial      2       18 Oct          │
│ What depends on Authentication?  Abstained    0       18 Oct          │
└──────────────────────────────────────────────────────────────────────┘
```

Components: search/filter, question, status, timestamp, path count,
click-through to result. Do not imply history persists if it does not.

### Knowledge Explorer

``` text
┌──────────────────────────────────────────────────────────────────────┐
│ KNOWLEDGE EXPLORER                                                   │
│ [Search entities, services, APIs, or documents................] [Go] │
├────────────────────────────────┬─────────────────────────────────────┤
│ RESULTS                        │ ENTITY DETAILS                      │
│ • origin-mapper (Service)      │ Type: Service                       │
│ • job metadata APIs (Data)     │ Aliases: source-backed aliases only │
│ • Release pipeline (Pipeline)  │ Mentions: actual source chunks      │
│                                │ Relationships: inspect              │
└────────────────────────────────┴─────────────────────────────────────┘
```

Components: entity/document search, typed results, source snippets,
aliases, mentions, relationship preview. If current backend endpoints
cannot support it, defer this screen rather than adding fake
interactions.

### System Status

``` text
┌──────────────────────────────────────────────────────────────────────┐
│ SYSTEM STATUS                                                        │
├───────────────────────────┬──────────────────────────────────────────┤
│ API          ● Connected  │ Graph database     ● Connected           │
│ Active policy: Production │ Health check: actual timestamp if known  │
│ Evidence checks           │ Safe configuration diagnostics           │
└───────────────────────────┴──────────────────────────────────────────┘
```

Components: API health, separate graph health if measured, active
policy, sanitized diagnostics, and request ID if available. Never expose
secrets or pretend the graph is healthy because `/health` responds.

## 5. Visual design system

**Direction:** technical, calm, precise, evidence-oriented. Use a dark
navy/slate navigation shell with a light investigation canvas, subtle
borders, restrained accents, and readable evidence cards. Avoid neon
gradients and excessive glass effects.

  Token            Suggested value   Usage
  ---------------- ----------------- -----------------------------
  App shell        `#101827`         Header/navigation
  Canvas           `#F7F9FC`         Main background
  Surface          `#FFFFFF`         Cards and drawers
  Primary text     `#182230`         Main copy
  Secondary text   `#586579`         Supporting copy
  Border           `#DCE3EC`         Inputs/panels
  Accent           `#356AE6`         Primary actions/selection
  Success          `#18794E`         Supported/healthy
  Warning          `#946200`         Partial/uncertain
  Danger           `#B42318`         Errors/blocked
  Context graph    `#8A94A6`         Non-selected graph elements

Use text and icons as well as color. Suggested typography: Inter or
system sans-serif; page title 26--30 px desktop, section headings 16--20
px, body 14--16 px, technical IDs 12--13 px monospace. Spacing scale: 4,
8, 12, 16, 24, 32 px. Cards use 8--12 px radius and subtle borders.

  -----------------------------------------------------------------------
  State                   Visual treatment        Required label
  ----------------------- ----------------------- -----------------------
  Source-backed           Green/teal accent       Source-backed

  Inferred hypothesis     Amber accent            Inferred hypothesis

  Partial                 Amber/neutral badge     Partial result

  Abstained               Neutral/amber panel     No supported conclusion

  Insufficient evidence   Warning/neutral panel   Insufficient evidence

  Predicate unverified    Dashed edge/warning     Predicate not verified
                          icon                    

  Human-reviewed          Separate badge only     Human-reviewed
                          after real review       

  API/database error      Red alert panel         Explain what failed
  -----------------------------------------------------------------------

"Source-backed" is not the same as human-reviewed and does not guarantee
a real-world failure.

## 6. Reusable component inventory

  -----------------------------------------------------------------------------
  Component                     Responsibility          Key states
  ----------------------------- ----------------------- -----------------------
  `AppShell`                    Global frame/navigation Normal, narrow viewport

  `TopBar`                      Brand, navigation,      Connected, degraded,
                                health                  offline

  `PolicyBadge`                 Active server policy    Production, evaluation,
                                                        unknown

  `InvestigationComposer`       Collect question        Empty, ready,
                                                        submitting, invalid

  `ExampleQuestionChip`         Start demo query        Idle, selected

  `InvestigationStatusBanner`   Overall response        Answered, partial,
                                                        abstained,
                                                        insufficient, error

  `ResultMetric`                Grounded count/metric   Available, unavailable

  `ImpactGraph`                 Returned path graph     Loading, populated,
                                                        empty, failed

  `GraphNode`                   Entity name/type        Default, selected,
                                                        ambiguous

  `GraphEdge`                   Predicate/direction     Selected, verified,
                                                        unverified

  `PathList`                    Accessible ordered      Populated, empty
                                paths                   

  `PathCard`                    Summarize one path      Selected,
                                                        source-backed, inferred

  `RelationshipInspector`       Explain selected edge   Verified, incomplete

  `EvidenceDrawer`              Show source passage     Closed, open, no
                                                        evidence

  `EvidencePassage`             Exact quote             Verified, unverified,
                                                        unavailable

  `EvidenceMetadata`            Source/chunk/evidence   Copyable, missing
                                IDs                     fields

  `AmbiguityPanel`              Explain unresolved      Candidates, unresolved
                                identity                

  `AbstentionPanel`             Explain no conclusion   No match, insufficient,
                                                        blocked

  `ErrorPanel`                  Recoverable error       API error, graph
                                                        unavailable, timeout

  `EmptyState`                  Next useful action      No query, no paths, no
                                                        history

  `LoadingSkeleton`             Show progress           Loading

  `CopyButton`                  Copy real text/IDs      Idle, copied, failed

  `TechnicalDetails`            Diagnostics disclosure  Collapsed, expanded

  `HealthIndicator`             API/graph availability  Connected, degraded,
                                                        offline, unknown
  -----------------------------------------------------------------------------

Never render an interactive affordance unless its action is implemented.

## 7. Core user journey

``` mermaid
flowchart TD
  A[Open Impact Radar] --> B[Enter question]
  B --> C[Submit investigation]
  C --> D{API response}
  D -->|Answered or partial| E[Read summary and paths]
  D -->|Abstained| F[Read reason and ambiguity]
  D -->|Insufficient evidence| G[Inspect missing evidence]
  D -->|Error| H[Show recoverable error]
  E --> I[Select path]
  I --> J[Select edge]
  J --> K[Inspect exact source passage]
  K --> L[Review caveats]
```

### Suggested demo sequence

1.  Ask "What could break if we change origin-mapper?"
2.  Show the returned path and hop labels.
3.  Select each edge and inspect its own quotation.
4.  Explain that quotes are verbatim but the chain is machine-validated
    and both passages currently come from one document.
5.  If using variant C, label it explicitly as isolated evaluation mode,
    not default production.
6.  Show an ambiguous or negative example to demonstrate abstention.
7.  Use only queries verified against the deployed graph and policy.

## 8. Responsive layout

-   **Desktop (≥1200 px):** graph left, summary right; evidence panel
    below or in a drawer.
-   **Tablet (768--1199 px):** full-width composer; stack results if
    columns become cramped.
-   **Mobile (\<768 px):** single column; path list becomes primary,
    graph is collapsible/scrollable, evidence opens as a full-screen
    sheet.
-   Keep tap targets comfortable, preserve focus, and do not compress a
    complex graph into a tiny viewport.

## 9. Accessibility and interaction

-   Use semantic headings, landmarks, labelled controls, visible focus,
    and keyboard navigation.
-   Provide the ordered path list as an alternative to graph-only
    interaction.
-   Do not communicate state through color alone.
-   Support browser zoom and high contrast.
-   Announce loading/completed results through an appropriate live
    region.
-   Preserve the submitted question if a retry fails.
-   Show actionable errors without stack traces or secrets.
-   Selecting an edge from the list must select the same edge as
    clicking the graph.

## 10. API-to-UI data contract

  -----------------------------------------------------------------------
  UI field                            Source/rule
  ----------------------------------- -----------------------------------
  Overall status                      `answer_status`

  Path claim label                    Actual `claim_status`

  Hop count                           Actual path length or returned
                                      `hops`

  Relationship label                  Semantic `rel_type`

  Exact quote                         `edge_evidence[].passage`, joined
                                      by `evidence_id`

  Source chunk                        Actual chunk ID field in response

  Evidence identity                   `evidence_id`

  Predicate verification              `predicate_verified` and
                                      diagnostics when present

  Caveats                             Actual response diagnostics

  Entity type                         Actual returned type/label

  Active policy                       Server-provided metadata or
                                      deployment configuration
  -----------------------------------------------------------------------

Critical rules: - Never render generated `fact` text as a quotation. -
Join evidence by `evidence_id`, never array position. - Never fabricate
titles, URLs, timestamps, or metrics. - Distinguish missing evidence
from an empty quote. - Machine-validated is not human-reviewed. - HTTP
200 does not mean a complete or correct answer.

## 11. Frontend architecture

Keep the current stack lightweight. Do not introduce a global state
library or a large UI framework just for the demo.

``` mermaid
flowchart LR
  A[Question composer] --> B[API client]
  B --> C[FastAPI /investigations]
  C --> D[Response mapper]
  D --> E[Status banner]
  D --> F[Path list]
  D --> G[Impact graph]
  F --> H[Selected path state]
  G --> I[Selected edge state]
  H --> J[Evidence drawer]
  I --> J
```

Suggested organization (adapt existing files rather than duplicating
them):

``` text
frontend/src/
  components/
    layout/       AppShell.tsx, TopBar.tsx
    investigation/ Composer, StatusBanner, ImpactGraph,
                   PathList, PathCard, RelationshipInspector,
                   EvidenceDrawer, AmbiguityPanel
    shared/       StatusBadge, CopyButton, EmptyState, ErrorPanel
  pages/           ImpactRadarPage, InvestigationsPage,
                   KnowledgeExplorerPage, SystemStatusPage
  lib/             api.ts, responseMapping.ts
  types/           investigation.ts
```

This is a proposal, not a mandate to split the current five-file
frontend before the demo. Refactor incrementally.

## 12. MVP priorities

### Must-have

-   Change Impact Radar composer.
-   Real API integration.
-   Readable graph and ordered path list.
-   Exact evidence per edge.
-   Answered/partial/abstained/insufficient states.
-   Loading, error, and empty states.
-   Honest policy label.
-   Responsive layout and tested demo query.

### If time permits

-   Click-to-highlight paths.
-   Copy evidence IDs and quotes.
-   Expandable technical details.
-   Persistent history if storage exists.
-   Entity/document explorer if supported by current endpoints.

### Defer

-   Accounts and collaboration unless required.
-   Editable graph relationships.
-   General-purpose query builder.
-   Public arbitrary policy selection.
-   Autonomous remediation.
-   Full connector-management UI.
-   Analytics dashboards unrelated to the main investigation.

## 13. Definition of done

-   [ ] User can submit a natural-language impact question.
-   [ ] UI displays real API results without invented data.
-   [ ] Paths are readable as graph and ordered list.
-   [ ] Every edge opens its exact source passage.
-   [ ] Evidence is joined by `evidence_id`; `fact` is never presented
    as a quote.
-   [ ] Partial results, ambiguity, abstention, and errors are
    understandable.
-   [ ] Production/evaluation modes cannot be confused.
-   [ ] Desktop and mobile layouts work.
-   [ ] No inert buttons or fake links.
-   [ ] Deployed demo tested in a fresh browser session.
-   [ ] README instructions match actual behavior.

## Final recommendation

Build one excellent **Change Impact Radar** experience. The graph shows
the chain; the evidence panel lets reviewers inspect it; the status and
caveats explain what the system does not know. That combination is more
persuasive than a decorative graph with unclear provenance.
