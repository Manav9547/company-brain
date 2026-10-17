"""Recover a source sentence locally when the model's quote is unusable.

Phase G2.2 fallback. The quote-first extractor depends on the model
copying text exactly. This path does not: given a relationship and its
chunk, it finds the chunk's own sentences, keeps those naming both
resolved endpoints in prose, and returns the best candidate with its
offsets in the chunk.

What it deliberately does not do
--------------------------------
It does not call a sentence ``source_backed`` because both names and a
cue word appear in it. That is the co-occurrence mistake Phase G
measured. Selection only nominates a candidate; the same deterministic
validation every other occurrence faces still decides the status.

Ranking features are ranking signals, not probabilities of truth, and
are reported as such. When two candidates are equally plausible the
occurrence is marked ambiguous rather than resolved by arbitrary
tie-break.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from content_retrieval import _SENTENCE_SPLIT
from relationship_validator import has_cue, has_cue_between, mentions


@dataclass
class SentenceCandidate:
    """One sentence of a chunk, with why it was or was not chosen."""

    text: str
    start: int
    end: int
    names_subject: bool = False
    names_object: bool = False
    subject_is_path_only: bool = False
    object_is_path_only: bool = False
    has_predicate_cue: bool = False
    cue_between_endpoints: bool = False
    score: float = 0.0
    features: dict = field(default_factory=dict)

    @property
    def binds_both_endpoints(self) -> bool:
        return self.names_subject and self.names_object

    @property
    def path_only(self) -> bool:
        """Both endpoints present, but at least one only inside a path."""
        return self.subject_is_path_only or self.object_is_path_only


@dataclass
class FallbackResult:
    selected: SentenceCandidate | None
    candidates: list[SentenceCandidate]
    ambiguous: bool
    reason: str

    @property
    def found(self) -> bool:
        return self.selected is not None


def split_with_offsets(text: str) -> list[tuple[str, int, int]]:
    """Sentences plus their exact offsets in the chunk.

    Offsets matter: the evidence record stores them, and a reader must
    be able to slice the chunk and get the quote back. Uses the
    project's splitter so this sees the same sentences the live
    retrieval path sees, including the literal ``\\n`` escapes that
    ingested chunk text actually contains.
    """
    if not text:
        return []
    spans, cursor = [], 0
    for separator in _SENTENCE_SPLIT.finditer(text):
        piece = text[cursor:separator.start()]
        if piece.strip():
            spans.append(_trimmed(text, cursor, separator.start()))
        cursor = separator.end()
    if text[cursor:].strip():
        spans.append(_trimmed(text, cursor, len(text)))
    return spans


def _trimmed(text: str, start: int, end: int) -> tuple[str, int, int]:
    """Drop surrounding whitespace while keeping offsets truthful."""
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return text[start:end], start, end


def _name_state(sentence: str, name: str) -> tuple[bool, bool]:
    """(named in prose, present only as a path fragment)."""
    prose = mentions(sentence, name, allow_path_fragment=False)
    any_form = mentions(sentence, name, allow_path_fragment=True)
    return bool(prose), bool(any_form) and not prose


def find_sentence_evidence(
    chunk_text: str, subject_name: str, object_name: str, predicate: str,
    *, subject_aliases=(), object_aliases=(),
) -> FallbackResult:
    """Nominate the sentence most likely to state this relationship."""
    subjects = [subject_name, *subject_aliases]
    objects = [object_name, *object_aliases]
    candidates: list[SentenceCandidate] = []

    for text, start, end in split_with_offsets(chunk_text):
        subject_prose = any(_name_state(text, n)[0] for n in subjects if n)
        object_prose = any(_name_state(text, n)[0] for n in objects if n)
        subject_path = (not subject_prose) and any(
            _name_state(text, n)[1] for n in subjects if n)
        object_path = (not object_prose) and any(
            _name_state(text, n)[1] for n in objects if n)

        if not (subject_prose or object_prose or subject_path or object_path):
            continue

        candidate = SentenceCandidate(
            text=text, start=start, end=end,
            names_subject=subject_prose, names_object=object_prose,
            subject_is_path_only=subject_path, object_is_path_only=object_path,
            has_predicate_cue=has_cue(text, predicate),
            cue_between_endpoints=has_cue_between(
                text, subject_name, object_name, predicate),
        )
        # Transparent, inspectable features. Not a probability.
        candidate.features = {
            "endpoint_coverage": int(subject_prose) + int(object_prose),
            "predicate_cue": int(candidate.has_predicate_cue),
            "cue_between_endpoints": int(candidate.cue_between_endpoints),
            "path_only_endpoint": int(candidate.path_only),
        }
        candidate.score = (
            2.0 * candidate.features["endpoint_coverage"]
            + 1.0 * candidate.features["predicate_cue"]
            + 2.0 * candidate.features["cue_between_endpoints"]
            - 1.0 * candidate.features["path_only_endpoint"]
        )
        candidates.append(candidate)

    candidates.sort(key=lambda c: (-c.score, c.start))
    usable = [c for c in candidates if c.binds_both_endpoints]

    if not usable:
        path_blocked = [c for c in candidates if c.path_only]
        reason = (
            "both endpoints appear, but at least one only inside a path "
            "or filename, which is not a statement about the entity"
            if path_blocked else
            "no sentence in the chunk names both endpoints in prose")
        return FallbackResult(None, candidates, False, reason)

    best = usable[0]
    tied = [c for c in usable if c.score == best.score]
    if len(tied) > 1 and best.cue_between_endpoints:
        # Several sentences state it equally well; which occurrence the
        # edge refers to is genuinely undetermined.
        return FallbackResult(
            best, candidates, True,
            f"{len(tied)} sentences state this relationship equally well; "
            "the intended occurrence is undetermined")

    return FallbackResult(
        best, candidates, False,
        "highest-ranked sentence naming both endpoints in prose; "
        "selection only nominates a candidate, validation decides status")
