"""Stage 2, final batch: access-check the remaining 403 real submissions.

Completes full-dataset Stage 2 coverage: 655 already checked (pilot 5 +
Stage 2B 50 + Stage 2C 200 + Stage 2D 400) + this batch's 403 = 1,058.

Live network calls, by design - not part of the pytest suite. Run by hand:

    .venv\\Scripts\\python scripts\\run_stage2_final_batch.py
"""

from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ingestion_agent.access import http_utils  # noqa: E402
from ingestion_agent.access_pipeline import run_stage2  # noqa: E402
from ingestion_agent.records import IngestedSubmission  # noqa: E402
from ingestion_agent.settings import load_settings  # noqa: E402

INGESTION_JSONL = Path(__file__).resolve().parents[1] / "data" / "output" / "stage1_92daadea96c0.jsonl"

FINAL_ROWS = {
    8, 12, 15, 17, 20, 22, 25, 27, 31, 33, 36, 38, 42, 44, 47, 49, 52, 54, 57, 59, 62, 64,
    68, 69, 71, 75, 77, 81, 84, 87, 89, 92, 95, 100, 104, 107, 109, 113, 115, 118, 120, 123,
    126, 129, 131, 134, 135, 137, 141, 143, 147, 149, 152, 154, 155, 159, 161, 163, 166,
    168, 171, 173, 176, 178, 181, 183, 186, 187, 189, 192, 195, 198, 200, 203, 206, 210,
    212, 215, 217, 220, 223, 226, 228, 231, 234, 237, 240, 243, 245, 250, 253, 256, 257,
    259, 262, 265, 266, 269, 271, 274, 276, 280, 282, 285, 288, 291, 293, 296, 298, 301,
    303, 306, 309, 313, 315, 318, 321, 323, 325, 329, 332, 334, 336, 340, 342, 344, 346,
    348, 351, 353, 356, 358, 361, 363, 366, 368, 371, 373, 376, 378, 381, 385, 386, 389,
    392, 395, 397, 400, 402, 405, 407, 410, 412, 416, 418, 422, 424, 427, 429, 432, 436,
    439, 441, 444, 445, 447, 450, 452, 456, 458, 461, 462, 465, 469, 471, 474, 477, 480,
    482, 485, 487, 490, 492, 495, 497, 500, 504, 508, 511, 514, 516, 519, 521, 524, 526,
    528, 530, 532, 536, 538, 543, 545, 550, 553, 556, 557, 561, 562, 564, 567, 569, 573,
    575, 578, 581, 584, 586, 589, 591, 594, 596, 599, 601, 604, 606, 609, 611, 614, 616,
    619, 622, 626, 628, 631, 633, 636, 638, 641, 643, 646, 648, 650, 653, 655, 658, 660,
    663, 667, 670, 672, 675, 677, 680, 682, 685, 687, 690, 693, 696, 698, 701, 703, 706,
    708, 711, 712, 715, 717, 720, 722, 723, 726, 729, 732, 734, 738, 740, 741, 744, 746,
    749, 752, 755, 757, 760, 763, 766, 769, 772, 774, 776, 779, 781, 785, 787, 790, 792,
    795, 797, 800, 802, 805, 807, 810, 812, 815, 817, 820, 822, 825, 827, 830, 833, 836,
    838, 842, 844, 847, 850, 853, 857, 860, 862, 865, 867, 870, 872, 875, 877, 880, 882,
    885, 887, 890, 892, 895, 897, 901, 903, 906, 907, 909, 912, 916, 919, 922, 924, 927,
    929, 932, 934, 937, 939, 943, 945, 948, 950, 953, 955, 958, 960, 963, 965, 968, 970,
    973, 975, 978, 981, 984, 986, 988, 991, 993, 996, 998, 1001, 1003, 1006, 1007, 1009,
    1012, 1014, 1017, 1019, 1022, 1024, 1025, 1028, 1030, 1033, 1035, 1038, 1040, 1042,
    1045, 1047, 1050, 1052, 1056, 1057, 1059, 1060,
}

COLLISION_ROWS = {10, 39, 102, 475, 979, 1053, 194, 435, 541, 246, 535, 854, 547, 548, 856}
MULTI_URL_ROW = 964


class CountingTransport:
    def __init__(self, inner):
        self._inner = inner
        self.total_calls = 0
        self._calls_per_key: dict[tuple[str, str], int] = {}
        self.exceptions: list[str] = []
        self.status_hits: dict[int, int] = {}

    def __call__(self, method, url, timeout):
        self.total_calls += 1
        key = (method, url)
        self._calls_per_key[key] = self._calls_per_key.get(key, 0) + 1
        try:
            resp = self._inner(method, url, timeout)
        except Exception as e:
            self.exceptions.append(type(e).__name__)
            raise
        self.status_hits[resp.status] = self.status_hits.get(resp.status, 0) + 1
        return resp

    @property
    def retries(self) -> int:
        return sum(c - 1 for c in self._calls_per_key.values() if c > 1)


def _identity_fingerprint(records: list[IngestedSubmission]) -> list[tuple]:
    return [(r.source_row, r.submission_key, r.student_id, r.team_name, r.ps_id, r.ps_name) for r in records]


def main() -> None:
    all_records = [
        IngestedSubmission.model_validate_json(line)
        for line in INGESTION_JSONL.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    before_hash = _identity_fingerprint(all_records)

    settings = load_settings()

    conn = sqlite3.connect(settings.state_dir / "access.db")
    pre_existing_keys = {row[0] for row in conn.execute("SELECT submission_key FROM access_checks")}
    conn.close()
    assert len(pre_existing_keys) == 655, f"expected 655 already checked, found {len(pre_existing_keys)}"

    batch = [r for r in all_records if r.source_row in FINAL_ROWS]
    assert len(batch) == 403, f"expected 403 records, found {len(batch)}"

    overlap = {s.submission_key for s in batch} & pre_existing_keys
    assert not overlap, f"selection overlaps with already-checked submissions: {overlap}"

    counting_transport = CountingTransport(http_utils._socket_transport)
    http_utils._socket_transport = counting_transport
    started = time.perf_counter()
    try:
        summary, records = run_stage2(
            settings, batch, batch_size=None, max_concurrency=8, force=False,
            source_ingestion_run=str(INGESTION_JSONL),
        )
    finally:
        http_utils._socket_transport = counting_transport._inner
    elapsed = time.perf_counter() - started

    after_records = [
        IngestedSubmission.model_validate_json(line)
        for line in INGESTION_JSONL.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    after_hash = _identity_fingerprint(after_records)

    conn = sqlite3.connect(settings.state_dir / "access.db")
    total_checked_overall = conn.execute("SELECT COUNT(DISTINCT submission_key) FROM access_checks").fetchone()[0]
    conn.close()

    rate_limited = [r for r in records if r.error_code == "RATE_LIMITED"]

    report = {
        "run_id": summary.run_id,
        "total_records_checked_this_batch": summary.checked,
        "skipped_already_checked": summary.skipped_already_checked,
        "duplicate_overlap_with_prior_batches": sorted(overlap),
        "platform_distribution": summary.platform_counts,
        "access_status_distribution": summary.status_counts,
        "successful_checks": summary.status_counts.get("ACCESSIBLE_PUBLIC", 0)
        + summary.status_counts.get("ACCESSIBLE_EXPORT_REQUIRED", 0),
        "restricted": summary.status_counts.get("RESTRICTED", 0),
        "login_required": summary.status_counts.get("LOGIN_REQUIRED", 0),
        "manual_review_cases": summary.status_counts.get("MANUAL_REVIEW_REQUIRED", 0),
        "not_found": summary.status_counts.get("NOT_FOUND", 0),
        "temporarily_unavailable": summary.status_counts.get("TEMPORARILY_UNAVAILABLE", 0),
        "unexpected_failures": summary.failed_unexpectedly,
        "rate_limited_events": len(rate_limited),
        "total_retries": counting_transport.retries,
        "total_transport_calls": counting_transport.total_calls,
        "transient_exceptions_seen": counting_transport.exceptions,
        "http_status_hits": counting_transport.status_hits,
        "execution_time_seconds": round(elapsed, 2),
        "stage1_ingestion_jsonl_unchanged": before_hash == after_hash,
        "total_distinct_submissions_checked_across_all_stages": total_checked_overall,
        "collision_rows_in_this_batch": sorted(r.source_row for r in records if r.source_row in COLLISION_ROWS),
        "multi_url_row_in_this_batch": MULTI_URL_ROW in {r.source_row for r in records},
    }
    print(json.dumps(report, indent=2))

    print()
    print("Non-success records (all, for review):")
    for rec in records:
        if rec.access_status not in ("ACCESSIBLE_PUBLIC", "ACCESSIBLE_EXPORT_REQUIRED"):
            print(f"  row={rec.source_row} platform={rec.platform} status={rec.access_status} "
                  f"http={rec.http_status} err={rec.error_code} | {rec.error_detail}")

    print()
    print("Sample records (first 5 by source_row):")
    for rec in sorted(records, key=lambda r: r.source_row)[:5]:
        print(f"  row={rec.source_row} key={rec.submission_key} platform={rec.platform} "
              f"status={rec.access_status} http={rec.http_status}")


if __name__ == "__main__":
    main()
