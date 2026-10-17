"""Adapter from EnterpriseRAG-Bench records to the Company Brain pipeline.

What the published dataset actually provides
--------------------------------------------
`data/documents/test.parquet` has exactly four columns:

    doc_id  source_type  title  content

There are **no** timestamps, URLs, authors or permission fields. The
quickstart mentions "rich metadata" under `generated_data/` in the
GitHub repo, but that is the generator's working directory and is not
part of the published dataset. So the metadata the Day 2 milestone asks
to preserve is preserved where it exists (`doc_id`, `source_type`,
`title`) and recorded as explicitly unavailable where it does not.
Nothing is invented.

Two upstream facts the adapter has to handle
--------------------------------------------
1. **`doc_id` is not unique.** 511,962 rows carry 511,958 distinct ids.
   Four ids are reused, three of them across *different* source types
   (confluence/hubspot, confluence/google_drive, confluence/jira) and
   one within jira. They are different documents sharing an id, so the
   adapter namespaces its own key and refuses to emit a colliding one
   silently.

2. **The file is one 2.5 GB row group with no page index.** Random
   access to `content` is impossible; pages decompress sequentially
   from the start of the column chunk. Reading document N therefore
   costs roughly `N/511962 * 1382 MB` of transfer. The file is ordered
   by source type, so the cost of reaching each type is fixed:

       confluence       0 MB     google_drive   391 MB
       fireflies       14 MB     hubspot        459 MB
       github          41 MB     jira           499 MB
       gmail           63 MB     linear         516 MB
                                 slack          611 MB

   `MAX_STREAM_ROWS` caps how deep a selection will read. Fetched
   documents are cached locally so a rerun costs nothing.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BENCHMARK_DIR = PROJECT_ROOT / "data" / "benchmark"
CACHE_DIR = BENCHMARK_DIR / "cache" / "documents"
MANIFEST_PATH = BENCHMARK_DIR / "manifest.json"

# Stop streaming here. Row 25,000 reaches confluence, fireflies, github
# and the start of gmail for about 68 MB. Raise it deliberately, knowing
# the cost table above -- tickets (jira) start at roughly 499 MB.
MAX_STREAM_ROWS = 25_000

# Namespace prefix for document ids in the graph. Keeps benchmark data
# distinguishable from the synthetic Day 1 smoke document ("smoke:").
ID_PREFIX = "erb"

_SAFE = re.compile(r"[^a-z0-9_]+")


class AdapterError(RuntimeError):
    """The dataset did not look the way the adapter requires."""


@dataclass(frozen=True)
class BenchmarkRecord:
    """One dataset record, normalized.

    Fields the published dataset does not provide are ``None`` rather
    than guessed. ``metadata_available`` records which is which so the
    report can state it without re-deriving it.
    """

    doc_id: str
    source_type: str
    title: str
    content: str

    # Present in the dataset:
    content_sha256: str = ""
    row_index: int = -1

    # Not published by this dataset. Kept as explicit nulls so the
    # pipeline has a slot for them when a source does provide them.
    timestamp: str | None = None
    url: str | None = None
    author: str | None = None
    permissions: str | None = None

    # Linkage to the benchmark's own ground truth.
    question_ids: tuple[str, ...] = ()

    @property
    def document_id(self) -> str:
        """Stable, namespaced id used as the graph's Document.id.

        ``doc_id`` alone is unsafe: four are reused upstream. Pairing it
        with ``source_type`` resolves three of the four collisions; the
        remaining jira/jira pair is caught by
        :func:`assert_unique_document_ids`.
        """
        source = _SAFE.sub("_", (self.source_type or "unknown").casefold())
        return f"{ID_PREFIX}:{source}:{self.doc_id}"

    def missing_metadata(self) -> list[str]:
        return [
            name
            for name in ("timestamp", "url", "author", "permissions")
            if getattr(self, name) is None
        ]

    def to_manifest_entry(self) -> dict:
        entry = asdict(self)
        entry.pop("content")  # the manifest records provenance, not text
        entry["document_id"] = self.document_id
        entry["content_chars"] = len(self.content)
        entry["metadata_absent"] = self.missing_metadata()
        entry["question_ids"] = list(self.question_ids)
        return entry


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def assert_unique_document_ids(records: list[BenchmarkRecord]) -> None:
    """Refuse to proceed when two records would share a graph id.

    A silent collision would make one document overwrite the other on
    ingest and look exactly like successful idempotency.
    """
    counts = Counter(r.document_id for r in records)
    clashes = sorted(doc_id for doc_id, n in counts.items() if n > 1)
    if clashes:
        raise AdapterError(
            "records collide on document_id: "
            + ", ".join(clashes)
            + ". doc_id is not unique upstream; disambiguate before ingesting."
        )


def normalize(row: dict, row_index: int, question_ids=()) -> BenchmarkRecord:
    """Build a record from a raw dataset row, preserving what exists."""
    title = (row.get("title") or "").strip()
    content = row.get("content") or ""
    doc_id = (row.get("doc_id") or "").strip()
    source_type = (row.get("source_type") or "").strip()

    if not doc_id:
        raise AdapterError(f"row {row_index} has no doc_id")
    if not content.strip():
        raise AdapterError(f"row {row_index} ({doc_id}) has empty content")

    return BenchmarkRecord(
        doc_id=doc_id,
        source_type=source_type,
        title=title,
        content=content,
        content_sha256=sha256(content),
        row_index=row_index,
        question_ids=tuple(question_ids),
    )


def to_ingest_text(record: BenchmarkRecord) -> str:
    """The text handed to the SDK.

    A small provenance header is prepended so the source type and id are
    visible to extraction and inside the chunk itself. Everything in the
    header comes from the record; nothing is fabricated.
    """
    header = [
        f"# {record.title}" if record.title else "# (untitled)",
        "",
        f"Source type: {record.source_type}",
        f"Dataset document ID: {record.doc_id}",
    ]
    if record.timestamp:
        header.append(f"Timestamp: {record.timestamp}")
    if record.url:
        header.append(f"URL: {record.url}")
    if record.author:
        header.append(f"Author: {record.author}")
    header.extend(["", record.content])
    return "\n".join(header)


# -- Fetching ----------------------------------------------------------


def cache_path(doc_id: str, source_type: str) -> Path:
    source = _SAFE.sub("_", (source_type or "unknown").casefold())
    return CACHE_DIR / source / f"{doc_id}.json"


def load_cached(doc_id: str, source_type: str) -> dict | None:
    path = cache_path(doc_id, source_type)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def save_cached(row: dict, row_index: int) -> None:
    path = cache_path(row["doc_id"], row["source_type"])
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(row)
    payload["_row_index"] = row_index
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def fetch_rows(
    wanted: dict[str, int],
    *,
    max_rows: int = MAX_STREAM_ROWS,
    batch_size: int = 2048,
    progress=None,
) -> dict[str, dict]:
    """Fetch specific rows by doc_id, streaming and stopping early.

    ``wanted`` maps doc_id -> row index. Cached documents are returned
    without any network access. The stream stops as soon as the deepest
    uncached target has been passed.
    """
    from inspect_dataset import documents_file

    found: dict[str, dict] = {}
    outstanding = {}
    for doc_id, index in wanted.items():
        cached = load_cached(doc_id, _source_hint(doc_id, wanted))
        if cached:
            found[doc_id] = cached
        else:
            outstanding[doc_id] = index

    if not outstanding:
        return found

    deepest = max(outstanding.values())
    if deepest >= max_rows:
        raise AdapterError(
            f"target row {deepest:,} exceeds MAX_STREAM_ROWS={max_rows:,}. "
            "Raise it deliberately; see the transfer-cost table in this "
            "module's docstring."
        )

    parquet = documents_file()
    by_index = {index: doc_id for doc_id, index in outstanding.items()}
    offset = 0
    for batch in parquet.iter_batches(
        batch_size=batch_size, columns=["doc_id", "source_type", "title", "content"]
    ):
        rows = batch.to_pylist()
        for i, row in enumerate(rows):
            index = offset + i
            if index in by_index and row["doc_id"] == by_index[index]:
                save_cached(row, index)
                found[row["doc_id"]] = dict(row, _row_index=index)
        offset += len(rows)
        if progress:
            progress(offset, deepest)
        if offset > deepest:
            break

    missing = set(outstanding) - set(found)
    if missing:
        raise AdapterError(f"rows not found for doc_ids: {sorted(missing)}")
    return found


_SOURCE_HINTS: dict[str, str] = {}


def _source_hint(doc_id: str, wanted) -> str:
    """Source type for a doc_id, when the caller recorded one."""
    return _SOURCE_HINTS.get(doc_id, "unknown")


def register_source_hints(mapping: dict[str, str]) -> None:
    """Tell the cache which source type each doc_id belongs to."""
    _SOURCE_HINTS.update(mapping)


# -- Manifest ----------------------------------------------------------


@dataclass
class Manifest:
    dataset: str
    revision: str
    licence: str
    selection: dict
    records: list[dict] = field(default_factory=list)

    def write(self, path: Path = MANIFEST_PATH) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return path

    @staticmethod
    def read(path: Path = MANIFEST_PATH) -> "Manifest":
        data = json.loads(path.read_text(encoding="utf-8"))
        return Manifest(**data)

    def summary(self) -> str:
        types = Counter(r["source_type"] for r in self.records)
        return (
            f"{len(self.records)} documents, "
            f"{len(types)} source types: {dict(types)}"
        )


def records_from_manifest(manifest: Manifest) -> list[BenchmarkRecord]:
    """Rebuild records from the manifest plus the local cache.

    Fails loudly if a cached document's content no longer hashes to the
    value recorded at selection time -- that would silently change what
    gets ingested.
    """
    records: list[BenchmarkRecord] = []
    for entry in manifest.records:
        cached = load_cached(entry["doc_id"], entry["source_type"])
        if cached is None:
            raise AdapterError(
                f"{entry['doc_id']} missing from the cache; "
                "re-run select_benchmark_subset.py"
            )
        record = normalize(
            cached,
            entry.get("row_index", -1),
            question_ids=entry.get("question_ids", ()),
        )
        if record.content_sha256 != entry["content_sha256"]:
            raise AdapterError(
                f"{entry['doc_id']} content hash changed since selection "
                f"(manifest {entry['content_sha256'][:12]}, "
                f"cache {record.content_sha256[:12]})"
            )
        records.append(record)
    assert_unique_document_ids(records)
    return records


def group_by_source(records: list[BenchmarkRecord]) -> dict[str, list]:
    grouped = defaultdict(list)
    for record in records:
        grouped[record.source_type].append(record)
    return dict(grouped)
