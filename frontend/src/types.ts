/**
 * Mirrors the real `POST /investigations` response.
 *
 * Only fields the UI actually reads are declared. Two deliberate
 * omissions:
 *
 *  - `fact` is NOT declared. It is the model-generated string, and
 *    Phase G measured 0 of 186 as verbatim source text. Leaving it out
 *    of the type makes it impossible to render it as a quotation by
 *    accident.
 *  - nothing is optional-by-convenience; what the API may omit is
 *    typed `| null` so the UI has to handle it.
 */

export interface EntityRef {
  id: string;
  name: string;
  type?: string | null;
}

export interface Relationship {
  source: EntityRef;
  target: EntityRef;
  rel_type: string;
  /** Pre-existing trust contract, per edge. */
  verification_status: string;
  relationship_evidence: boolean;
  supports_impact_claim: boolean;
  evidence_id: string | null;
  /** Added in Workstream B: the real source text for this edge. */
  evidence_passage: string | null;
  evidence_document_title: string | null;
  evidence_chunk_id: string | null;
  /** Diagnostic only. False can mean "not checkable", not "false". */
  predicate_verified: boolean;
  predicate_status?: string | null;
  predicate_reason: string;
}

export interface ImpactPath {
  entities: EntityRef[];
  relationships: Relationship[];
  supports_impact_claim: boolean;
  claim_status?: string | null;
  path_evidence_status?: string | null;
  contains_unverified_edges?: boolean | null;
  edges_with_relationship_evidence?: number | null;
  edge_count?: number | null;
  caveat?: string | null;
}

export interface InvestigationResponse {
  question: string;
  mode_used: string;
  routing_reason: string;
  answer_status: "answered" | "partial" | "abstained" | "insufficient_evidence";
  summary: string;
  impact_paths: ImpactPath[];
  /** The citable passages, joined to edges by evidence_id. */
  edge_evidence: EdgeEvidence[];
  resolved_entity: EntityRef | null;
  ambiguities: EntityRef[];
  limitations: string[];
}

/** A backend failure the UI must show as a failure, never as "no results". */
export interface ApiFailure {
  kind: "http" | "network";
  status?: number;
  message: string;
}

/**
 * Mirrors `POST /ask`.
 *
 * `status` carries the whole point of the agent, so the UI must not
 * flatten it:
 *
 *  - `answered`  the answer cites evidence the tools actually returned
 *  - `abstained` the documents do not answer the question, and the
 *                agent declined to improvise. A success, not a failure.
 *  - `refused`   the agent tried to cite something that does not exist,
 *                and the answer was withheld. Never render the model's
 *                prose in this case.
 */
export interface AskResponse {
  question: string;
  answer: string;
  status: "answered" | "abstained" | "refused";
  /** Ids the answer cites, in the order it cites them. */
  evidence_ids: string[];
  /** Everything retrieved, so a reader can see what was not used. */
  available_evidence_ids: string[];
  /** id -> what it points at. Without this a citation is uncheckable. */
  evidence: Record<string, EvidenceRecord>;
  tool_calls: AgentToolCall[];
  violations: string[];
  limitations: string[];
}

export interface EvidenceRecord {
  passage?: string | null;
  source_sentence?: string | null;
  document_title?: string | null;
  document?: string | null;
  document_titles?: string[] | null;
  source_type?: string | null;
  source_types?: string[] | null;
  relationship?: string | null;
  source?: string | null;
  target?: string | null;
  fact?: string | null;
  chain?: string | null;
  claim_status?: string | null;
  predicate_verified?: boolean | null;
  caveat?: string | null;
  qualifiers_present?: string[] | null;
}

export interface AgentToolCall {
  name: string;
  arguments: Record<string, unknown>;
  evidence_ids: string[];
  summary: string;
}

/** One line of `POST /ask/stream`. */
export type AgentEvent =
  | { type: "thinking"; round: number }
  | { type: "tool_start"; name: string; arguments: Record<string, unknown> }
  | {
      type: "tool_end";
      name: string;
      arguments: Record<string, unknown>;
      summary: string;
      evidence_count: number;
    }
  | ({ type: "answer" } & AskResponse)
  | { type: "error"; error: string; message: string };

/**
 * `GET /health`.
 *
 * API health and graph health are separate fields on purpose: this
 * endpoint answering says nothing about FalkorDB being reachable, and
 * the UI must never infer one from the other.
 *
 * `traversal_policy` is null when configuration could not be read.
 * That is a real state -- "unknown" -- and must not render as
 * "production".
 */
export interface HealthResponse {
  status: "ok" | "degraded";
  graph_reachable: boolean;
  graph: string;
  entities: number | null;
  documents: number | null;
  relationships: number | null;
  detail: string | null;
  traversal_policy: string | null;
  evaluation_mode: boolean | null;
  traversable_predicates: string[];
}

/**
 * One entry of `edge_evidence`.
 *
 * Joined to a relationship by `evidence_id` and never by array
 * position: the same edge can appear in several paths, and positions
 * do not line up.
 */
export interface EdgeEvidence {
  evidence_id: string;
  edge: string;
  passage: string | null;
  chunk_id: string | null;
  document_ids: string[];
  document_titles: string[];
  source_types: string[];
}

/** One row of `GET /entities/search`. */
export interface EntityHit {
  id: string;
  name: string;
  type: string | null;
  aliases: string[];
  description: string | null;
  document_count: number | null;
}

export interface EntitySearchResponse {
  query: string;
  count: number;
  entities: EntityHit[];
  limitations: string[];
}

/**
 * `POST /investigations/impact` with `include_context`.
 *
 * Used by Knowledge Explorer for an entity's neighbourhood. Context
 * relationships are returned separately from impact candidates on
 * purpose: being connected is not the same as carrying impact.
 */
export interface NeighbourhoodResponse {
  resolved_entity: EntityRef | null;
  context_relationships: Relationship[];
  impact_candidates: unknown[];
  ambiguities: EntityRef[];
  limitations: string[];
}
