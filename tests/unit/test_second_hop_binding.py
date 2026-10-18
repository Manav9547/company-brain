"""The origin-mapper second hop, and the weak candidates it must not lift.

The target sentence is real corpus text from
`dsid_5d54f5f89bbc48a5b06b8dead39729b3`. For a long time no edge was
bound to it: the extractor produced two origin-mapper edges bound to a
commit-message fragment and a privilege checklist item instead, neither
of which asserts the dependency.

These tests are deterministic -- no graph, no LLM. They pin the
behaviour the prompt change is supposed to produce and, just as
importantly, pin that the weak candidates stay weak.

    python -m pytest tests/unit/test_second_hop_binding.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from relationship_validator import validate_with_fallback  # noqa: E402

DOC_ID = "dsid_5d54f5f89bbc48a5b06b8dead39729b3"

# The sentence that actually asserts the dependency, and the quote the
# extractor must bind to it: it has to contain BOTH endpoints, or
# endpoint binding fails downstream however exact the quote is.
TARGET_QUOTE = (
    "origin-mapper microservice (lightweight Go lambda) that merges build "
    "metadata across internal buildkite/jenkins/job-run APIs")
SUBJECT = "origin-mapper microservice"
OBJECT = "internal buildkite/jenkins/job-run APIs"

# The two pre-existing candidates. Each is verbatim source text, and
# neither establishes the dependency.
COMMIT_FRAGMENT = "initial service with buildkite and jenkins adapters"
PRIVILEGE_CHECKLIST = (
    "minimal privileges for origin-mapper to query job metadata APIs")


def source_text() -> str:
    for path in (PROJECT_ROOT / "data" / "benchmark" / "cache"
                 / "documents").glob("*/*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload["doc_id"] == DOC_ID:
            return payload["content"]
    return ""


# -- the positive case --------------------------------------------------


def test_the_target_quote_is_verbatim_source_text():
    text = source_text()
    if not text:
        pytest.skip("cached corpus not present")
    assert TARGET_QUOTE in text, "the quote is not verbatim in the document"


def test_the_second_hop_verifies_from_its_own_sentence():
    verdict = validate_with_fallback(
        source_name=SUBJECT, target_name=OBJECT, predicate="DEPENDS_ON",
        sentence=TARGET_QUOTE, source_type="Service", target_type="Service")
    assert verdict.endpoint_binding_status == "both_in_sentence"
    assert verdict.predicate_support_status == "supported"
    assert verdict.direction_support_status == "as_stated"
    assert verdict.eligible_for_strong_impact


def test_a_quote_missing_the_subject_cannot_verify():
    """Why rule 2a exists.

    The first attempt returned only "merges build metadata across
    internal buildkite/jenkins/job-run APIs". Exact, and useless: the
    subject is not in it, so endpoint binding fails.
    """
    truncated = ("merges build metadata across internal "
                 "buildkite/jenkins/job-run APIs")
    verdict = validate_with_fallback(
        source_name=SUBJECT, target_name=OBJECT, predicate="DEPENDS_ON",
        sentence=truncated)
    assert verdict.endpoint_binding_status != "both_in_sentence"
    assert not verdict.eligible_for_strong_impact


# -- the weak candidates must NOT be lifted -----------------------------


def test_the_commit_fragment_still_does_not_establish_the_dependency():
    """'initial service with buildkite and jenkins adapters' says an
    adapter exists. That is not a statement that the service depends
    on those systems."""
    for target in ("buildkite", "jenkins"):
        verdict = validate_with_fallback(
            source_name="origin-mapper", target_name=target,
            predicate="DEPENDS_ON", sentence=COMMIT_FRAGMENT,
            source_type="Service", target_type="Platform")
        assert not verdict.eligible_for_strong_impact, (
            f"commit fragment was upgraded for {target}")


def test_the_privilege_checklist_verdict_is_unchanged_by_this_work():
    """A recorded disagreement, pinned rather than resolved.

    "minimal privileges for origin-mapper to query job metadata APIs"
    is a security-review checklist item. The CALLS policy evaluation
    labelled it `operational_permission` -- it scopes a privilege
    rather than asserting an architecture.

    The validator reads it the other way: the cue "query" sits between
    two bound endpoints in the stated direction, so it grades the
    sentence supported. That is defensible too, since having privileges
    *to query* presupposes querying.

    What matters for this change is narrower and is what the test
    asserts: the verdict comes from the pre-existing "query" cue, not
    from anything added for the second hop. The candidate was not
    upgraded because the new edge exists. The underlying disagreement
    about checklist items is recorded in
    docs/origin-mapper-second-hop-report.md, not settled here.
    """
    verdict = validate_with_fallback(
        source_name="origin-mapper", target_name="job metadata APIs",
        predicate="DEPENDS_ON", sentence=PRIVILEGE_CHECKLIST,
        source_type="Service", target_type="Service")
    assert verdict.matched_cue is not None
    assert "quer" in verdict.matched_cue.lower(), (
        "the verdict should rest on the long-standing 'query' cue, not on "
        f"a cue added for the second hop (got {verdict.matched_cue!r})")


def test_the_privilege_checklist_is_still_not_traversable_in_production():
    """Whatever the validator thinks of the sentence, the edge the
    graph holds for it is RELATED_TO, which production never
    traverses. That is what keeps it out of an impact path."""
    from evidence import DEPENDENCY_PREDICATES

    assert "RELATED_TO" not in DEPENDENCY_PREDICATES


# -- the new cue must not over-reach ------------------------------------


@pytest.mark.parametrize("sentence,why", [
    ("A merges the records.", "bare 'merges' with no source complement"),
    ("A does not merge data across B.", "negated"),
    ("A may merge data across B next quarter.", "hypothetical"),
    ("A and B were merged into one team.", "organisational, not a data flow"),
])
def test_the_merge_cue_does_not_over_reach(sentence, why):
    verdict = validate_with_fallback(
        source_name="A", target_name="B", predicate="DEPENDS_ON",
        sentence=sentence)
    assert not verdict.eligible_for_strong_impact, why


def test_merge_across_is_recognised_only_with_its_complement():
    from relationship_validator import has_cue

    assert has_cue("X merges data across Y", "DEPENDS_ON")
    assert has_cue("X aggregates metadata from Y", "DEPENDS_ON")
    assert not has_cue("X merges the two records", "DEPENDS_ON")


# -- one target, not three ----------------------------------------------


def test_the_slash_joined_api_family_stays_one_target():
    """Rule 1c. Splitting 'internal a/b/c APIs' into three dependencies
    would invent claims the sentence does not make -- the same error the
    gold set recorded for 'Hosted/Dedicated/Private'."""
    assert "/" in OBJECT
    verdict = validate_with_fallback(
        source_name=SUBJECT, target_name=OBJECT, predicate="DEPENDS_ON",
        sentence=TARGET_QUOTE, source_type="Service", target_type="Service")
    assert verdict.eligible_for_strong_impact
    # A single member of the list is not independently grounded here.
    for member in ("buildkite", "jenkins"):
        single = validate_with_fallback(
            source_name=SUBJECT, target_name=member, predicate="DEPENDS_ON",
            sentence=TARGET_QUOTE, source_type="Service",
            target_type="Platform")
        assert not single.eligible_for_strong_impact, (
            f"{member} was grounded independently from a slash list")


# -- production policy untouched ----------------------------------------


def test_the_production_allowlist_is_unchanged():
    from evidence import DEPENDENCY_PREDICATES
    from retrieval import TRAVERSABLE_REL_TYPES

    assert set(DEPENDENCY_PREDICATES) == {
        "DEPENDS_ON", "PART_OF_SYSTEM", "AFFECTS"}
    assert "CALLS" not in TRAVERSABLE_REL_TYPES


def test_the_experimental_gate_is_still_not_in_production():
    for name in ("investigation.py", "api.py", "retrieval.py"):
        source = (PROJECT_ROOT / "scripts" / name).read_text(encoding="utf-8")
        assert "impact_type_gate" not in source
