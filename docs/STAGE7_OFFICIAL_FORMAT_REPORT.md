# Stage 7 — Official-Format Excel Restructuring

No evaluation was re-run. No API call was made. This stage reads the
already-existing, already-validated consolidated dataset
(`dual_model/stage6_consolidated.json`, itself built from the 200 real
JSON cache files) plus a small, read-only re-read of the real workbook for
four identity fields not previously extracted (Student Name, Cohort,
Submission Name, Submitted Assignment Comments — metadata only, not
evaluation results). No source code in `evaluation_engine/`,
`ingestion_agent/`, or `integration/` was touched.

## 1. Reference sheet — accessed and independently verified

**Access method**: the sheet is public ("Anyone with the link"). Fetched
two ways and cross-checked against each other: (a) `WebFetch` on the share
URL, (b) a direct, unauthenticated `export?format=xlsx` download read with
`openpyxl`. Both agreed exactly on every header — I did not trust a single
fetch, since an LLM-summarized fetch of a JS-rendered page can hallucinate
plausible-looking content, and I wanted independent confirmation before
building anything on it.

**Tabs found**: `2nd year`, `Assignment 1`, `Assignment 2`, `Assignment 3`,
`Interesting submissions`. Only the three `Assignment N` tabs match our
pipeline's output semantically (identical identity columns to
`tf_eval.importing.columns`, criterion columns matching our actual rubric
`area` text verbatim and in the same order) - `2nd year` is a broader
cross-course submission tracker with unrelated columns (b2c/B2B, Course,
etc.), and `Interesting submissions` is a curated showcase tab, not a
format template. **The three `Assignment N` tabs are treated as the source
of truth; the other two were not replicated.**

**Important discovery, unrelated to this task's scope but worth flagging**:
rows 2+ of the `Assignment N` tabs are not an empty template — they contain
**real, historical mentor-graded evaluations** (real student names, real
ratings, real "Accepted"/"Re-submit" decisions, real feedback paragraphs).
This is the mentor-approved ground truth that earlier reports (Stage 6)
noted as unavailable for a real accuracy comparison. Out of scope for this
formatting task, but flagged for a future one.

## 2. Exact reference column structure (pulled programmatically, never hand-typed)

**Assignment 1** (15 columns): `Student Name, Student Unique id, Cohort,
Problem Statement Name, Problem Statement Id, Team Name, Submission Name,
Submitted Link,` then 5 criterion columns (each with the rubric question
embedded after a newline) titled `1. User and Context`, `2. Observation &
Interviews`, `3. Evidence & Quotes`, `4. How Might We (HMW)`, `5. Three
Possible Solutions`, then `6. Additional Feedback`, then `Select Status
(Accepted / Re-Submit)`.

**Assignment 2** (16 columns): identical identity block, but with
**`Problem Statement Id` appearing twice** — once in the normal identity
position, once again immediately before the criteria. Verified this is a
real, consistent feature of the template (not a one-off typo): every
historical data row has the *same* PS ID value in both columns. **Preserved
exactly as-is**, not "fixed." Criteria: `1. Research Plan & Participant
Selection, 2. Face-to-Face Interviews & Evidence, 3. AEIOU Context
Observation, 4. Mind Map, 5. Empathy Map`, then Additional Feedback and
Select Status.

**Assignment 3** (15 columns): identity block plus `Submitted Assignment
Comments` (a real, available workbook column - `tf_eval`'s own
`columns.COMMENTS`), then only **4 criterion columns**: `1. User Persona
Clarity, 2. User Understanding & Empathy, 4. Pain Point Identification, 5.
Problem Definition` — note the numbering genuinely skips "3." in the
source template, and the feedback column is itself mislabeled `4.
Additional Feedback` (reusing "4." a second time) rather than "6." as the
other two tabs do. **Both quirks preserved exactly**, not corrected -
per the instruction to treat the reference as source of truth.

## 3. Critical finding: Assignment 3's rubric has 5 criteria, the reference has 4

`config/rubrics/assignment_3.json` defines **5** questions: User Persona
Clarity (q1), User Understanding & Empathy (q2), **User Journey Mapping
(q3)**, Pain Point Identification (q4), Problem Definition (q5). The
reference sheet's Assignment 3 tab has **no column at all** for "User
Journey Mapping." This is a genuine mismatch between what the pipeline
evaluates and what the official template records — not a bug introduced by
this task.

**Resolution, per your own instructions ("do not add extra columns to the
main output" + "never silently discard information")**:
- The **official-format** output for Assignment 3 includes only the 4
  criteria the reference has a column for (q1, q2, q4, q5) - q3 is excluded
  from the main file.
- The **detailed** output includes all 5 criteria for every Assignment 3
  row, with q3 explicitly labeled `"NO - not present in the official
  reference sheet for Assignment 3"` in its own flag column, and highlighted.
  Nothing was discarded.

## 4. Field mapping (official-format output)

| Official column | Source |
|---|---|
| Student Name | Real workbook, `columns.STUDENT_NAME` (re-read, not previously in the cache) |
| Student Unique id | `submission_key.student_id` (already in cache) |
| Cohort | Real workbook, `columns.COHORT` (re-read) |
| Problem Statement Name / Id | Already in cache (`ps_name`/`ps_id`) |
| Team Name | Already in cache |
| Submission Name | Real workbook, `columns.SUBMISSION_NAME` (re-read) |
| Submitted Link | Already in cache (`original_url`) |
| Submitted Assignment Comments (A3 only) | Real workbook, `columns.COMMENTS` (re-read) |
| Criterion columns | `EvaluationResult.criteria[].rating`, mapped by rubric `area` text and `id`, verified against `config/rubrics/assignment_{1,2,3}.json` directly - not assumed positional |
| Additional Feedback | `EvaluationResult.student_feedback` (the full feedback paragraph - matches the column's own parenthetical description, "what stood out... what needs to be improved") |
| Select Status | `EvaluationResult.decision`, mapped `ACCEPT -> "Accepted"`, `RESUBMIT -> "Re-Submit"` (the header's own canonical hint text; historical rows show inconsistent casing like `"Accept"`/`"Re-submit"` which was not replicated, since the header defines the intended values, not those human-entry variations) |

**Fields with no mapping in the official output**: `criterion.reasoning`
(per-criterion justification), `platform_alignment`, `remark`, `qc_status`,
`quotes_checked`/`quotes_found`, `processing_status`, timing, retries,
tokens, cost, model/prompt version, `submission_key`, assignment 3's q3
rating/reasoning. **All of these are preserved in the detailed workbook —
none were discarded.**

## 5. Validation results

- **100 unique submission keys** in the source dataset, both models.
- **Official-format files**: 81 + 10 + 9 = **100 rows across the 3 sheets,
  for both models** - matches the frozen pool exactly.
- **Detailed files**: **100 rows, both models** - one row per submission,
  all fields retained.
- **Exhaustive automated cross-check** (not spot-checking): every one of
  the 200 (100 submissions × 2 models) official-format rows was compared
  field-by-field against the original cache-derived data - criterion
  ratings, decision label, and feedback text. **Zero mismatches.** No
  evaluation mark, rating, decision, or feedback was altered during
  reformatting.
- **No duplicate or missing records**: every submission key appears exactly
  once per model, confirmed by key-set comparison against the frozen pool.
- **Identity correctness**: every row's official-format identity fields
  (team, student, PS) were re-derived from the same real workbook row the
  original evaluation used - not reconstructed from the cache alone - and
  matched by that row's exact original submitted URL before being written.

## 6. Confirmation

No evaluation logic, prompt, rubric, scoring, or decision rule was touched.
No existing JSON cache file was modified or overwritten. No existing Excel
output (`Gemini_Evaluation_100.xlsx` etc. from Stage 6) was deleted. The
original input workbook, the official Google Sheet, and the project tracker
were never written to - only read. Nothing was pushed to GitHub.

## Deliverables

| Model | Official Main Output | Detailed Output |
|---|---|---|
| Gemini 3.1 Flash Lite | `dual_model/Gemini_Evaluation_Official_Format.xlsx` | `dual_model/Gemini_Evaluation_Detailed.xlsx` |
| GPT-6 Luna | `dual_model/GPT6_Luna_Evaluation_Official_Format.xlsx` | `dual_model/GPT6_Luna_Evaluation_Detailed.xlsx` |

(Note: per the earlier decision to keep real student-derived evaluation
output out of the public GitHub repo, these four files - like the Stage 6
outputs - remain local only, under `dual_model/`, which is gitignored.)
