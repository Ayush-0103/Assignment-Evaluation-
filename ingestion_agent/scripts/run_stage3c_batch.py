"""Stage 3C: 100 NEW real eligible submissions, proportional to the
remaining pool's real platform split (831 Drive / 48 Docs / 22 Slides out of
901 -> 92/5/3). LibreOffice is now installed and smoke-tested (see
scripts/libreoffice_smoke_test.py) - this batch is where it would first be
exercised against a real submission, if one turns out to be a non-PDF
Office format.

Live network calls and real file I/O, by design - not part of the pytest
suite. Run by hand:

    .venv\\Scripts\\python scripts\\run_stage3c_batch.py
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

STAGE3C_ROWS = {
    6, 18, 29, 38, 48, 60, 68, 71, 82, 93, 101, 107, 120, 131, 142, 155, 170,
    179, 191, 201, 212, 221, 233, 247, 252, 259, 272, 285, 298, 310, 321, 323,
    333, 348, 360, 373, 383, 395, 404, 414, 425, 436, 446, 457, 469, 481, 492,
    501, 506, 517, 526, 528, 543, 553, 571, 586, 597, 607, 621, 633, 642, 654,
    668, 679, 689, 699, 709, 711, 721, 735, 749, 759, 769, 783, 794, 803, 813,
    824, 834, 845, 857, 868, 884, 894, 898, 905, 919, 930, 940, 950, 960, 970,
    979, 989, 999, 1010, 1019, 1030, 1039, 1050,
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
    assert len(pre_existing_keys) == 50, f"expected 50 already processed, found {len(pre_existing_keys)}"

    batch = [s for s in all_submissions if s.source_row in STAGE3C_ROWS]
    assert len(batch) == 100, f"expected 100 records, found {len(batch)}"
    assert len({s.submission_key for s in batch}) == 100, "duplicate submission_key in selection"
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

    # Confirm raw PDF bytes are retrievable by submission_key for every
    # successful submission (not just assumed from the path field existing).
    retrievable = 0
    retrieval_failures = []
    for rec in records:
        if rec.download_status == "SUCCESS" and rec.validation_status == "VALID":
            try:
                data = Path(rec.final_pdf_path).read_bytes()
                if data.startswith(b"%PDF-") and len(data) > 0:
                    retrievable += 1
                else:
                    retrieval_failures.append(rec.submission_key)
            except Exception:
                retrieval_failures.append(rec.submission_key)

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
        "retrievable_pdf_bytes_count": retrievable,
        "retrieval_failures": retrieval_failures,
    }
    print(json.dumps(report, indent=2))

    print()
    print("Non-PDF / non-success records (all, for review):")
    for rec in records:
        if rec.detected_file_type != "pdf" or rec.download_status != "SUCCESS" or rec.validation_status != "VALID":
            print(f"  row={rec.source_row} key={rec.submission_key} type={rec.detected_file_type} "
                  f"dl={rec.download_status} conv={rec.conversion_status} val={rec.validation_status} "
                  f"method={rec.converted_pdf_path and 'converted'} err={rec.error_code} | {rec.error_detail}")

    page_counts = Counter(r.pdf_page_count for r in records if r.pdf_page_count is not None)
    print()
    print("Page-count distribution:", dict(page_counts))


if __name__ == "__main__":
    main()
