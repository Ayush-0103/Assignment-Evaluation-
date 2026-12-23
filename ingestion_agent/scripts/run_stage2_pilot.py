"""Stage 2 real-data pilot: runs LIVE network checks against exactly 5
real submissions, selected to be representative of the actual platform
distribution (plus the one known anomaly), and prints an evidence table.

This is deliberately NOT part of the pytest suite - the ordinary test suite
must stay fully offline. Run by hand:

    .venv\\Scripts\\python scripts\\run_stage2_pilot.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ingestion_agent.access_pipeline import run_stage2  # noqa: E402
from ingestion_agent.records import IngestedSubmission  # noqa: E402
from ingestion_agent.settings import load_settings  # noqa: E402

# Chosen for platform-distribution representativeness (Drive 91%, Docs 5% are
# the two biggest buckets) plus ecosystem/anomaly coverage: OneDrive (the
# Microsoft ecosystem), a link shortener (exercises real redirect
# resolution), and the one known platform-self anomaly from Stage 1.
PILOT_SOURCE_ROWS = {4, 83, 72, 205, 94}

INGESTION_JSONL = Path(__file__).resolve().parents[1] / "data" / "output" / "stage1_92daadea96c0.jsonl"


def main() -> None:
    all_records = [
        IngestedSubmission.model_validate_json(line)
        for line in INGESTION_JSONL.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    pilot = [r for r in all_records if r.source_row in PILOT_SOURCE_ROWS]
    assert len(pilot) == 5, f"expected 5 pilot records, found {len(pilot)}"

    settings = load_settings()
    summary, records = run_stage2(
        settings, pilot, batch_size=5, max_concurrency=5, force=True,
        source_ingestion_run=str(INGESTION_JSONL),
    )

    by_key = {r.submission_key: r for r in pilot}
    print(f"run_id={summary.run_id}")
    print()
    for rec in records:
        submission = by_key[rec.submission_key]
        print(f"--- source_row={rec.source_row} submission_key={rec.submission_key} ---")
        print(f"  platform (Stage1 guess / Stage2 confirmed): {submission.primary_platform} / {rec.platform}")
        print(f"  original_url:   {rec.original_url}")
        print(f"  resolved_url:   {rec.resolved_url}")
        print(f"  http_status:    {rec.http_status}")
        print(f"  access_status:  {rec.access_status}")
        print(f"  auth_required:  {rec.authentication_required}")
        print(f"  download_method:{rec.download_method}")
        print(f"  error:          {rec.error_code} | {rec.error_detail}")
        print()

    print("SUMMARY:", json.dumps(summary.model_dump(), indent=2))


if __name__ == "__main__":
    main()
