"""Stage 3 pilot: download, detect, convert, validate exactly 20 real
eligible submissions (ACCESSIBLE_PUBLIC / ACCESSIBLE_EXPORT_REQUIRED only).

Selected proportionally across the eligible pool's three platforms (Drive
877/951, Docs 50/951, Slides 24/951 -> 18/1/1), so all three required
platforms are represented; Docs and Slides get only one example each simply
because that's their true share of the eligible pool - reported honestly,
not padded.

Live network calls and real file I/O, by design - not part of the pytest
suite. Run by hand:

    .venv\\Scripts\\python scripts\\run_stage3_pilot.py
"""

from __future__ import annotations

import json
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

PILOT_ROWS = {4, 11, 59, 83, 121, 182, 238, 303, 367, 422, 477, 540, 608, 669, 725, 787, 839, 900, 957, 1008}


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

    batch = [s for s in all_submissions if s.source_row in PILOT_ROWS]
    assert len(batch) == 20, f"expected 20 records, found {len(batch)}"
    assert len({s.submission_key for s in batch}) == 20, "duplicate submission_key in pilot selection"

    counting_transport = CountingTransport(http_download._socket_download_transport)
    http_download._socket_download_transport = counting_transport
    started = time.perf_counter()
    try:
        summary, records = dp.run_stage3(settings, batch, access_by_key, batch_size=None, max_concurrency=5, force=True)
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
        "download_status_counts": summary.download_status_counts,
        "conversion_status_counts": summary.conversion_status_counts,
        "validation_status_counts": summary.validation_status_counts,
        "file_type_counts": summary.file_type_counts,
        "total_bytes_downloaded": summary.total_bytes_downloaded,
        "storage_consumed_bytes": storage_bytes,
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
              f"err={rec.error_code}")

    page_counts = Counter(r.pdf_page_count for r in records if r.pdf_page_count is not None)
    print()
    print("Page-count distribution:", dict(page_counts))


if __name__ == "__main__":
    main()
