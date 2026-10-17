"""Chunk-level content retrieval with exact, auditable provenance.

Day 3 could answer "what depends on X" but not "what are the three
runtime precision settings" -- the graph holds organisational entities,
not the technical content inside documents. This retrieves the passage
itself.

Built on the FULLTEXT index FalkorDB already maintains on `Chunk.text`
(confirmed via `CALL db.indexes()`), so no new store and no vector
database. Queries are parameterized and bounded; nothing fetches the
whole graph into Python.

Two rules shape the design:

* **A quote is never invented.** Every excerpt is sliced out of the
  stored chunk text and verified to be a literal substring of it before
  it is returned. If that check fails the evidence is marked incomplete
  rather than emitted.
* **Generic words cannot carry a result.** The Day 3 evaluation scored a
  "hit" because the question contained the word *runtime* and the graph
  held an entity called `runtime`. Terms like runtime, service, system,
  project and team are tracked separately and cannot establish
  relevance on their own.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from enum import Enum

# Bounds. Callers cannot raise these.
MAX_QUERY_CHARS = 500
MAX_CONTENT_RESULTS = 50
DEFAULT_CONTENT_RESULTS = 10
MAX_EXCERPT_CHARS = 600

# Words that are too common in this corpus to mean anything on their
# own. Every one of these is a real entity name in the graph as well,
# which is exactly how the Day 3 false hit happened.
GENERIC_TOKENS = frozenset(
    {
        "runtime", "service", "services", "system", "systems", "project",
        "projects", "team", "teams", "customer", "customers", "user",
        "users", "api", "apis", "data", "request", "requests", "response",
        "responses", "process", "update", "updates", "change", "changes",
        "issue", "issues", "support", "platform", "product", "company",
        "redwood", "new", "use", "used", "using", "work", "works",
    }
)

STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "do", "does",
        "for", "from", "how", "in", "is", "it", "its", "of", "on", "or",
        "our", "that", "the", "this", "to", "was", "we", "what",
        "when", "where", "which", "who", "why", "with", "you", "your",
        "about", "did", "has", "have", "if", "into", "no", "so", "than",
        "then", "there", "these", "they", "was", "were", "will", "would",
        "can", "could", "should", "may", "might", "must",
    }
)

# Qualifiers that change a passage's meaning. An excerpt is widened to
# the full sentence so these are never cut away, and they are reported
# so a reader knows the passage is conditional.
QUALIFIER_PATTERN = re.compile(
    r"\b(not|never|no longer|cannot|can't|won't|unless|only|except|"
    r"proposed|proposal|may|might|could|should|proposed to|planned|"
    r"deprecated|proposed change|if |without|but not|rather than)\b",
    re.IGNORECASE,
)

_WORD = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.\-/]*")
# Ingested chunk text carries newlines as the literal two-character
# sequence backslash-n, not as real newlines (measured: 8 literal, 0
# real in a sample chunk). Without the third branch, paragraph breaks
# are invisible and unrelated statements merge into one pseudo-
# sentence, which lets a cue in one paragraph appear to relate two
# entities named in another.
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+|(?:\\n)+")
# Markdown and Jira-style headings seen in this corpus.
_HEADING = re.compile(r"^\s*(#{1,6}\s+.+|h[1-6]\.\s+.+|[A-Z][^\n]{0,70}\n[-=]{3,})\s*$")


class ContentError(RuntimeError):
    """Invalid content query."""


class RetrievalMode(str, Enum):
    """How candidate chunks are found. Orthogonal to relevance policy."""

    LEXICAL = "lexical"
    """FULLTEXT index over Chunk.text, IDF-weighted. The baseline."""

    VECTOR = "vector"
    """Cosine nearest neighbours over the Chunk.embedding index."""

    HYBRID = "hybrid"
    """Reciprocal-rank fusion of the two candidate lists."""


DEFAULT_RETRIEVAL_MODE = RetrievalMode.LEXICAL
"""Lexical stays the default until evaluation justifies a change and
the owner approves it."""

MAX_TOP_K = 50
DEFAULT_TOP_K = 10

# Reciprocal-rank fusion constant. 60 is the value from the original
# RRF paper and is used unchanged; it damps the influence of a single
# retriever's top rank without needing per-retriever calibration.
RRF_K = 60


def validate_mode(mode) -> "RetrievalMode":
    """Accept a mode name, reject anything else."""
    if mode is None or mode == "":
        return DEFAULT_RETRIEVAL_MODE
    if isinstance(mode, RetrievalMode):
        return mode
    try:
        return RetrievalMode(str(mode).strip().lower())
    except ValueError as exc:
        allowed = ", ".join(m.value for m in RetrievalMode)
        raise ContentError(
            f"unknown retrieval mode {mode!r}; allowed: {allowed}"
        ) from exc


def validate_top_k(top_k) -> int:
    if top_k is None:
        return DEFAULT_TOP_K
    if not isinstance(top_k, int) or isinstance(top_k, bool):
        raise ContentError("top_k must be an integer")
    if top_k < 1:
        raise ContentError("top_k must be at least 1")
    if top_k > MAX_TOP_K:
        raise ContentError(f"top_k must not exceed {MAX_TOP_K}")
    return top_k


def reciprocal_rank_fusion(ranked_lists: dict, k: int = RRF_K) -> list:
    """Fuse ranked candidate lists by rank, not by raw score.

    ``ranked_lists`` maps a retriever name to an ordered list of chunk
    ids, best first. Returns ``[(chunk_id, fused_score, {retriever:
    rank})]`` ordered best first.

    Rank-based because the two retrievers' scores are not comparable:
    the FULLTEXT index returns a relevance score where higher is
    better, the vector index returns a cosine *distance* where lower is
    better. Normalising them against each other would invent a
    calibration neither provides. RRF only needs the ordering.

    Ties break on chunk id, so the output is deterministic.
    """
    contributions: dict[str, dict[str, int]] = {}
    scores: dict[str, float] = {}
    for retriever, chunk_ids in ranked_lists.items():
        for rank, chunk_id in enumerate(chunk_ids, start=1):
            contributions.setdefault(chunk_id, {})[retriever] = rank
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    return sorted(
        ((cid, scores[cid], contributions[cid]) for cid in scores),
        key=lambda row: (-row[1], row[0]),
    )



class EvidenceStatus(str, Enum):
    EXACT_PASSAGE = "exact_passage"
    """The excerpt is a verified literal substring of the chunk."""

    BOUNDED_EXCERPT = "bounded_excerpt"
    """A verified substring, truncated at MAX_EXCERPT_CHARS."""

    INCOMPLETE = "incomplete"
    """The passage could not be recovered exactly. Never a quote."""


@dataclass(frozen=True)
class QueryTerms:
    """A query split into terms that can and cannot carry relevance."""

    raw: str
    specific: tuple[str, ...]
    generic: tuple[str, ...]

    @property
    def is_generic_only(self) -> bool:
        return not self.specific and bool(self.generic)

    @property
    def is_empty(self) -> bool:
        return not self.specific and not self.generic

    @property
    def all_terms(self) -> tuple[str, ...]:
        return self.specific + self.generic


def parse_query(text: str) -> QueryTerms:
    """Split a question into specific and generic terms."""
    if not isinstance(text, str) or not text.strip():
        raise ContentError("query must be a non-empty string")
    if len(text) > MAX_QUERY_CHARS:
        raise ContentError(f"query exceeds {MAX_QUERY_CHARS} characters")

    specific: list[str] = []
    generic: list[str] = []
    seen: set[str] = set()
    for match in _WORD.finditer(text):
        token = match.group(0).strip(".-/").casefold()
        if len(token) < 3 or token in STOPWORDS or token in seen:
            continue
        seen.add(token)
        (generic if token in GENERIC_TOKENS else specific).append(token)
    return QueryTerms(raw=text.strip(), specific=tuple(specific),
                      generic=tuple(generic))


def evidence_id(chunk_id: str, start: int, end: int, scope: str = "") -> str:
    """Stable id for one piece of evidence, so a claim can cite it.

    ``scope`` distinguishes evidence that happens to share a passage
    window. Without it, two different graph edges resolving to the same
    chunk offsets collide on one id -- observed in the audit, where
    ``Redwood API -[PART_OF_SYSTEM]-> Redwood Inference`` and
    ``customer -[DEPENDS_ON]-> Redwood API`` both cited
    ``ev_40b3a93af9ed9433``. Callers attaching evidence to an edge pass
    that edge's identity; content retrieval passes nothing, since a
    passage is its own scope there.

    Deterministic: the same chunk, offsets and scope always produce the
    same id.
    """
    digest = hashlib.sha256(
        f"{scope}|{chunk_id}:{start}:{end}".encode()
    ).hexdigest()
    return f"ev_{digest[:16]}"


def find_heading(text: str, before: int) -> str | None:
    """Nearest heading above an offset, as a source locator.

    These documents carry markdown (`## Purpose`) and Jira-style
    (`h2. Subject line options`) headings. Returns None when there is
    none -- a locator is never invented.
    """
    best = None
    for line_match in re.finditer(r"^[^\n]*$", text[:before], re.MULTILINE):
        line = line_match.group(0).strip()
        if not line:
            continue
        if re.match(r"^#{1,6}\s+\S", line) or re.match(r"^h[1-6]\.\s+\S", line):
            best = re.sub(r"^#{1,6}\s+|^h[1-6]\.\s+", "", line).strip()
    return best or None


def _sentences_with_offsets(text: str):
    """(sentence, start, end) for each sentence, offsets into `text`."""
    spans = []
    position = 0
    for piece in _SENTENCE_SPLIT.split(text):
        if not piece:
            continue
        found = text.find(piece, position)
        if found < 0:
            continue
        spans.append((piece, found, found + len(piece)))
        position = found + len(piece)
    return spans


def select_passage(text: str, terms: QueryTerms) -> tuple[str, int, int, int]:
    """Best sentence window for these terms.

    Returns (passage, start, end, specific_terms_matched). The window is
    whole sentences, so negation and qualifiers inside them survive --
    truncating to a keyword window is how "is not enabled by default"
    becomes "is enabled by default".
    """
    sentences = _sentences_with_offsets(text)
    if not sentences:
        return text[:MAX_EXCERPT_CHARS], 0, min(len(text), MAX_EXCERPT_CHARS), 0

    specific = set(terms.specific)
    generic = set(terms.generic)

    best_index = 0
    best_score = (-1, -1)
    for index, (sentence, _, _) in enumerate(sentences):
        lowered = sentence.casefold()
        hits_specific = sum(1 for t in specific if t in lowered)
        hits_generic = sum(1 for t in generic if t in lowered)
        score = (hits_specific, hits_generic)
        if score > best_score:
            best_score, best_index = score, index

    # Widen to neighbours while the budget allows, so a match that
    # depends on the previous sentence stays readable.
    start_index = end_index = best_index
    passage_start = sentences[best_index][1]
    passage_end = sentences[best_index][2]
    while True:
        grew = False
        if start_index > 0:
            candidate = sentences[start_index - 1][1]
            if passage_end - candidate <= MAX_EXCERPT_CHARS:
                start_index -= 1
                passage_start = candidate
                grew = True
        if end_index < len(sentences) - 1:
            candidate = sentences[end_index + 1][2]
            if candidate - passage_start <= MAX_EXCERPT_CHARS:
                end_index += 1
                passage_end = candidate
                grew = True
        if not grew:
            break

    return text[passage_start:passage_end], passage_start, passage_end, best_score[0]


@dataclass
class ContentEvidence:
    """One retrieved passage with everything needed to audit it."""

    evidence_id: str
    document_id: str
    document_path: str | None
    document_title: str | None
    source_type: str | None
    chunk_id: str
    chunk_index: int | None
    passage: str
    passage_start: int
    passage_end: int
    match_method: str
    score: float
    rank: int
    specific_terms_matched: tuple[str, ...] = ()
    generic_terms_matched: tuple[str, ...] = ()
    qualifiers_present: tuple[str, ...] = ()
    source_locator: str | None = None
    status: EvidenceStatus = EvidenceStatus.EXACT_PASSAGE
    limitations: list[str] = field(default_factory=list)
    retriever_ranks: dict = field(default_factory=dict)
    """Each retriever's rank for this chunk, kept for diagnostics."""

    def to_dict(self) -> dict:
        return {
            "evidence_id": self.evidence_id,
            "document_id": self.document_id,
            "document_path": self.document_path,
            "document_title": self.document_title,
            "source_type": self.source_type,
            "chunk_id": self.chunk_id,
            "chunk_index": self.chunk_index,
            "passage": self.passage,
            "passage_offsets": [self.passage_start, self.passage_end],
            "match_method": self.match_method,
            "score": self.score,
            "score_semantics": (
                "Lexical relevance from the FalkorDB FULLTEXT index on "
                "Chunk.text. Higher is a better lexical match within this "
                "result set only. It is NOT a probability and NOT "
                "comparable across different queries."
            ),
            "rank": self.rank,
            "specific_terms_matched": list(self.specific_terms_matched),
            "generic_terms_matched": list(self.generic_terms_matched),
            "qualifiers_present": list(self.qualifiers_present),
            "source_locator": self.source_locator,
            "retriever_ranks": self.retriever_ranks,
            "status": self.status.value,
            "limitations": self.limitations,
        }


@dataclass
class ContentResult:
    """The outcome of one content query."""

    query: str
    terms: QueryTerms
    evidence: list[ContentEvidence]
    method: str
    diagnostics: dict = field(default_factory=dict)
    abstained: bool = False
    abstain_reason: str | None = None
    limitations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "query": self.query,
            "query_terms": {
                "specific": list(self.terms.specific),
                "generic": list(self.terms.generic),
            },
            "method": self.method,
            "diagnostics": self.diagnostics,
            "abstained": self.abstained,
            "abstain_reason": self.abstain_reason,
            "count": len(self.evidence),
            "evidence": [e.to_dict() for e in self.evidence],
            "limitations": self.limitations,
        }
