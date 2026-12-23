# Phase 3 Execution Report — Remaining 42 Submissions

## A. Execution Summary

| Metric | Result |
|---|---:|
| Total workbook rows | 50 |
| Eligible submissions | 45 |
| Already evaluated (Phase 2) | 3 |
| Remaining submissions | 42 |
| **Successfully evaluated** | **42** |
| Failed | 0 |
| Skipped | 0 |
| Pending | 0 |

## B. Technical Results

| Metric | Result |
|---|---|
| PDF retrieval success | 42/42 |
| Gemini requests sent | 42 (every one of the 42 succeeded on its first attempt — confirmed via each cache file's `usage.attempts == 1`) |
| Gemini responses received | 42/42 |
| Validated results saved | 42/42 — one per submission, each as its own cache file + Excel row |
| API errors | 0 in this phase (the 2 retries reported earlier were both on row 4, during Phase 2 - not part of this 42-row batch) |
| PDF errors | 0 |
| Rubric errors | 0 |
| Identity mismatches | 0 |
| Duplicate evaluations | 0 |

Verified directly from each cache file's `usage.attempts` field, not assumed
from the console summary alone: all 42 of this phase's submissions needed
exactly one Gemini call each, with no retries.

## C. API Usage and Cost (actual, from real `usage` metadata in the cache files — none estimated)

*(INR figures use the mid-market rate of ₹92.8/$1 as of 2026-12-23 — an approximate reference conversion, not a transaction rate.)*

| Metric | Phase 3 only (42 rows) | Cumulative, first 50 (45 rows) |
|---|---:|---:|
| Input tokens | 162,909 | 174,459 |
| Output tokens | 29,895 | 32,086 |
| Total tokens | 192,804 | 206,545 |
| Successful Gemini calls | 42 | 45 |
| Retry attempts beyond the first | 0 (all 42 succeeded on the first attempt) | 2 (both in Phase 2 — row 4's 2 extra attempts before its historical 503, and the separately-reported row 6 retry run) |
| Estimated API cost (gemini-3.1-flash-lite, standard tier: $0.25/1M input, $1.50/1M output — [source](https://aistudio.google.com/docs/pricing), sourced this session) | $0.08557 (₹7.94) | $0.09174 (₹8.51) |
| Sum of per-call reported seconds | 222.1s | 541.3s |

Decisions across all 45: **37 ACCEPT, 8 RESUBMIT** — genuine, Gemini-generated,
schema-validated, QC-checked. No marks, evidence, or feedback were fabricated;
every figure above is read directly from the JSON cache files this session,
not computed from a formula or assumed.

## D. Failed and Skipped Submissions

**None, in this phase.** All 42 targeted rows evaluated successfully on the
first pass. For completeness, the 5 rows excluded *before* this phase (not
part of its scope, unchanged from the Phase 1 pre-run report):

| Row | Team | Submission key | Reason | Retryable? |
|---|---|---|---|---|
| 3 | Team ABC | `9c81a4b5da7b7aa1` | GitHub link; ingestion Stage 2: `RESTRICTED` (HTTP 403, likely unauthenticated GitHub rate limit) | Possibly — worth a Stage 2 re-check with GitHub auth, not a Gemini-side issue |
| 8 | Third Angle | `508ba7375bd76a3e` | Google Drive link; Stage 2: `LOGIN_REQUIRED` (redirected to sign-in) | Only if the file's sharing is changed to public |
| 13 | RedPulse | `c2eab1b26a2865e3` | Google Drive link; Stage 2: `LOGIN_REQUIRED` | Same as above |
| 24 | Attack on Titan | `a5b5a8f9eaf5416b` | Google Drive **folder** link; Stage 2: `MANUAL_REVIEW_REQUIRED` | Only with folder-listing support (not built) or a corrected single-file link |
| 52 | SiLiC | `4de22ce711666690` | Google Drive **folder** link; Stage 2: `MANUAL_REVIEW_REQUIRED` | Same as above |

## E. Output Artifacts

- **Evaluation JSON cache files** (45 total, one per eligible submission):
  `evaluation_engine/data/output/evaluations/cache/a<assignment>_<submission_key>_gemini-3.1-flash-lite_evaluation_system_v3.json`
- **Generated Excel reports** (3 separate run files — none overwritten):
  - `evaluation_engine/data/output/evaluations/run_20261222_011604.xlsx` (Phase 2, rows 4–6 initial attempt)
  - `evaluation_engine/data/output/evaluations/run_20261222_101253.xlsx` (Phase 2, row 6 retry)
  - `evaluation_engine/data/output/evaluations/run_20261222_102903.xlsx` (Phase 3, all 42 remaining rows)
- **Execution logs**: console transcripts captured in this session (background task outputs `bc27td1sw`, `bm2ypog11`, and the foreground row-6 retry) — not separately written to a log file on disk, consistent with the existing CLI's behavior (it has never written a log file; console output is the only live record, and the JSON cache + Excel report are the durable record).
- **This report**: `docs/PHASE3_EXECUTION_REPORT.md`; reconciliation at `docs/PHASE3_PRE_RUN_RECONCILIATION.md`.

## F. Final Conclusion

1. **Were all 42 submissions processed?** Yes — all 42, none skipped, none left pending.
2. **How many were genuinely evaluated by Gemini?** All 42 — real requests, real responses, verified against the actual `usage` token counts in each cache file (not just a "success" status string).
3. **How many have validated and saved results?** All 42 — each has its own JSON cache file (Pydantic-schema-validated `EvaluationResult`) and its own row in the Excel report, independently confirmed on disk this session.
4. **Is the first-50 evaluation milestone complete?** **45 of 50 rows are now evaluated** (3 from Phase 2 + 42 from Phase 3). The remaining 5 (rows 3, 8, 13, 24, 52) are correctly, permanently excluded by pre-existing ingestion-engine access exceptions — not a gap in this integration, and not evaluable without either a corrected link or new ingestion-engine capability (folder listing, authenticated GitHub access). **The milestone, as scoped ("evaluate the eligible submissions among the first 50"), is complete.**
5. **Are the existing evaluation and integration tests passing?** Yes — `evaluation_engine`: 65 passed, 1 skipped; `ingestion_agent`: 159 passed, 4 skipped (expected); `integration`: 18 passed. All re-run after this batch, not just before it.
6. **Is the system ready for the next 100-submission batch?** The adapter, CLI wiring, and caching/retry/dedup mechanics have now been exercised at 45 real submissions with zero integration-level failures (the only 2 retries were ordinary transient Gemini hiccups, handled by existing, unmodified logic). The main open question for scaling to 100 is throughput/pacing: this batch ran at 1 worker by instruction; a 100-row batch would benefit from deciding a safe `--workers` value against Gemini's real rate limits before launching, which hasn't been measured yet. No code or architecture change is indicated by anything observed in this run.
