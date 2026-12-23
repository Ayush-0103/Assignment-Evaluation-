"""Stage 3 final batch: process ALL remaining eligible submissions in one
overall execution (no artificial 100/200/300 chunking - internal bounded
concurrency handles stability).

Reconciliation performed before running (see chat): downloads.db actually
held 750 already-processed submissions (not the 450 assumed), because
Stage 3E's 300-record batch had already executed and persisted but its
report was never delivered. True remaining, confirmed directly against
access.db minus downloads.db: 201 (185 Drive, 11 Docs, 5 Slides) - not 501.

Live network calls and real file I/O, by design - not part of the pytest
suite. Run by hand:

    .venv\\Scripts\\python scripts\\run_stage3_final_batch.py
"""

from __future__ import annotations

import json
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ingestion_agent import download_pipeline as dp  # noqa: E402
from ingestion_agent import pdf_retrieval  # noqa: E402
from ingestion_agent.download import http_download  # noqa: E402
from ingestion_agent.download_settings import load_download_settings  # noqa: E402
from ingestion_agent.records import IngestedSubmission  # noqa: E402

INGESTION_JSONL = Path(__file__).resolve().parents[1] / "data" / "output" / "stage1_92daadea96c0.jsonl"
COLLISION_ROWS = {10, 39, 102, 475, 979, 1053, 194, 435, 541, 246, 535, 854, 547, 548, 856}
MULTI_URL_ROW = 964


class CountingTransport:
    def __init__(self, inner):
        self._inner = inner
        self.total_calls = 0
        self.retried_calls = 0
        self._seen_urls: set[str] = set()

    def __call__(self, url, timeout, max_bytes):
        self.total_calls += 1
        if url in self._seen_urls:
            self.retried_calls += 1
        self._seen_urls.add(url)
        return self._inner(url, timeout, max_bytes)


def _identity_fingerprint(records: list[IngestedSubmission]) -> list[tuple]:
    return [(r.source_row, r.submission_key, r.student_id, r.team_name, r.ps_id, r.ps_name) for r in records]


def main() -> None:
    all_submissions = [
        IngestedSubmission.model_validate_json(line)
        for line in INGESTION_JSONL.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    before_hash = _identity_fingerprint(all_submissions)

    settings = load_download_settings()
    access_by_key = dp.load_access_records(settings.state_dir)

    conn = sqlite3.connect(settings.state_dir / "downloads.db")
    pre_existing_keys = {row[0] for row in conn.execute("SELECT submission_key FROM downloads")}
    conn.close()
    assert len(pre_existing_keys) == 750, f"expected 750 already processed, found {len(pre_existing_keys)}"

    # Select ALL remaining eligible submissions - not a fixed batch size.
    eligible_pairs = dp.select_eligible(all_submissions, access_by_key)
    remaining_pairs = [(s, a) for s, a in eligible_pairs if s.submission_key not in pre_existing_keys]
    batch = [s for s, _a in remaining_pairs]
    print(f"true remaining eligible: {len(batch)}")
    assert len(batch) == 201, f"expected 201 remaining, found {len(batch)}"
    assert len({s.submission_key for s in batch}) == 201, "duplicate submission_key in remaining pool"
    overlap = {s.submission_key for s in batch} & pre_existing_keys
    assert not overlap, f"remaining pool overlaps with already-processed submissions: {overlap}"

    counting_transport = CountingTransport(http_download._socket_download_transport)
    http_download._socket_download_transport = counting_transport
    started = time.perf_counter()
    try:
        summary, records = dp.run_stage3(settings, batch, access_by_key, batch_size=None, max_concurrency=6, force=False)
    finally:
        http_download._socket_download_transport = counting_transport._inner
    elapsed = time.perf_counter() - started

    after_submissions = [
        IngestedSubmission.model_validate_json(line)
        for line in INGESTION_JSONL.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    after_hash = _identity_fingerprint(after_submissions)

    storage_bytes = 0
    for p in settings.download_dir.rglob("*"):
        if p.is_file():
            storage_bytes += p.stat().st_size

    # Phase 5: actual byte retrieval + verification for every successful submission.
    byte_verified = 0
    byte_verification_failures = []
    for rec in records:
        if rec.download_status == "SUCCESS" and rec.validation_status == "VALID":
            try:
                data = pdf_retrieval.get_pdf_bytes(rec.submission_key, state_dir=settings.state_dir)
                ok = (
                    isinstance(data, bytes)
                    and data.startswith(b"%PDF-")
                    and len(data) > 0
                    and pdf_retrieval.get_pdf_record(rec.submission_key, state_dir=settings.state_dir).submission_key == rec.submission_key
                )
                if ok:
                    byte_verified += 1
                else:
                    byte_verification_failures.append(rec.submission_key)
            except pdf_retrieval.PdfNotAvailable as e:
                byte_verification_failures.append((rec.submission_key, str(e)))

    conn = sqlite3.connect(settings.state_dir / "downloads.db")
    total_processed_overall = conn.execute("SELECT COUNT(DISTINCT submission_key) FROM downloads").fetchone()[0]
    conn.close()

    non_success = [r for r in records if r.download_status != "SUCCESS" or r.validation_status != "VALID"]

    report = {
        "run_id": summary.run_id,
        "selected_remaining": len(batch),
        "unique_submission_keys": len({s.submission_key for s in batch}),
        "duplicate_overlap_with_prior_batches": sorted(overlap),
        "download_status_counts": summary.download_status_counts,
        "conversion_status_counts": summary.conversion_status_counts,
        "validation_status_counts": summary.validation_status_counts,
        "file_type_counts": summary.file_type_counts,
        "total_bytes_downloaded": summary.total_bytes_downloaded,
        "storage_consumed_bytes_total": storage_bytes,
        "execution_time_seconds": round(elapsed, 2),
        "total_transport_calls": counting_transport.total_calls,
        "retried_calls": counting_transport.retried_calls,
        "stage1_ingestion_jsonl_unchanged": before_hash == after_hash,
        "byte_retrieval_verified_count": byte_verified,
        "byte_retrieval_failures": byte_verification_failures,
        "total_processed_overall": total_processed_overall,
    }
    print(json.dumps(report, indent=2))

    print()
    print("Non-success / non-PDF records (all, for review):")
    for rec in non_success:
        print(f"  row={rec.source_row} key={rec.submission_key} type={rec.detected_file_type} "
              f"dl={rec.download_status} conv={rec.conversion_status} val={rec.validation_status} "
              f"err={rec.error_code} | {rec.error_detail}")
    for rec in records:
        if rec.detected_file_type and rec.detected_file_type != "pdf":
            print(f"  [non-pdf type] row={rec.source_row} key={rec.submission_key} type={rec.detected_file_type} "
                  f"conv={rec.conversion_status} val={rec.validation_status}")

    collision_in_batch = sorted(r.source_row for r in records if r.source_row in COLLISION_ROWS)
    print()
    print("Collision rows in this batch:", collision_in_batch)
    print("Multi-URL row 964 in this batch:", MULTI_URL_ROW in {r.source_row for r in records})

    page_counts = Counter(r.pdf_page_count for r in records if r.pdf_page_count is not None)
    print()
    print("Page-count distribution:", dict(page_counts))


if __name__ == "__main__":
    main()
