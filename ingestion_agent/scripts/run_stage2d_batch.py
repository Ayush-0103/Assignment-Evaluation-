"""Stage 2D, Batch 1: access-check 400 NEW real submissions.

Every non-Drive/Docs/Slides platform remains fully exhausted (confirmed
again directly against access.db before selecting, not assumed from prior
reports). 400 is sampled proportionally across the only platforms with
anything left: google_drive (747 remaining before this run), google_docs
(37 remaining), google_slides (19 remaining) - at 373/18/9, matching their
~93%/4.6%/2.2% share.

Live network calls, by design - not part of the pytest suite. Run by hand:

    .venv\\Scripts\\python scripts\\run_stage2d_batch.py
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

STAGE2D_ROWS = {
    7, 9, 14, 16, 19, 21, 24, 26, 30, 32, 35, 37, 41, 43, 46, 48, 51, 53, 56, 58, 61, 63,
    66, 67, 70, 74, 76, 80, 82, 86, 88, 91, 93, 99, 103, 106, 108, 111, 112, 114, 117, 119,
    122, 124, 128, 130, 133, 136, 139, 140, 142, 145, 146, 148, 151, 153, 156, 158, 162,
    165, 167, 170, 172, 175, 177, 180, 182, 185, 188, 191, 193, 197, 199, 202, 204, 209,
    211, 214, 216, 219, 221, 225, 227, 230, 232, 236, 238, 242, 244, 248, 249, 251, 252,
    255, 258, 261, 263, 268, 270, 273, 275, 278, 279, 281, 284, 286, 290, 292, 295, 297,
    300, 302, 305, 307, 308, 312, 314, 317, 320, 324, 326, 328, 331, 333, 338, 339, 341,
    345, 347, 350, 352, 355, 357, 360, 362, 364, 367, 369, 372, 374, 377, 379, 382, 383,
    387, 391, 393, 396, 398, 401, 403, 406, 408, 411, 414, 417, 419, 423, 425, 428, 430,
    433, 434, 437, 440, 442, 446, 448, 451, 453, 457, 459, 463, 466, 470, 472, 476, 478,
    481, 483, 486, 488, 491, 493, 496, 498, 502, 503, 506, 509, 510, 512, 515, 517, 520,
    522, 525, 527, 531, 533, 537, 539, 544, 546, 551, 554, 558, 559, 560, 563, 565, 568,
    571, 574, 576, 579, 582, 585, 587, 590, 592, 595, 597, 600, 602, 605, 607, 610, 612,
    615, 617, 621, 624, 627, 629, 632, 634, 637, 639, 642, 644, 647, 649, 651, 654, 656,
    659, 661, 665, 666, 668, 671, 673, 676, 678, 681, 683, 686, 688, 691, 694, 697, 699,
    702, 704, 707, 709, 713, 714, 716, 719, 721, 725, 728, 731, 733, 736, 737, 739, 743,
    745, 748, 750, 751, 754, 756, 759, 761, 765, 767, 771, 773, 778, 780, 783, 786, 789,
    791, 794, 796, 799, 801, 804, 806, 809, 811, 814, 816, 819, 821, 824, 826, 829, 831,
    835, 837, 841, 843, 846, 848, 852, 855, 859, 861, 864, 866, 869, 871, 874, 876, 879,
    881, 884, 886, 889, 891, 894, 896, 898, 900, 902, 905, 908, 911, 914, 917, 921, 923,
    926, 928, 931, 933, 936, 938, 941, 942, 944, 947, 949, 952, 954, 957, 959, 962, 964,
    967, 969, 972, 974, 977, 980, 983, 985, 990, 992, 995, 997, 1000, 1002, 1005, 1008,
    1011, 1013, 1016, 1018, 1021, 1023, 1027, 1029, 1032, 1034, 1037, 1039, 1041, 1044,
    1046, 1049, 1051, 1055, 1058,
}

COLLISION_ROWS = {10, 39, 102, 475, 979, 1053, 194, 435, 541, 246, 535, 854, 547, 548, 856}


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

    batch = [r for r in all_records if r.source_row in STAGE2D_ROWS]
    assert len(batch) == 400, f"expected 400 records, found {len(batch)}"

    settings = load_settings()

    conn = sqlite3.connect(settings.state_dir / "access.db")
    pre_existing_keys = {row[0] for row in conn.execute("SELECT submission_key FROM access_checks")}
    conn.close()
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
        "login_required": summary.status_counts.get("LOGIN_REQUIRED", 0),
        "manual_review_cases": summary.status_counts.get("MANUAL_REVIEW_REQUIRED", 0),
        "not_found": summary.status_counts.get("NOT_FOUND", 0),
        "restricted": summary.status_counts.get("RESTRICTED", 0),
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
    }
    print(json.dumps(report, indent=2))

    print()
    print("Sample records (first 8 by source_row):")
    for rec in records[:8]:
        print(f"  row={rec.source_row} key={rec.submission_key} platform={rec.platform} "
              f"status={rec.access_status} http={rec.http_status} err={rec.error_code}")

    print()
    print("Non-success records (all, for review):")
    for rec in records:
        if rec.access_status not in ("ACCESSIBLE_PUBLIC", "ACCESSIBLE_EXPORT_REQUIRED"):
            print(f"  row={rec.source_row} platform={rec.platform} status={rec.access_status} "
                  f"http={rec.http_status} err={rec.error_code} | {rec.error_detail}")


if __name__ == "__main__":
    main()
