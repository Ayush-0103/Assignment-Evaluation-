# Stage 6 — Controlled 5-Assignment Validation

Rows tested (pending for both models, selected from the frozen pool): **53,
54, 55, 57, 58**. Both providers run concurrently, 1 worker each.

| Check | Result |
|---|---|
| Correct team/assignment identification | 10/10 (5 rows × 2 models) — `submission_key` and `team_name` both matched the frozen pool exactly, verified directly |
| Correct PDF retrieval | 10/10 — real retrieval times logged (0.0–0.031s, consistent with local disk, not network) |
| Successful API responses | 10/10 |
| Validated evaluation results | 10/10 — schema-validated `EvaluationResult`, `evaluated` status requires passing `check_against_rubric` |
| Separate JSON cache records | Confirmed: exactly 1 Gemini + 1 Luna cache file per submission, zero collisions |
| Actual token usage | Real, captured for all 10 (Gemini 2,939–4,564 in / 628–762 out; Luna 2,679–15,054 in / 1,466–2,214 out) |
| Model-response time | Captured separately per call (Gemini 4.1–177.9s; Luna 14.6–21.9s) |
| Estimated cost per assignment | Computed from real tokens × verified pricing (Gemini $0.0018–$0.0023 / ₹0.17–₹0.21; Luna $0.0012–$0.0026 / ₹0.11–₹0.24 — INR at ₹92.8/$1, 2026-12-23 mid-market rate) |
| Retry/failure logging | 0 retries needed on any of the 10; mechanism already proven correct in Stage 4 |

**No systemic issue, identity mismatch, incorrect PDF mapping, missing usage
metadata, or cache collision found.** Regression suite re-confirmed green
(65 passed/1 skipped; 34 passed) with zero source changes this stage.

One data point worth flagging, not a problem: Gemini's row 53 took 177.9s on
a single attempt (0 retries) — real latency variance, not an error. Luna's
per-row input tokens again varied document-by-document (2,679–15,054),
continuing the pattern from Stage 4/5.

**Validation PASSED. Proceeding automatically with the remaining workload**
(50 more Gemini, 92 more Luna), per your instruction.
