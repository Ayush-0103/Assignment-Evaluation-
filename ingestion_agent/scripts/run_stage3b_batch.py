"""Stage 3B: 30 NEW real eligible submissions, heavily biased toward Drive
(28 Drive, 1 Docs, 1 Slides) - Docs/Slides exports always produce PDF by
construction, so Drive is the only pool where a genuinely non-PDF upload
could exist. Objective: find out whether non-PDF formats actually exist in
this dataset and exercise the conversion pipeline against real files.

Live network calls and real file I/O, by design - not part of the pytest
suite. Run by hand:

    .venv\\Scripts\\python scripts\\run_stage3b_batch.py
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
from ingestion_agent.download import http_download  # noqa: E402
from ingestion_agent.download_settings import load_download_settings  # noqa: E402
from ingestion_agent.records import IngestedSubmission  # noqa: E402

INGESTION_JSONL = Path(__file__).resolve().parents[1] / "data" / "output" / "stage1_92daadea96c0.jsonl"

STAGE3B_ROWS = {
    5, 28, 40, 77, 97, 118, 159, 195, 230, 271, 313, 355, 392, 426, 462, 498,
    542, 590, 628, 663, 701, 740, 778, 812, 847, 889, 928, 961, 993, 1027,
}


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
    assert len(pre_existing_keys) == 20, f"expected 20 already processed, found {len(pre_existing_keys)}"

    batch = [s for s in all_submissions if s.source_row in STAGE3B_ROWS]
    assert len(batch) == 30, f"expected 30 records, found {len(batch)}"
    assert len({s.submission_key for s in batch}) == 30, "duplicate submission_key in selection"
    overlap = {s.submission_key for s in batch} & pre_existing_keys
    assert not overlap, f"selection overlaps with already-processed submissions: {overlap}"

    counting_transport = CountingTransport(http_download._socket_download_transport)
    http_download._socket_download_transport = counting_transport
    started = time.perf_counter()
    try:
        summary, records = dp.run_stage3(settings, batch, access_by_key, batch_size=None, max_concurrency=5, force=False)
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

    report = {
        "run_id": summary.run_id,
        "selected": len(batch),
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
    }
    print(json.dumps(report, indent=2))

    print()
    print("Per-record detail:")
    for rec in records:
        print(f"  row={rec.source_row} key={rec.submission_key} platform_hint={access_by_key[rec.submission_key]['platform']} "
              f"type={rec.detected_file_type} dl={rec.download_status} conv={rec.conversion_status} "
              f"val={rec.validation_status} pages={rec.pdf_page_count} size={rec.file_size_bytes} "
              f"err={rec.error_code} | {rec.error_detail}")

    page_counts = Counter(r.pdf_page_count for r in records if r.pdf_page_count is not None)
    print()
    print("Page-count distribution:", dict(page_counts))


if __name__ == "__main__":
    main()
