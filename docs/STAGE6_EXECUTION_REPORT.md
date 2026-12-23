# Stage 6 — Dual-Model 100-Assignment Execution Report

## 1. Final results

| Model | Existing reusable results (not re-charged) | New evaluations this stage | Final total |
|---|---:|---:|---:|
| Gemini 3.1 Flash Lite | 45 | 55 | **100** |
| GPT-6 Luna | 3 | 97 | **100** |

Every one of the 100 frozen-pool submissions now has a result from both
models. Verified directly against the cache files on disk, not assumed:
100 unique submission keys, both models' cache present for all 100, zero
missing files, and the reused counts (45/3) match exactly what Stage 5
projected — confirming no existing result was unnecessarily regenerated.

## 2. Controlled 5-assignment validation (rows 53, 54, 55, 57, 58)

Ran first, before the full remaining workload, exactly as instructed. All 9
required checks passed cleanly (correct identity, correct PDF retrieval,
successful responses, validated results, separate caches, real token usage,
separately-tracked timing, real cost, correct retry/failure logging). Full
detail in [STAGE6_5ASSIGNMENT_VALIDATION.md](STAGE6_5ASSIGNMENT_VALIDATION.md).
Validation passed, so the remaining workload proceeded automatically as
instructed.

## 3. Full execution

- Gemini: 50 remaining submissions processed, 1 worker. **49 evaluated, 1
  transient failure** (row 60, "Cognify" — `ConnectError: getaddrinfo
  failed`, a genuine DNS resolution error, correctly recorded with no
  fabricated token/cost data since no response was ever received). Retried
  immediately (safe — no `--force`, no existing cache to overwrite, nothing
  else was re-evaluated): **succeeded on retry.** Final state: 50/50.
- GPT-6 Luna: 92 remaining submissions processed, 1 worker, running
  concurrently with the Gemini batch (per the recommended "1 worker per
  provider"). **92/92 evaluated, 0 failures.**
- No submission outside the frozen 100 was touched. No existing cache file
  was overwritten (each write targets a filename keyed by
  `assignment_id + submission_key + model + prompt_version` — a different
  model name alone guarantees no collision, verified directly: exactly 1
  Gemini + 1 Luna cache file per submission, 100/100).

## 4. Timing anomaly (disclosed, not hidden)

Row 4 (SmartConnect AI, key `15132179e73600ec`) recorded a GPT-6 Luna
model-response time of **17,925.1 seconds (~5 hours)** — wildly inconsistent
with every other real observation (10.7–30.7s across the other 99 Luna
calls) and with the real wall-clock duration of the 92-call batch it was
part of (directly observed to complete in well under an hour). This is very
likely a monotonic-clock or host-level artifact coincident with that one
call's retries (3 attempts were needed), not a genuine 5-hour model
response. **The evaluation result itself (ratings, decision, token counts)
is unaffected and verified correct** — only the timing figure is suspect.
Both "as recorded" and "excluding this one value" statistics are reported
in the comparison workbook; neither was silently chosen or hidden.

## 5. Performance and cost — actual totals across all 100

| Metric | Gemini 3.1 Flash Lite | GPT-6 Luna (as recorded) | GPT-6 Luna (excl. timing anomaly) |
|---|---:|---:|---:|
| Average evaluation time (s) | 16.9 | 197.1 | **18.1** |
| Median evaluation time (s) | 5.4 | 17.5 | 17.5 |
| Fastest (s) | 3.6 | 10.7 | 10.7 |
| Slowest (s) | 305.8 | 17,925.1 (flagged) | 30.7 |
| Total model-response time (s) | 1,691.2 | 19,712.2 | **1,787.1** |
| Total input tokens | 407,238 | 1,350,046 | (unaffected by the timing flag) |
| Total output tokens | 71,082 | 170,219 | (unaffected) |
| Total tokens | 478,320 | 1,520,265 | (unaffected) |
| Average cost / assignment | $0.002084 (₹0.19) | $0.002201 (₹0.20) | (unaffected) |
| **Total API cost, all 100** | **$0.20843 (₹19.34)** | **$0.22011 (₹20.43)** | (unaffected) |
| ACCEPT decisions | 77 | 72 | |
| RESUBMIT decisions | 23 | 28 | |
| QC flags raised (UNVERIFIED/QUOTE_NOT_FOUND) | 24 | 17 | |

Gemini's token usage is tight and predictable across 100 real submissions.
GPT-6 Luna's token usage per submission is real and verified from provider
metadata, but — as flagged since Stage 4 — scales with document complexity
(page-image rendering), not a fixed ratio; it ended up costing **slightly
more than Gemini overall** ($0.220 / ₹20.43 vs $0.208 / ₹19.30) despite its lower headline
per-token price, confirming the variability already observed at small scale
now holds at 100 real submissions.

## 6. Actual API expenditure and remaining budget

| | Already spent (reused, not re-charged) | New spend this stage | Total (all 100×2, all time) |
|---|---:|---:|---:|
| Gemini | $0.09174 (₹8.51) | $0.11669 (₹10.83) | $0.20843 (₹19.34) |
| GPT-6 Luna | $0.00955 (₹0.89) | $0.21056 (₹19.54) | $0.22011 (₹20.43) |
| **Combined** | **$0.10129 (₹9.40)** | **$0.32725 (₹30.37)** | **$0.42854 (₹39.77)** |

*(INR figures use the mid-market rate of ₹92.8/$1 as of 2026-12-23; they are an approximate reference conversion, not a transaction rate.)*

**GPT-6 Luna budget**: stated $5.00 (₹464.00). Spent to date (all time): $0.22011 (₹20.43).
**Remaining: $4.77989 (₹443.57).** No shortfall; large margin remains for the next
batch.
**Gemini**: no explicit budget figure given; total spend to date ($0.208 / ₹19.30)
remains trivial, but I still cannot verify remaining account balance
programmatically — recommend an independent check before scaling further.

## 7. Model agreement — decisions and ratings

- **Decision agreement: 87/100** (Gemini and Luna reached the same
  ACCEPT/RESUBMIT decision). **13/100 disagreed** — full list in
  `Dual_Model_Comparison_100.xlsx`'s "Row-wise Comparison" sheet (highlighted).
- Criterion-by-criterion rating agreement is lower than decision agreement
  (expected — two independently-trained models rarely assign the identical
  qualitative label on every one of up to 5 criteria even when they reach
  the same overall decision); exact per-criterion match counts are in the
  "Criterion-wise Differences" sheet (500 rows — one per submission × criterion).

**This is agreement data only.** No mentor-approved ground-truth marks or
feedback exist in this project to compare either model against for actual
accuracy — this was explicitly checked and confirmed absent, not assumed.
**Per your own stated principle, agreement between two models is not the
same as either one being correct** — this report does not claim Gemini or
Luna is "more accurate," only where they agree and disagree, and by how much
they differ on cost/speed. A real accuracy assessment would require a
mentor-graded sample, which this project does not currently have.

## 8. Final validation (Stage 6 §6 checklist)

| Check | Result |
|---|---|
| 100 unique submission keys in the frozen pool | Confirmed |
| Both model outputs map to those same keys | Confirmed (100/100 cache files, key verified inside each file's own content, not just its filename) |
| Existing reusable results not unnecessarily regenerated | Confirmed: exactly 45 Gemini + 3 Luna reused, matching the Stage 5 projection exactly |
| No cache collisions | Confirmed: exactly 1 Gemini + 1 Luna cache file per submission, 100/100 |
| Regression tests | `evaluation_engine`: 65 passed, 1 skipped. `ingestion_agent`: 159 passed, 4 skipped (expected). `integration`: 34 passed. All re-run after the full 100×2 execution. |
| Successful / failed / pending counts | **Successful: 100/100 (both models). Failed (final state): 0/0. Pending: 0/0.** (One transient Gemini DNS failure occurred mid-run and was retried successfully — not counted as a final failure.) |

## 9. Deliverables

1. [dual_model/Gemini_Evaluation_100.xlsx](../dual_model/Gemini_Evaluation_100.xlsx)
2. [dual_model/GPT6_Luna_Evaluation_100.xlsx](../dual_model/GPT6_Luna_Evaluation_100.xlsx)
3. [dual_model/Dual_Model_Comparison_100.xlsx](../dual_model/Dual_Model_Comparison_100.xlsx) (Summary,
   Row-wise Comparison, Criterion-wise Differences, Feedback Comparison, Failed or Pending Cases)
4. Individual JSON cache records: `evaluation_engine/data/output/evaluations/cache/*.json` (200 files — 100 Gemini + 100 Luna)
5. Execution logs (this session's tool transcript) + raw per-call metrics:
   `dual_model/stage6_test5_gemini.json`, `stage6_test5_luna.json`,
   `stage6_remaining_gemini.json`, `stage6_remaining_luna.json`,
   `stage6_retry_row60_gemini.json`, `stage6_consolidated.json`
6. This report.

## Restrictions honored

No modification to the ingestion agent, approved rubrics, evaluation
prompts, or scoring logic. No modification to the original workbook or
official tracker. Nothing pushed to GitHub. No submission outside the
frozen 100 was processed. `--force` was never used. No failure was silently
marked successful (the one real failure is documented above, with its exact
error, before being resolved by a safe retry — not erased from the record).
