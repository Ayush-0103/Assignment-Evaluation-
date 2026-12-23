"""Stage 3E: 300 NEW real eligible submissions, proportional to the
remaining pool's real platform split (462 Drive / 27 Docs / 12 Slides out of
501 -> 277/16/7).

Live network calls and real file I/O, by design - not part of the pytest
suite. Run by hand:

    .venv\\Scripts\\python scripts\\run_stage3e_batch.py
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

STAGE3E_ROWS = {
    9, 12, 16, 20, 22, 26, 31, 33, 36, 41, 43, 46, 50, 53, 57, 62, 64, 69, 74,
    76, 80, 85, 87, 91, 96, 102, 105, 112, 114, 117, 123, 125, 126, 129, 133,
    136, 140, 144, 146, 148, 152, 154, 162, 164, 168, 172, 174, 177, 181, 185,
    189, 193, 196, 199, 203, 206, 210, 214, 216, 219, 224, 226, 231, 236, 239,
    241, 245, 250, 253, 256, 262, 264, 265, 269, 275, 277, 278, 283, 288, 293,
    296, 300, 302, 308, 312, 315, 318, 324, 326, 328, 331, 338, 339, 342, 346,
    351, 353, 358, 362, 364, 370, 374, 376, 379, 382, 385, 388, 391, 396, 398,
    401, 405, 407, 410, 415, 417, 420, 427, 429, 432, 433, 437, 439, 442, 444,
    447, 450, 453, 458, 460, 465, 470, 472, 476, 483, 486, 489, 493, 495, 500,
    508, 511, 514, 518, 520, 523, 527, 530, 537, 544, 546, 549, 552, 554, 556,
    562, 567, 570, 573, 578, 580, 583, 588, 591, 594, 598, 600, 604, 609, 611,
    618, 622, 626, 630, 634, 636, 639, 643, 645, 650, 655, 657, 661, 670, 672,
    676, 681, 683, 686, 690, 692, 696, 700, 703, 706, 710, 713, 714, 717, 722,
    727, 728, 731, 734, 739, 745, 748, 751, 752, 755, 758, 761, 765, 768, 771,
    776, 782, 786, 790, 793, 796, 799, 802, 805, 808, 811, 815, 819, 823, 826,
    829, 832, 833, 836, 840, 844, 848, 852, 856, 859, 863, 867, 871, 878, 883,
    886, 890, 893, 896, 901, 904, 908, 911, 914, 917, 921, 924, 929, 933, 936,
    939, 942, 943, 946, 949, 952, 955, 959, 963, 966, 969, 972, 975, 978, 981,
    984, 986, 988, 991, 995, 998, 1001, 1004, 1009, 1012, 1015, 1018, 1021,
    1025, 1029, 1032, 1035, 1038, 1042, 1043, 1046, 1049, 1052, 1055, 1059,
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
    assert len(pre_existing_keys) == 450, f"expected 450 already processed, found {len(pre_existing_keys)}"

    batch = [s for s in all_submissions if s.source_row in STAGE3E_ROWS]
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

    # Verify get_pdf_bytes(submission_key) - the actual retrieval interface,
    # not just the recorded path field - for every successful submission.
    retrievable = 0
    retrieval_failures = []
    for rec in records:
        if rec.download_status == "SUCCESS" and rec.validation_status == "VALID":
            try:
                data = pdf_retrieval.get_pdf_bytes(rec.submission_key, state_dir=settings.state_dir)
                if data.startswith(b"%PDF-") and len(data) > 0:
                    retrievable += 1
                else:
                    retrieval_failures.append(rec.submission_key)
            except pdf_retrieval.PdfNotAvailable as e:
                retrieval_failures.append((rec.submission_key, str(e)))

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
        "get_pdf_bytes_verified_count": retrievable,
        "get_pdf_bytes_failures": retrieval_failures,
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
