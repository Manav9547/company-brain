"""Select a reproducible subset of EnterpriseRAG-Bench and write a manifest.

Selection is biased toward documents the benchmark itself names as
ground truth for a question (`expected_doc_ids`). Those documents come
with a question, a gold answer and a list of answer facts, which makes
the resulting graph checkable against something other than our own
opinion of it.

Deterministic: same arguments produce the same manifest. No random
seed is involved -- candidates are ordered by source type then row
index and taken round-robin, so the set is reproducible and spread
across source types rather than clustered.

    python scripts/select_benchmark_subset.py --limit 8
    python scripts/select_benchmark_subset.py --limit 30 --max-rows 25000

Transfer cost is bounded by --max-rows; see benchmark_adapter for the
cost table. Documents already cached cost nothing.
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from benchmark_adapter import (  # noqa: E402
    MANIFEST_PATH,
    MAX_STREAM_ROWS,
    AdapterError,
    Manifest,
    assert_unique_document_ids,
    fetch_rows,
    normalize,
    register_source_hints,
)
from inspect_dataset import HF_REPO, documents_file, load_questions  # noqa: E402


def build_candidate_index(max_rows: int):
    """Ground-truth documents within the streaming budget.

    Returns (candidates_by_source, doc_to_questions, source_of_doc).
    Reads only doc_id and source_type -- no content.
    """
    parquet = documents_file()
    table = parquet.read(columns=["doc_id", "source_type"])
    doc_ids = table.column("doc_id").to_pylist()
    sources = table.column("source_type").to_pylist()

    questions = load_questions()
    qids = questions.column("question_id").to_pylist()
    expected = questions.column("expected_doc_ids").to_pylist()

    doc_to_questions = defaultdict(list)
    for qid, docs in zip(qids, expected):
        for doc in docs or []:
            doc_to_questions[doc].append(qid)

    position = {}
    for index, doc_id in enumerate(doc_ids):
        position.setdefault(doc_id, index)

    candidates = defaultdict(list)
    source_of_doc = {}
    for doc_id, question_ids in doc_to_questions.items():
        index = position.get(doc_id)
        if index is None or index >= max_rows:
            continue
        candidates[sources[index]].append((index, doc_id, tuple(question_ids)))
        source_of_doc[doc_id] = sources[index]

    for source in candidates:
        candidates[source].sort()
    return dict(candidates), doc_to_questions, source_of_doc


def choose(candidates: dict, limit: int) -> list:
    """Round-robin across source types for spread, deepest-last."""
    ordered_sources = sorted(candidates, key=lambda s: (-len(candidates[s]), s))
    chosen: list = []
    cursor = {s: 0 for s in ordered_sources}
    while len(chosen) < limit:
        progressed = False
        for source in ordered_sources:
            if len(chosen) >= limit:
                break
            index = cursor[source]
            if index < len(candidates[source]):
                chosen.append(candidates[source][index])
                cursor[source] += 1
                progressed = True
        if not progressed:
            break
    return sorted(chosen)


def main() -> int:
    parser = argparse.ArgumentParser(description="Select a benchmark subset.")
    parser.add_argument("--limit", type=int, default=8, help="documents to select")
    parser.add_argument(
        "--max-rows",
        type=int,
        default=MAX_STREAM_ROWS,
        help=f"cap stream depth (default {MAX_STREAM_ROWS:,})",
    )
    parser.add_argument("--out", type=Path, default=MANIFEST_PATH)
    args = parser.parse_args()

    print("=" * 68)
    print("Selecting an EnterpriseRAG-Bench subset")
    print("=" * 68)
    print(f"\nTarget      {args.limit} documents")
    print(f"Stream cap  row {args.max_rows:,}")

    print("\nIndexing ground-truth documents (doc_id + source_type only)...")
    candidates, doc_to_questions, source_of_doc = build_candidate_index(args.max_rows)
    if not candidates:
        print("FAIL - no ground-truth documents within the stream cap")
        return 1

    total = sum(len(v) for v in candidates.values())
    print(f"  {total} candidates across {len(candidates)} source types")
    for source in sorted(candidates):
        print(f"    {source:<14} {len(candidates[source]):>4}")

    chosen = choose(candidates, args.limit)
    if len(chosen) < args.limit:
        print(
            f"\n  note: only {len(chosen)} candidates available "
            f"within row {args.max_rows:,}"
        )

    register_source_hints({doc: source_of_doc[doc] for _, doc, _ in chosen})

    print(f"\nFetching {len(chosen)} documents (streaming, stops early)...")
    wanted = {doc_id: index for index, doc_id, _ in chosen}

    def progress(done, target):
        if done % 8192 == 0:
            pct = 100 * min(done, target) / max(target, 1)
            print(f"    row {done:,} / {target:,} ({pct:.0f}%)", flush=True)

    try:
        rows = fetch_rows(wanted, max_rows=args.max_rows, progress=progress)
    except AdapterError as exc:
        print(f"FAIL - {exc}")
        return 1

    records = []
    for index, doc_id, question_ids in chosen:
        try:
            records.append(normalize(rows[doc_id], index, question_ids))
        except AdapterError as exc:
            print(f"  SKIP {doc_id}: {exc}")

    try:
        assert_unique_document_ids(records)
    except AdapterError as exc:
        print(f"FAIL - {exc}")
        return 1

    manifest = Manifest(
        dataset=HF_REPO,
        revision="main@69916e31c68aa5963c00248fd7f0bc12d04fd235",
        licence="MIT (benchmark data must not appear in training corpora)",
        selection={
            "method": "ground-truth documents from questions.expected_doc_ids, "
            "round-robin across source types, ordered by row index",
            "limit": args.limit,
            "max_stream_rows": args.max_rows,
            "candidates_considered": total,
            "deterministic": True,
        },
        records=[r.to_manifest_entry() for r in records],
    )
    path = manifest.write(args.out)

    print(f"\nSelected: {manifest.summary()}")
    print("\n  row      source         chars  questions  title")
    print("  " + "-" * 64)
    for record in records:
        print(
            f"  {record.row_index:<8,} {record.source_type:<12} "
            f"{len(record.content):>6,}  {len(record.question_ids):>8}  "
            f"{record.title[:28]}"
        )

    absent = records[0].missing_metadata() if records else []
    print(f"\nMetadata absent from every record (not published): {absent}")
    print(f"Manifest written to {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
