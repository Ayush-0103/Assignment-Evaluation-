"""Stage 2B: controlled access-checking expansion to 50 real submissions.

Selected for platform coverage (every non-Drive/Docs/Slides platform present
in the dataset gets every one of its not-yet-checked instances: GitHub,
OneDrive, Canva, Gemini Share, link shorteners) plus all 5 known PS-ID
collision groups (15 rows, all on google_drive) plus additional Drive/Docs/
Slides rows for general representativeness. None of these 50 overlap with
the 5 already checked in the Stage 2 pilot.

Live network calls, by design - not part of the pytest suite. Run by hand:

    .venv\\Scripts\\python scripts\\run_stage2b_batch.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ingestion_agent.access import http_utils  # noqa: E402
from ingestion_agent.access_pipeline import run_stage2  # noqa: E402
from ingestion_agent.records import IngestedSubmission  # noqa: E402
from ingestion_agent.settings import load_settings  # noqa: E402

INGESTION_JSONL = Path(__file__).resolve().parents[1] / "data" / "output" / "stage1_92daadea96c0.jsonl"

STAGE2B_ROWS = {
    3, 5, 10, 11, 39, 79, 97, 98, 102, 160, 194, 208, 222, 233, 246, 287, 311, 319, 335,
    384, 390, 435, 454, 464, 468, 475, 501, 505, 535, 540, 541, 547, 548, 620, 623, 664,
    692, 762, 768, 784, 832, 840, 849, 854, 856, 910, 915, 979, 987, 1053,
}

COLLISION_ROWS = {10, 39, 102, 475, 979, 1053, 194, 435, 541, 246, 535, 854, 547, 548, 856}


class CountingTransport:
    """Wraps the real transport to count true retries (repeat calls to the
    exact same (method, url) - which only happens via http_utils.probe()'s
    own transient-failure/backoff loop, never via a redirect, which always
    moves to a different URL)."""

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


def main() -> None:
    all_records = [
        IngestedSubmission.model_validate_json(line)
        for line in INGESTION_JSONL.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    before_hash = _identity_fingerprint(all_records)

    batch = [r for r in all_records if r.source_row in STAGE2B_ROWS]
    assert len(batch) == 50, f"expected 50 records, found {len(batch)}"

    counting_transport = CountingTransport(http_utils._socket_transport)
    http_utils._socket_transport = counting_transport  # instrument for this run only

    settings = load_settings()
    started = time.perf_counter()
    try:
        summary, records = run_stage2(
            settings, batch, batch_size=None, max_concurrency=8, force=True,
            source_ingestion_run=str(INGESTION_JSONL),
        )
    finally:
        http_utils._socket_transport = counting_transport._inner  # restore

    elapsed = time.perf_counter() - started

    after_records = [
        IngestedSubmission.model_validate_json(line)
        for line in INGESTION_JSONL.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    after_hash = _identity_fingerprint(after_records)

    report = {
        "run_id": summary.run_id,
        "total_records_checked": summary.checked,
        "platform_distribution": summary.platform_counts,
        "access_status_distribution": summary.status_counts,
        "successful_checks": summary.status_counts.get("ACCESSIBLE_PUBLIC", 0)
        + summary.status_counts.get("ACCESSIBLE_EXPORT_REQUIRED", 0),
        "manual_review_cases": summary.status_counts.get("MANUAL_REVIEW_REQUIRED", 0),
        "temporary_failures": summary.status_counts.get("TEMPORARILY_UNAVAILABLE", 0),
        "unexpected_failures": summary.failed_unexpectedly,
        "total_retries": counting_transport.retries,
        "total_transport_calls": counting_transport.total_calls,
        "transient_exceptions_seen": counting_transport.exceptions,
        "http_status_hits": counting_transport.status_hits,
        "execution_time_seconds": round(elapsed, 2),
        "stage1_ingestion_jsonl_unchanged": before_hash == after_hash,
        "collision_rows_present_and_checked": sorted(
            r.source_row for r in records if r.source_row in COLLISION_ROWS
        ),
    }
    print(json.dumps(report, indent=2))

    print()
    print("Sample records (first 5 by source_row):")
    for rec in records[:5]:
        print(f"  row={rec.source_row} key={rec.submission_key} platform={rec.platform} "
              f"status={rec.access_status} http={rec.http_status} resolved={rec.resolved_url}")


def _identity_fingerprint(records: list[IngestedSubmission]) -> list[tuple]:
    """A cheap check that Stage 1's own output file (and thus the identities/
    metadata it carries) was not touched by this run."""
    return [(r.source_row, r.submission_key, r.student_id, r.team_name, r.ps_id, r.ps_name) for r in records]


if __name__ == "__main__":
    main()
