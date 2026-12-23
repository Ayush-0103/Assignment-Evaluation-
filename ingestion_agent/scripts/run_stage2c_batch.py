"""Stage 2C: controlled access-checking expansion to 200 NEW real submissions.

By this point every non-Drive/Docs/Slides platform in the dataset (GitHub,
OneDrive, Canva, Gemini Share, link shorteners, the platform-self anomaly)
has already been fully covered across the pilot (5) and Stage 2B (50) - zero
unchecked instances of any of them remain. So "representative platform
coverage" for this batch means proportional representation across the only
three platforms with any unchecked rows left: google_drive (933 remaining),
google_docs (46 remaining), google_slides (24 remaining) - sampled at
186/9/5, matching their ~93%/4.6%/2.4% share of that remaining pool.

Live network calls, by design - not part of the pytest suite. Run by hand:

    .venv\\Scripts\\python scripts\\run_stage2c_batch.py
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

STAGE2C_ROWS = {
    6, 13, 18, 23, 28, 29, 34, 40, 45, 50, 55, 60, 65, 73, 78, 85, 90, 96, 101, 105, 110,
    116, 121, 125, 127, 132, 138, 144, 150, 157, 164, 169, 174, 179, 184, 190, 196, 201,
    207, 213, 218, 224, 229, 235, 239, 241, 247, 254, 260, 264, 267, 272, 277, 283, 289,
    294, 299, 304, 310, 316, 322, 327, 330, 337, 343, 349, 354, 359, 365, 370, 375, 380,
    388, 394, 399, 404, 409, 413, 415, 420, 421, 426, 431, 438, 443, 449, 455, 460, 467,
    473, 479, 484, 489, 494, 499, 507, 513, 518, 523, 529, 534, 542, 549, 552, 555, 566,
    570, 572, 577, 580, 583, 588, 593, 598, 603, 608, 613, 618, 625, 630, 635, 640, 645,
    652, 657, 662, 669, 674, 679, 684, 689, 695, 700, 705, 710, 718, 724, 727, 730, 735,
    742, 747, 753, 758, 764, 770, 775, 777, 782, 788, 793, 798, 803, 808, 813, 818, 823,
    828, 834, 839, 845, 851, 858, 863, 868, 873, 878, 883, 888, 893, 899, 904, 913, 918,
    920, 925, 930, 935, 940, 946, 951, 956, 961, 966, 971, 976, 982, 989, 994, 999, 1004,
    1010, 1015, 1020, 1026, 1031, 1036, 1043, 1048, 1054,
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

    batch = [r for r in all_records if r.source_row in STAGE2C_ROWS]
    assert len(batch) == 200, f"expected 200 records, found {len(batch)}"

    settings = load_settings()

    # Previously-checked keys, to positively confirm zero overlap (not just trust the selection).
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
        "temporarily_unavailable": summary.status_counts.get("TEMPORARILY_UNAVAILABLE", 0),
        "unexpected_failures": summary.failed_unexpectedly,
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


if __name__ == "__main__":
    main()
