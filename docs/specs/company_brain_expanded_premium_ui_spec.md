# Company Brain --- Expanded Premium UI/UX Specification

**Version:** 2.0 · **Purpose:** Hackathon demo and implementation
blueprint\
**Visual direction:** Dark premium, midnight navy, indigo, cyan, subtle
luminous graph paths\
**Primary workflow:** Change Impact Radar\
**Stack already in use:** React 18, Vite 5, TypeScript, FastAPI,
FalkorDB

> **Implementation honesty:** This document distinguishes the current
> API/data behavior from proposed interface features. Wireframe content
> is illustrative. Never fabricate metrics, source titles, evidence,
> status, or history to make a screen look populated.

------------------------------------------------------------------------

# 0. Product concept

Company Brain is an evidence-oriented enterprise investigation
workspace. It should help a user ask what might be affected by a change,
explore the dependency path, and inspect the source passages behind each
relationship.

The experience should feel like a high-end developer tool rather than a
generic admin dashboard: - a calm, dark shell; - a large, interactive
graph workspace; - glowing but restrained path highlights; - clear
hierarchy between conclusion, path, and evidence; - transparent
uncertainty and policy state; - keyboard-friendly interactions and a
readable non-graph alternative.

## Design promise

**"Follow the dependency. Inspect the evidence. Understand the
uncertainty."**

The product must not imply that a machine-validated path is
human-reviewed or that an eligible relationship guarantees an outage.

------------------------------------------------------------------------

# 1. Product status: current versus proposed

This specification includes six areas. They are a design target, not a
claim that every page or backend capability already exists.

  -----------------------------------------------------------------------
  Area                    Design target           Current-state boundary
  ----------------------- ----------------------- -----------------------
  Command Center          Landing page, question  Some data such as saved
                          composer, recent work,  history or aggregate
                          service indicators      metrics may not exist.
                                                  Use real available data
                                                  or clearly labelled
                                                  empty states.

  Impact Radar            Submit a question, show Existing investigation
                          investigation paths,    API and isolated
                          inspect edge evidence   evaluation
                                                  configuration have been
                                                  tested. Production
                                                  defaults still reject
                                                  `CALLS`.

  Investigation Report    Detailed path-by-path   Can be composed from
                          report and export       returned response
                                                  fields; export/history
                                                  persistence may require
                                                  new implementation.

  Knowledge Explorer      Search                  Only expose actions
                          entities/documents,     backed by existing
                          inspect entity details  endpoints.
                          and neighborhoods       Search/detail
                                                  capabilities may need
                                                  backend work.

  System Observatory      API health, graph       API health is not proof
                          health, active policy,  of graph health. Add
                          diagnostics             dedicated graph
                                                  health/metrics only if
                                                  actually measured.

  Investigation Library   Search and revisit      Requires persisted
                          previous investigations investigation history.
                                                  If unavailable, show an
                                                  honest
                                                  empty/coming-soon state
                                                  or omit it from live
                                                  navigation.
  -----------------------------------------------------------------------

## Evidence and API invariants

1.  Render the exact persisted `edge_evidence[].passage` as a quotation.
2.  Join edge evidence using `evidence_id`; never join by array order.
3.  Never present a generated relationship `fact` as a source quotation.
4.  Display `answer_status`, `claim_status`, predicate verification, and
    impact eligibility as distinct concepts.
5.  A `source_backed` path means the current validator accepted the
    supporting evidence; it does not mean human review or a guaranteed
    real-world failure.
6.  Preserve direction, polarity, grounding, identity, and
    impact-eligibility checks.
7.  The normal policy is `production`. The evaluation policy
    `eval_calls_variant_c` requires explicit server configuration and
    opt-in; never expose arbitrary policy selection to ordinary users.
8.  If a field is unavailable, omit it or say "Not available"; never
    invent a count, timestamp, title, URL, or confidence score.
9.  The known permission-only edge ("minimal privileges ... to query job
    metadata APIs") remains a validation limitation and must not be
    hidden.
10. The two-hop origin-mapper demonstration is supported in isolated
    evaluation configuration; do not claim it is enabled by the
    production default.

------------------------------------------------------------------------

# 2. Global visual system

## 2.1 Color tokens

  Token              Hex         Use
  ------------------ ----------- -------------------------------
  `bg-void`          `#070B14`   Page background
  `bg-shell`         `#0B1120`   Navigation and outer shell
  `bg-panel`         `#101A2C`   Main panels
  `bg-elevated`      `#152238`   Hovered/raised surfaces
  `bg-input`         `#0B1424`   Inputs
  `border-subtle`    `#24324A`   Panel outlines
  `border-strong`    `#344663`   Selected or emphasized panels
  `text-primary`     `#F1F5FF`   Main text
  `text-secondary`   `#A3B2CB`   Supporting text
  `text-muted`       `#71819D`   Secondary metadata
  `indigo`           `#818CF8`   Primary actions, selection
  `indigo-deep`      `#6366F1`   Active nav and emphasis
  `cyan`             `#67E8F9`   Active graph route, focus
  `teal`             `#5EEAD4`   Source/evidence accent
  `green`            `#4ADE80`   Healthy/supported state
  `amber`            `#FBBF24`   Partial/uncertain state
  `red`              `#FB7185`   Error/blocked state
  `graph-muted`      `#52627C`   Non-selected graph context

Use semantic colors sparingly. Do not make every panel glow. Glow is
reserved for selected path elements and the primary action.

### Glow recipes

``` css
/* Use for selected path edges, not every edge */
box-shadow: 0 0 0 1px rgba(103, 232, 249, .28),
            0 0 18px rgba(103, 232, 249, .10);

/* Use for the main action */
box-shadow: 0 0 0 1px rgba(129, 140, 248, .35),
            0 8px 28px rgba(99, 102, 241, .20);
```

## 2.2 Typography

-   UI font: Inter; fallback `ui-sans-serif, system-ui, sans-serif`.
-   Technical text: `ui-monospace, SFMono-Regular, Consolas, monospace`.
-   Page heading: 28--32 px, weight 650--700.
-   Section heading: 15--18 px, weight 600.
-   Body: 14--16 px, line-height 1.5.
-   Metadata: 11--13 px, muted.
-   Evidence quote: 14--15 px, line-height 1.7; prioritize readability
    over compactness.
-   IDs and predicates: 12 px monospace.

## 2.3 Spacing, dimensions, radii

  Token                             Value
  --------------------- -----------------
  `space-1`                          4 px
  `space-2`                          8 px
  `space-3`                         12 px
  `space-4`                         16 px
  `space-5`                         20 px
  `space-6`                         24 px
  `space-8`                         32 px
  `space-10`                        40 px
  `sidebar-width`         248 px expanded
  `sidebar-collapsed`               72 px
  `topbar-height`                   64 px
  `inspector-width`           360--420 px
  `panel-radius`                    14 px
  `control-radius`                  10 px
  `button-height`                   40 px
  `input-height`                    52 px

Use 1 px borders, subtle background shifts, and limited shadows. Avoid
stacking multiple thick borders.

## 2.4 State language

  -----------------------------------------------------------------------
  State                   Appearance              Wording
  ----------------------- ----------------------- -----------------------
  Source-backed           Teal/green dot and      "Source-backed"
                          outline                 

  Inferred hypothesis     Amber dot, dashed       "Inferred hypothesis"
                          accent                  

  Partial                 Amber badge             "Partial result"

  Abstained               Neutral/amber panel     "No supported
                                                  conclusion"

  Insufficient evidence   Amber/neutral panel     "Insufficient evidence"

  Predicate unverified    Dashed edge and warning "Predicate not
                          icon                    verified"

  Human-reviewed          Separate badge only     "Human-reviewed"
                          after real review       

  Production policy       Slate badge             "Production policy"

  Evaluation policy       Violet badge with       "Evaluation mode"
                          explicit label          

  Offline/degraded        Red/amber icon plus     "Offline" / "Degraded"
                          text                    
  -----------------------------------------------------------------------

Color must never be the only signal.

------------------------------------------------------------------------

# 3. Global app shell

## 3.1 Desktop layout

``` text
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│  ◈ COMPANY BRAIN       Workspace: Demo ▾                       Search ⌘K   ● API status  │ 64px
├───────────────┬──────────────────────────────────────────────────────────────────────────┤
│               │                                                                          │
│  ◈ Command    │  PAGE CONTENT                                                           │
│    Center     │                                                                          │
│               │                                                                          │
│  ◎ Impact     │                                                                          │
│    Radar      │                                                                          │
│               │                                                                          │
│  ◷ Reports    │                                                                          │
│               │                                                                          │
│  ◇ Knowledge  │                                                                          │
│    Explorer   │                                                                          │
│               │                                                                          │
│  ▤ Library    │                                                                          │
│               │                                                                          │
│  ⚙ Observatory│                                                                          │
│               │                                                                          │
│               │                                                                          │
│  ───────────  │                                                                          │
│  ● Connected  │                                                                          │
│  v0.x · Help  │                                                                          │
└───────────────┴──────────────────────────────────────────────────────────────────────────┘
   248px                                      flexible content area
```

### Shell behavior

-   Sidebar fixed at 248 px on desktop; collapse to 72 px with icon
    labels on hover/tooltips.
-   Topbar 64 px high. Left side has brand and optional
    workspace/environment selector. Right side has global search only if
    search is implemented, API status, and help.
-   Content max-width is 1600 px for reports/settings; Impact Radar can
    use the full available width.
-   Active nav gets an indigo-tinted surface and a 2 px cyan/indigo left
    marker.
-   Sidebar footer displays API status, build/version if available, and
    a help link.
-   The policy badge belongs on investigation/report screens where
    policy affects the answer, not necessarily globally if its value is
    unavailable.

### Responsive shell

-   `≥1280 px`: full sidebar.
-   `768–1279 px`: collapsible 72 px rail by default.
-   `<768 px`: topbar plus drawer navigation; no fixed desktop sidebar.

------------------------------------------------------------------------

# 4. Screen 1 --- Command Center

## Purpose

A compelling landing page that gets a user from opening the app to
asking a useful question in under ten seconds. It should feel curated,
not like a grid of meaningless KPIs.

## Desktop mockup

``` text
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│ COMMAND CENTER                                                   Sunday, 18 October      │
│ Understand how your systems connect. Investigate the impact before the change.            │
│                                                                                          │
│ ┌──────────────────────────────────────────────────────────────────────────────────────┐ │
│ │ ✦ What could break if we change...?                                                   │ │
│ │ [ Ask about a service, API, pipeline, or system...                           ] [Run ↗]│ │
│ │                                                                                      │ │
│ │ Suggested: [origin-mapper] [Authentication] [job metadata APIs]                      │ │
│ └──────────────────────────────────────────────────────────────────────────────────────┘ │
│                                                                                          │
│ ┌──────────────────────────────┐ ┌──────────────────────────────┐ ┌────────────────────┐ │
│ │ GRAPH CONNECTIVITY           │ │ ACTIVE POLICY                │ │ EVIDENCE MODE      │ │
│ │ ● Connected / Unknown        │ │ Production                   │ │ Source passages    │ │
│ │ Last check only if measured  │ │ CALLS not traversable        │ │ Linked per edge    │ │
│ └──────────────────────────────┘ └──────────────────────────────┘ └────────────────────┘ │
│                                                                                          │
│ ┌────────────────────────────────────────────┐ ┌─────────────────────────────────────┐ │
│ │ START AN INVESTIGATION                     │ │ RECENT INVESTIGATIONS               │ │
│ │                                            │ │                                     │ │
│ │ 01  Trace a service dependency              │ │ Only show persisted records         │ │
│ │ 02  Inspect an ambiguous entity            │ │ Otherwise show the empty state      │ │
│ │ 03  Review a source-backed path             │ │                                     │ │
│ └────────────────────────────────────────────┘ └─────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

### Layout dimensions

-   Page padding: 32 px desktop, 20 px tablet, 16 px mobile.
-   Hero/composer max-width: 1040 px, full width on mobile.
-   Composer: 52--60 px input height; prompt helper row beneath.
-   Status cards: three columns, each min-width 220 px, gap 16 px.
-   Lower cards: 1.1fr / 0.9fr split, collapse to one column under 1000
    px.

### Components

1.  **Greeting/mission header:** concise purpose statement, not fake
    personalization.
2.  **Investigation composer:** same reusable component as Impact Radar;
    supports submit/loading/error.
3.  **Suggestion chips:** use only queries tested against the deployed
    graph.
4.  **Connectivity card:** use an actual graph health check; if only API
    health exists, say "API reachable; graph status not independently
    checked."
5.  **Policy card:** actual active policy. Under production, explain
    that some predicates (including `CALLS`) are not traversable.
6.  **Evidence card:** explain that each displayed edge has a linked
    passage when response evidence exists.
7.  **Recent investigations:** render only if persistent history exists.
    Otherwise use a designed empty state with "Run your first
    investigation".

### Empty state

``` text
          ◇
   Your investigation space
   Ask a question to reveal the dependency path behind a change.
   [ Start an investigation ↗ ]
```

### States

-   **Loading:** composer button spinner and "Starting
    investigation...".
-   **API degraded:** inline banner with retry action; preserve the
    question.
-   **No history:** intentional empty state, not fake sample rows.
-   **No graph health endpoint:** status card says "Not independently
    measured."

------------------------------------------------------------------------

# 5. Screen 2 --- Impact Radar (signature experience)

This screen deserves the most engineering and design time.

## 5.1 Desktop layout and dimensions

At 1440 × 900: - topbar: 64 px; - page header: 84--100 px; - composer:
64 px plus 12 px helper row; - workspace below: remaining viewport
height; - left graph area: `minmax(0, 1fr)`; - right inspector: 390
px; - bottom path tray: 180--240 px, collapsible; - workspace gap: 16
px; - panel radius: 14 px.

## 5.2 Main mockup

``` text
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│ IMPACT RADAR                           [Production policy]  [Evidence-first mode]          │
│ Investigate the downstream impact of a change across connected systems.                  │
│ ┌──────────────────────────────────────────────────────────────────────────────────────┐ │
│ │ ✦ What could break if we change origin-mapper?                             [Investigate]│ │
│ └──────────────────────────────────────────────────────────────────────────────────────┘ │
│                                                                                          │
│ ┌───────────────────────────────────────────────────────────────┐ ┌────────────────────┐ │
│ │ DEPENDENCY TOPOLOGY                       [Fit] [−] [+] [⋯]   │ │ INVESTIGATION       │ │
│ │                                                               │ │                     │ │
│ │       ┌────────────────────┐                                  │ │ Partial result      │ │
│ │       │ Release Pipeline   │                                  │ │ 2-hop path found    │ │
│ │       │ PIPELINE           │                                  │ │                     │ │
│ │       └─────────┬──────────┘                                  │ │ PATH SUMMARY        │ │
│ │                 │ CALLS  ── cyan active route                  │ │ Release Pipeline    │ │
│ │                 ▼                                              │ │   → Origin Mapper   │ │
│ │       ╔════════════════════╗                                   │ │   → Build APIs      │ │
│ │       ║  Origin Mapper     ║  ← selected node glow             │ │                     │ │
│ │       ╚═════════╤══════════╝                                   │ │ EVIDENCE            │ │
│ │                 │ DEPENDS_ON                                  │ │ 2 linked passages   │ │
│ │                 ▼                                              │ │                     │ │
│ │       ┌────────────────────┐                                  │ │ LIMITATIONS         │ │
│ │       │ Build Metadata APIs│                                  │ │ Same source chunk   │ │
│ │       │ DATA               │                                  │ │ Not human-reviewed  │ │
│ │       └────────────────────┘                                  │ │                     │ │
│ │                                                               │ │ [Open report ↗]     │ │
│ │ [Overview] [Path list] [Evidence map]                          │ └────────────────────┘ │
│ └───────────────────────────────────────────────────────────────┘                        │
│                                                                                          │
│ ┌──────────────────────────────────────────────────────────────────────────────────────┐ │
│ │ PATHS  01 selected                                                                  ▴ │ │
│ │ [01  Release Pipeline → Origin Mapper → Build APIs] [2 hops] [Source-backed*]         │ │
│ │ [02  Other returned path...]                  Show only if actually returned          │ │
│ └──────────────────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

**Important:** This is an illustrative layout. If production policy
returns only one hop, the graph must show only that actual path. Do not
display the two-hop example unless the active environment and API
response actually return it.

## 5.3 Graph canvas visual rules

### Nodes

-   **Service:** rounded rectangle with small service icon.
-   **Pipeline:** rounded rectangle with pipeline glyph.
-   **Data/API:** cylinder-inspired icon or compact rounded card; avoid
    relying on shape alone.
-   **Team/Role:** person/group icon.
-   **Unknown or ambiguous type:** neutral shape with an ambiguity
    badge.
-   Node title: 13--15 px semibold; type label: 10--11 px uppercase and
    muted.
-   Selected node: 1 px cyan border plus restrained outer glow.
-   Unselected connected nodes: normal panel.
-   Context nodes: lower contrast, but maintain accessible contrast.
-   Ambiguous entity: amber marker and explicit label.

### Edges

-   Arrowheads always visible; direction is not decorative.
-   Edge label is the semantic relationship predicate (`CALLS`,
    `DEPENDS_ON`, `AFFECTS`, `PART_OF_SYSTEM`), never the physical graph
    type `RELATES`.
-   Source-backed and validator-supported edge: solid line plus status
    label.
-   Inferred/unverified edge: dashed line and warning icon.
-   Blocked/not traversable: only show in a diagnostics/context mode,
    clearly styled as excluded; never make it look like an active impact
    path.
-   Hover shows predicate, source/target, and evidence availability.
-   Click selects edge and opens its evidence.
-   Keyboard focus on edge exposes the same inspector action.
-   Active path gets cyan/indigo line and subtle glow; unrelated context
    stays slate.
-   Avoid continuous animation. Use a short path-draw transition on
    result load and a subtle pulse on selected edge only.

### Canvas controls

-   Fit graph to view.
-   Zoom in/out.
-   Reset to default.
-   Toggle labels only if there is a real compact/expanded mode.
-   "Show context" toggle only if contextual edges are actually fetched.
-   Copy path action copies the actual ordered entity/predicate
    sequence.
-   Full-screen canvas is optional; do not delay the demo for it.

## 5.4 Right investigation inspector

Tabs: - **Summary:** status, path count, hop count, caveats. - **Path:**
selected ordered path with relationship labels. - **Evidence:** one
evidence block per hop. - **Diagnostics:** IDs and validation details;
collapsed by default.

Summary card must show: - `answer_status`
(answered/partial/abstained/insufficient evidence); - selected path hop
count from actual response; - `claim_status`; - predicate/evidence
status when returned; - explicit limitations such as same-document
evidence, unresolved identity, or unverified relationship.

Do not invent a numeric confidence percentage unless a calibrated score
is provided.

## 5.5 Bottom path tray

-   Collapsible horizontal strip or compact list.
-   Each path item has a number, ordered entity sequence, hop count,
    status, and caveat indicator.
-   Selecting a path updates graph highlighting and inspector.
-   Sorting may prioritize supported paths, but inferred paths remain
    accessible and labelled.
-   If there are no paths, replace the tray with an abstention/empty
    state.

## 5.6 Interaction flow

``` mermaid
flowchart TD
  A[Enter impact question] --> B[Submit to API]
  B --> C{Response status}
  C -->|Answered or partial| D[Render returned paths]
  C -->|Abstained| E[Explain abstention]
  C -->|Insufficient evidence| F[Show missing evidence]
  C -->|HTTP/config error| G[Error panel and retry]
  D --> H[Select path]
  H --> I[Highlight graph route]
  I --> J[Select edge]
  J --> K[Open exact passage]
  K --> L[Show validator status and caveats]
  L --> M[Open full report]
```

## 5.7 Evidence inspector design

``` text
┌────────────────────────────────────────────────────┐
│ EDGE EVIDENCE                                  [×] │
│ Origin Mapper  ── DEPENDS_ON ──►  Build Metadata   │
│                                                    │
│ PREDICATE STATUS   ● Supported by validator       │
│ IMPACT ELIGIBILITY ● Eligible under active policy │
│                                                    │
│ SOURCE PASSAGE                                    │
│ ┌────────────────────────────────────────────────┐ │
│ │ “origin-mapper microservice (lightweight Go    │ │
│ │ lambda) that merges build metadata across      │ │
│ │ internal buildkite/jenkins/job-run APIs...”    │ │
│ └────────────────────────────────────────────────┘ │
│                                                    │
│ Source: actual document title/path if available    │
│ Chunk ID: 0857…                         [Copy]      │
│ Evidence ID: ev_881…                     [Copy]     │
│                                                    │
│ ⚠ Machine-validated; not independently human-reviewed│
│ [Show technical details ▾]                         │
└────────────────────────────────────────────────────┘
```

The quote above is an example from the existing demo. Render it only
when the matching evidence record is present. The exact passage must
come from `edge_evidence[].passage` joined by `evidence_id`.

### Evidence inspector states

-   **Verified quotation:** display quote and the actual
    quote-validation result.
-   **Missing evidence:** show "No source passage is available for this
    relationship."
-   **Quote not verified:** show warning; do not render it as a
    confirmed source quote.
-   **Multiple evidence records:** list each separately.
-   **Missing source title:** show chunk/evidence IDs only; don't
    fabricate a title.
-   **Copied:** show a short toast; if copy fails, preserve selectable
    text.

## 5.8 Ambiguity and abstention states

### Ambiguous entity

``` text
┌──────────────────────────────────────────────┐
│ ENTITY IDENTITY NEEDS REVIEW                 │
│ Several entities may match this mention.     │
│ We did not merge them automatically.         │
│                                              │
│ Candidate A  [Inspect source]                │
│ Candidate B  [Inspect source]                │
│                                              │
│ No impact path asserted from this ambiguity. │
└──────────────────────────────────────────────┘
```

### No supported path

``` text
       ◌
  No supported path found
  The active policy or available evidence did not support
  a dependency chain for this question.
  [Inspect related evidence] [Try another question]
```

Only render candidate/source actions if the backend supports them.

------------------------------------------------------------------------

# 6. Screen 3 --- Investigation Report

## Purpose

Turn a live investigation into a clear, shareable artifact for an
engineering review or change advisory meeting.

## Desktop mockup

``` text
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ ← Impact Radar     INVESTIGATION REPORT                  [Copy link]* [Export PDF]*  │
│                                                                                      │
│ What could break if we change origin-mapper?                                         │
│ Run date/time only if persisted · Policy: Evaluation mode / Production policy         │
│                                                                                      │
│ ┌──────────────────────────────────────────────────────────────────────────────────┐ │
│ │ PARTIAL RESULT                                                                    │ │
│ │ One supported path was returned under the selected policy. Review the evidence   │ │
│ │ and limitations before using this as a change decision.                          │ │
│ └──────────────────────────────────────────────────────────────────────────────────┘ │
│                                                                                      │
│ IMPACT PATH                                                                          │
│ Release Pipeline ──CALLS──► Origin Mapper ──DEPENDS_ON──► Build Metadata APIs        │
│                                                                                      │
│ HOP 1                              HOP 2                                              │
│ [Relationship details]             [Relationship details]                            │
│ [Exact source passage]             [Exact source passage]                             │
│                                                                                      │
│ LIMITATIONS                                                                          │
│ • Both quotations originate from the same source chunk.                              │
│ • Relationship binding is machine-validated, not independently human-reviewed.       │
│ • Policy-specific: CALLS may not be traversable under production defaults.           │
│                                                                                      │
│ [Back to graph] [Copy investigation summary]                                          │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

## Report components

1.  **Report header:** original question, generated/persisted timestamp
    only if known, active policy.
2.  **Status callout:** partial/answered/abstained/insufficient evidence
    with explanation.
3.  **Path overview:** graph and accessible ordered list.
4.  **Hop-by-hop evidence:** source passage, evidence ID, chunk ID,
    predicate and direction.
5.  **Limitations:** same-document evidence, machine validation,
    ambiguity, unsupported edges, policy constraints.
6.  **Technical appendix:** graph/entity IDs and diagnostics behind
    disclosure.
7.  **Export/share actions:** proposed until real export or persistence
    exists.

### Report export implementation options

-   **MVP:** "Copy report summary" copies a plain-text/Markdown summary
    built from actual response fields.
-   **Later:** PDF/Markdown export, permanent share link, and saved
    report history.
-   Never show a working-looking Export PDF button before export is
    implemented.

------------------------------------------------------------------------

# 7. Screen 4 --- Knowledge Explorer

## Purpose

Let an engineer inspect what the graph knows about an entity, where it
was mentioned, and which relationships connect it to other entities.

## Layout mockup

``` text
┌─────────────────────────────────────────────────────────────────────────────────────┐
│ KNOWLEDGE EXPLORER                                              [Entity] [Document] │
│ Search the graph and inspect the evidence behind each entity.                        │
│ ┌─────────────────────────────────────────────────────────────────────────────────┐ │
│ │ Search entities or documents...                                          [⌕]   │ │
│ └─────────────────────────────────────────────────────────────────────────────────┘ │
│ ┌────────────────────────┐ ┌─────────────────────────────┐ ┌───────────────────────┐ │
│ │ RESULTS                │ │ ENTITY PROFILE              │ │ RELATIONSHIPS          │ │
│ │                        │ │                             │ │                       │ │
│ │ origin-mapper          │ │ ◈ origin-mapper             │ │ Release Pipeline      │ │
│ │ Service                │ │ Type: Service               │ │   ── CALLS ──►        │ │
│ │                        │ │ Aliases: source-grounded    │ │ origin-mapper         │ │
│ │ job metadata APIs      │ │ Mentioned in: source chunks │ │                       │ │
│ │ Data                   │ │ Evidence links: actual IDs  │ │ origin-mapper         │ │
│ │                        │ │                             │ │   ── DEPENDS_ON ──►   │ │
│ │ Release Pipeline       │ │ [Open source mention]       │ │ Build metadata APIs   │ │
│ └────────────────────────┘ └─────────────────────────────┘ └───────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

## Dimensions and behavior

-   Search bar full width, 48 px high.
-   Three columns at ≥1440 px: results 260 px, profile minmax(300 px,
    1fr), relationships 380 px.
-   At 1024--1439 px: results 240 px, remaining profile and
    relationships split.
-   At \<900 px: results become a top section; profile and relationships
    stack.
-   Search results show entity type and exact matching snippet only if
    returned.
-   Entity profile shows canonical name, aliases if stored, type, source
    mentions, and IDs in technical details.
-   Relationship panel shows directed edges and evidence state.
-   Distinguish canonical alias from a merely similar name.
-   If the current API lacks entity/document search, treat this screen
    as **proposed** and do not add dead UI controls. Build the backend
    endpoint or hide the page until supported.

------------------------------------------------------------------------

# 8. Screen 5 --- System Observatory

## Purpose

Provide trustworthy operational visibility without becoming a fake
metrics dashboard.

## Mockup

``` text
┌────────────────────────────────────────────────────────────────────────────────────┐
│ SYSTEM OBSERVATORY                                      [Refresh checks]             │
│ Service health and evidence pipeline diagnostics.                                    │
│                                                                                    │
│ ┌────────────────────┐ ┌────────────────────┐ ┌─────────────────────────────────┐ │
│ │ API HEALTH         │ │ GRAPH CONNECTION   │ │ ACTIVE TRAVERSAL POLICY         │ │
│ │ ● Reachable        │ │ ● / Unknown        │ │ Production / Evaluation         │ │
│ │ /health result     │ │ Independently      │ │ Actual resolved server setting │ │
│ └────────────────────┘ └────────────────────┘ └─────────────────────────────────┘ │
│                                                                                    │
│ EVIDENCE PIPELINE                                                                   │
│ Quote validation: measured value only   Predicate checks: measured value only      │
│ Graph counts: actual read-only query   Last run: timestamp only if recorded       │
│                                                                                    │
│ RECENT DIAGNOSTICS                                                                  │
│ [Timestamp] [Request ID] [Safe error summary]                                      │
│                                                                                    │
│ CONFIGURATION (REDACTED)                                                            │
│ Graph name: [if safe]   Policy: [resolved name]   Secrets: never displayed         │
└────────────────────────────────────────────────────────────────────────────────────┘
```

## Rules

-   Separate API reachability from database connectivity.
-   A health endpoint that does not query FalkorDB must not label the
    graph "healthy".
-   Display only metrics the backend actually calculates.
-   Do not expose environment dumps, API keys, tokens, passwords, or
    full connection strings.
-   Include a "last checked" time only if the check timestamp is
    actually tracked.
-   Configuration errors should be clear and sanitized.
-   A production policy indicator should reflect resolved server
    configuration, not client-supplied values.

### Status card states

-   **Connected:** health probe succeeded.
-   **Degraded:** probe succeeds but a dependency or capability is
    unavailable.
-   **Offline:** probe failed.
-   **Unknown:** no independent probe exists.
-   **Misconfigured:** safe configuration resolver returns a
    configuration error.

------------------------------------------------------------------------

# 9. Screen 6 --- Investigation Library

## Purpose

A home for prior investigations, report retrieval, and repeatable
review. This screen depends on persistent backend storage.

## Mockup

``` text
┌────────────────────────────────────────────────────────────────────────────────────┐
│ INVESTIGATION LIBRARY                                       [New investigation ↗]   │
│ Revisit previous dependency investigations.                                         │
│                                                                                    │
│ [Search question or entity...] [Status ▾] [Date ▾] [Policy ▾]                      │
│                                                                                    │
│ QUESTION                          STATUS       PATHS    POLICY       DATE           │
│ What could break if we change…    Partial      1        Evaluation   Actual date     │
│ What depends on Authentication?   Abstained    0        Production   Actual date     │
│ What uses job metadata APIs?      Answered     3        Production   Actual date     │
│                                                                                    │
│ [Select row] [Open report] [Compare]* [Delete]*                                     │
└────────────────────────────────────────────────────────────────────────────────────┘
```

Asterisk actions are proposed and must remain hidden until implemented.

## Behavior

-   Search questions/entities; filter by response status, date, and
    policy only if fields are stored.
-   Each row opens the stored response, not a silently rerun
    investigation.
-   Compare two investigations only if snapshots and a comparison model
    exist.
-   Delete only if a deliberate delete operation and confirmation flow
    exist.
-   Preserve the original policy, response, and evidence references for
    historical reproducibility.
-   If history persistence is absent, show an intentional "History isn't
    persisted in this build" state with a CTA back to Impact Radar.

------------------------------------------------------------------------

# 10. Global interaction specifications

## 10.1 Buttons

-   Primary: indigo fill, white label, restrained indigo glow on hover.
-   Secondary: dark surface, subtle border.
-   Tertiary: text/icon button.
-   Destructive: red treatment, confirmation required.
-   Disabled: visibly disabled and not clickable.
-   Loading: keep button width stable, show spinner and concise progress
    text.
-   Never use a button style for an action that has no handler.

## 10.2 Inputs

-   Default: dark input surface, subtle border.
-   Focus: cyan/indigo ring visible against the background.
-   Invalid: red border plus text explanation; do not rely on border
    alone.
-   Search fields support clear action if a clear handler exists.
-   Keyboard shortcuts must be documented and must not conflict with
    browser defaults.

## 10.3 Drawers and modals

-   Evidence drawer: 400 px on desktop, full-height, full-screen on
    mobile.
-   Modal max-width: 560 px for confirmation/short forms.
-   Close with Escape and visible close button.
-   Keep focus trapped in modal and return focus to the invoking
    control.
-   Avoid nested modals; use drawers for evidence and details.

## 10.4 Toasts

-   Copy success: "Evidence ID copied".
-   Recoverable failure: "Could not copy. Select the text to copy
    manually."
-   API failure: use a persistent inline error, not only a disappearing
    toast.
-   Toasts should not contain secrets or raw stack traces.

## 10.5 Loading

-   Skeletons match final panel geometry.
-   Keep the question visible during loading.
-   Do not animate fake graph edges before the API returns them.
-   Use a short route-draw transition only after the returned path is
    known.

## 10.6 Keyboard/accessibility

-   Tab through navigation, composer, path list, graph controls,
    evidence controls.
-   Use semantic headings and landmarks.
-   Graph interactions must have a list-based alternative.
-   Use visible focus rings, high contrast, and reduced-motion support.
-   Announce loading/completion through an appropriate live region.
-   Respect `prefers-reduced-motion`.
-   Color must never be the only evidence/status signal.

------------------------------------------------------------------------

# 11. Responsive behavior

  -----------------------------------------------------------------------
  Width                               Layout
  ----------------------------------- -----------------------------------
  ≥1440 px                            Full sidebar, spacious graph and
                                      inspector, bottom path tray

  1280--1439 px                       Full sidebar, inspector 360 px

  1024--1279 px                       Collapsed sidebar, graph and
                                      inspector if readable

  768--1023 px                        Tablet: graph first, inspector
                                      below or drawer

  \<768 px                            Single column; path list primary;
                                      graph collapsible; evidence
                                      full-screen drawer
  -----------------------------------------------------------------------

### Mobile Impact Radar order

1.  Question composer.
2.  Overall result/status banner.
3.  Path list.
4.  Collapsible graph.
5.  Selected edge evidence.
6.  Technical diagnostics.

Do not attempt to shrink the entire desktop graph to phone width.

------------------------------------------------------------------------

# 12. Component architecture and implementation guidance

Keep the existing React/Vite/TypeScript project. Avoid a wholesale
rewrite or adding state-management libraries just for visual polish.

## Proposed component tree

``` text
App
├── AppShell
│   ├── TopBar
│   ├── SidebarNavigation
│   └── RouteOutlet
├── CommandCenterPage
│   ├── PageHeader
│   ├── InvestigationComposer
│   ├── EnvironmentStatusCards
│   └── RecentInvestigationsOrEmptyState
├── ImpactRadarPage
│   ├── InvestigationComposer
│   ├── InvestigationStatusBanner
│   ├── ImpactWorkspace
│   │   ├── ImpactGraph
│   │   ├── InvestigationInspector
│   │   └── EvidenceDrawer
│   └── PathTray
├── InvestigationReportPage
│   ├── ReportHeader
│   ├── PathOverview
│   ├── HopEvidenceSection
│   └── LimitationsPanel
├── KnowledgeExplorerPage
│   ├── EntitySearch
│   ├── SearchResults
│   ├── EntityProfile
│   └── RelationshipNeighborhood
├── SystemObservatoryPage
│   ├── HealthCards
│   ├── PolicyCard
│   └── SafeDiagnostics
└── InvestigationLibraryPage
    ├── InvestigationFilters
    ├── InvestigationTable
    └── LibraryEmptyState
```

## Suggested source organization

Adapt existing files instead of duplicating or splitting everything in
one pass:

``` text
frontend/src/
  app/
    App.tsx
    routes.tsx
  components/
    shell/
      AppShell.tsx
      TopBar.tsx
      SidebarNavigation.tsx
    investigation/
      InvestigationComposer.tsx
      InvestigationStatusBanner.tsx
      ImpactGraph.tsx
      PathTray.tsx
      PathList.tsx
      RelationshipInspector.tsx
      EvidenceDrawer.tsx
      AmbiguityPanel.tsx
    shared/
      StatusBadge.tsx
      CopyButton.tsx
      EmptyState.tsx
      ErrorPanel.tsx
      Skeleton.tsx
  pages/
    CommandCenterPage.tsx
    ImpactRadarPage.tsx
    InvestigationReportPage.tsx
    KnowledgeExplorerPage.tsx
    SystemObservatoryPage.tsx
    InvestigationLibraryPage.tsx
  lib/
    api.ts
    responseMapper.ts
  types/
    investigation.ts
  styles/
    tokens.css
    globals.css
```

This is a target architecture, not a requirement to refactor the current
five-file frontend before the demo.

## State model

Use a small, explicit state model: - `question` - `requestStatus`:
idle/loading/success/error - `investigationResponse` -
`selectedPathId` - `selectedEvidenceId` - `activeInspectorTab` -
`graphViewport` - `activePage`

Keep response data as received, with a typed mapping layer. Do not copy
evidence by array index or invent default statuses for absent fields.

## Graph rendering

Choose one graph library compatible with React and the required
node/edge interaction. Before adopting it: - confirm arrow direction
support; - custom node and edge rendering; - keyboard/accessibility
fallback; - stable layout; - acceptable performance for the returned
subgraph; - license and install compatibility.

Do not build a graph renderer from scratch for the deadline. The path
list is the reliable fallback.

## Styling approach

-   Centralize design tokens in CSS variables.
-   Use consistent panel, button, badge, and typography primitives.
-   Avoid inline hard-coded colors scattered across pages.
-   Add reduced-motion styles.
-   Use CSS grid for major layouts and flex for internal alignment.
-   Avoid adding a second component library if ShadCN or an existing
    design system is already present.

------------------------------------------------------------------------

# 13. API and response mapping rules

  -----------------------------------------------------------------------
  UI need                             API source/rule
  ----------------------------------- -----------------------------------
  Overall result state                `answer_status`

  Path status                         Actual `claim_status` and path
                                      diagnostics

  Hop count                           Returned `hops` or path length

  Predicate                           Semantic `rel_type`

  Source passage                      `edge_evidence[].passage` joined by
                                      `evidence_id`

  Evidence ID                         `evidence_id`

  Chunk ID                            Exact schema field in the response

  Predicate validation                `predicate_verified` and associated
                                      reason when present

  Limitations                         Actual response diagnostics

  Entity type                         Actual returned type

  Active policy                       Server configuration metadata;
                                      never trust a user-supplied policy
                                      label
  -----------------------------------------------------------------------

### Error mapping

-   `400`: show input/request validation message.
-   `404`: show resource not found if that status is actually returned.
-   `422`: show validation details safe for users.
-   `500 invalid_configuration`: state that the server's traversal
    configuration is invalid; do not suggest the user can fix it by
    changing the question.
-   Network/timeout: preserve question and offer retry.
-   `200` with `partial`, `abstained`, or `insufficient_evidence`: treat
    as a valid investigation result, not an application error.

------------------------------------------------------------------------

# 14. Demo choreography

The interface should tell a coherent story in 3--4 minutes.

## Act 1 --- Ask

Open Command Center. Enter: **"What could break if we change
origin-mapper?"**

Show the active policy badge before submitting. Do not conceal whether
this is production or evaluation mode.

## Act 2 --- Explore

Show the returned path as a graph and ordered list. Select the first
edge and inspect its source passage. Select the second edge and inspect
its own passage. Show evidence IDs and chunk IDs in technical details.

## Act 3 --- Be honest about limits

Explain that the two-hop path is available in the isolated evaluation
configuration; production defaults still exclude `CALLS`. Both edges are
machine-validated, not independently human-reviewed, and share a source
chunk. Mention the known permission-only dependency limitation when
relevant.

## Act 4 --- Demonstrate caution

Run a known ambiguous or unsupported query. Show abstention/insufficient
evidence instead of fabricating a dependency. Only use queries verified
against the deployed graph and active policy.

### Fallback

-   Capture a screen recording of the known-good end-to-end flow.
-   Keep a static report from a real response as a fallback, clearly
    labelled as a captured run.
-   Never fake a live API result or claim a screenshot is current if it
    is not.

------------------------------------------------------------------------

# 15. MVP sequencing

## Phase A --- Essential demo polish

1.  App shell, sidebar, topbar, tokens, typography.
2.  Command Center composer connected to existing API.
3.  Impact Radar graph/path list and evidence drawer.
4.  Status, empty, loading, and error states.
5.  Policy label and limitation display.
6.  Responsive layout and keyboard support.
7.  Test a fresh-browser deployed flow.

## Phase B --- Complete-platform structure

1.  Investigation Report composed from actual response.
2.  System Observatory using real health/config data.
3.  Knowledge Explorer only after confirming backend endpoints.
4.  Investigation Library only after persistence exists.
5.  Route-level tests and accessibility review.

## Phase C --- Later polish

-   Saved report export and comparison.
-   Entity neighborhood filters.
-   Search shortcuts.
-   Graph layout controls.
-   Persistent history and tags.
-   More advanced graph filtering.

Do not implement all six screens as fake placeholders just to make the
navigation look complete. A smaller number of working screens is more
convincing than six nonfunctional pages.

------------------------------------------------------------------------

# 16. Definition of done

## Visual

-   [ ] Midnight navy/indigo/cyan tokens are consistent.
-   [ ] Graph path is visually dominant but not noisy.
-   [ ] Selected path, selected edge, and context edges are distinct.
-   [ ] Evidence panel is readable and visually tied to its edge.
-   [ ] Layout works at desktop, tablet, and mobile widths.
-   [ ] Focus, hover, disabled, loading, and error states are styled.

## Functional

-   [ ] Question submits to the actual API.
-   [ ] UI displays the actual response without fabricated metrics.
-   [ ] Evidence joins by `evidence_id`.
-   [ ] Each edge opens its own passage.
-   [ ] Partial/abstained/insufficient states are understandable.
-   [ ] Production/evaluation mode is accurately shown.
-   [ ] No inert buttons or fake links.
-   [ ] The two-hop path is only shown when returned by the active
    configuration.
-   [ ] Knowledge/history pages are backed by real APIs or clearly
    marked unavailable.

## Safety and correctness

-   [ ] Generated `fact` is never shown as source quotation.
-   [ ] "Source-backed" is not labelled "human verified".
-   [ ] Permission-only relationship limitation is not hidden.
-   [ ] Production policy defaults remain unchanged.
-   [ ] No secrets or stack traces appear in the UI.
-   [ ] README documents setup and evaluation-only configuration
    accurately.

------------------------------------------------------------------------

# Final design recommendation

Make **Impact Radar** the signature experience: a wide midnight graph
canvas, a compact right-side investigation inspector, a bottom path
tray, and an evidence drawer that makes every edge inspectable. Use the
Command Center as the fast entry point, the Report as the shareable
artifact, and the other three screens as honest extensions backed by
real capabilities.

The visual ambition should come from the graph interaction, strong
typography, synchronized evidence inspection, clear state design, and
polished transitions---not from fake metrics, unnecessary animations, or
unsupported controls.
