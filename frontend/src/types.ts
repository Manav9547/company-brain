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
