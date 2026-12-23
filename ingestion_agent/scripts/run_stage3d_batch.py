"""Stage 3D: 300 NEW real eligible submissions, proportional to the
remaining pool's real platform split (739 Drive / 43 Docs / 19 Slides out of
801 -> 277/16/7). LibreOffice is confirmed operational (functional smoke
test, not just a --version check).

Live network calls and real file I/O, by design - not part of the pytest
suite. Run by hand:

    .venv\\Scripts\\python scripts\\run_stage3d_batch.py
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

STAGE3D_ROWS = {
    7, 10, 15, 19, 21, 25, 30, 32, 35, 39, 42, 45, 49, 51, 55, 61, 63, 66, 73,
    75, 79, 84, 86, 90, 95, 100, 104, 109, 111, 113, 116, 122, 124, 128, 132,
    134, 135, 138, 139, 143, 145, 150, 156, 160, 163, 167, 171, 173, 176, 180,
    183, 188, 192, 194, 198, 202, 204, 209, 213, 215, 218, 222, 223, 225, 229,
    235, 240, 244, 248, 251, 255, 257, 261, 263, 268, 273, 276, 281, 286, 290,
    295, 299, 301, 306, 311, 314, 317, 322, 325, 327, 330, 336, 337, 341, 344,
    345, 349, 352, 357, 361, 363, 368, 372, 375, 378, 381, 387, 390, 394, 397,
    400, 403, 406, 409, 412, 413, 416, 419, 421, 424, 428, 431, 435, 438, 441,
    445, 448, 452, 456, 459, 464, 467, 468, 471, 475, 480, 484, 488, 491, 494,
    497, 504, 510, 513, 516, 519, 522, 525, 529, 535, 539, 545, 548, 551, 555,
    558, 559, 564, 565, 569, 577, 582, 585, 589, 593, 596, 599, 603, 606, 610,
    615, 620, 624, 629, 632, 635, 638, 641, 644, 649, 652, 656, 660, 664, 665,
    666, 671, 675, 678, 682, 685, 688, 691, 695, 698, 702, 705, 708, 712, 716,
    720, 723, 724, 730, 733, 736, 741, 743, 747, 750, 754, 757, 760, 764, 767,
    770, 773, 775, 780, 785, 789, 792, 795, 798, 801, 804, 807, 810, 814, 818,
    822, 825, 828, 831, 835, 838, 843, 846, 851, 854, 858, 862, 865, 870, 876,
    882, 885, 888, 892, 895, 899, 903, 906, 907, 913, 916, 918, 920, 923, 926,
    932, 935, 938, 941, 945, 948, 951, 954, 958, 962, 965, 968, 971, 974, 977,
    980, 983, 987, 990, 994, 997, 1000, 1003, 1006, 1011, 1014, 1017, 1020,
    1023, 1028, 1031, 1034, 1037, 1040, 1041, 1045, 1048, 1051, 1054, 1058,
}

COLLISION_ROWS = {10, 39, 102, 475, 979, 1053, 194, 435, 541, 246, 535, 854, 547, 548, 856}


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
    assert len(pre_existing_keys) == 150, f"expected 150 already processed, found {len(pre_existing_keys)}"

    batch = [s for s in all_submissions if s.source_row in STAGE3D_ROWS]
    assert len(batch) == 300, f"expected 300 records, found {len(batch)}"
    assert len({s.submission_key for s in batch}) == 300, "duplicate submission_key in selection"
    overlap = {s.submission_key for s in batch} & pre_existing_keys
    assert not overlap, f"selection overlaps with already-processed submissions: {overlap}"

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

    collision_rows_in_batch = sorted(r.source_row for r in records if r.source_row in COLLISION_ROWS)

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
        "collision_rows_in_batch": collision_rows_in_batch,
    }
    print(json.dumps(report, indent=2))

    print()
    print("Non-PDF / non-success records (all, for review):")
    for rec in records:
        if rec.detected_file_type != "pdf" or rec.download_status != "SUCCESS" or rec.validation_status != "VALID":
            print(f"  row={rec.source_row} key={rec.submission_key} type={rec.detected_file_type} "
                  f"dl={rec.download_status} conv={rec.conversion_status} val={rec.validation_status} "
                  f"err={rec.error_code} | {rec.error_detail}")

    page_counts = Counter(r.pdf_page_count for r in records if r.pdf_page_count is not None)
    print()
    print("Page-count distribution:", dict(page_counts))


if __name__ == "__main__":
    main()
