# Stage 5 — 100-Assignment Pool Reconciliation

**No Gemini or GPT-6 Luna API calls were made in this stage.** Everything
below comes from reading the real workbook, the real ingestion-engine
database, and the already-existing JSON cache files on disk — all read-only.

## 1–3. Selection

| | |
|---|---:|
| Total submissions inspected (full real workbook) | **1,058** |
| Total eligible submissions in the full workbook | **872** |
| **Final frozen pool** | **100** |

**Selection rule**: the first 100 eligible submissions, in workbook row
order (rows 4–116; 14 rows in that span were ineligible — all 14 for the
same reason, see §7/§8 below — so 114 rows were scanned to collect 100
eligible ones). This is deterministic and reproducible: re-running the same
scan against the same workbook and the same `downloads.db` yields the exact
same 100. It also naturally includes every one of the 45 already-evaluated
rows from the first 50, since they are the earliest-row eligible
submissions — maximizing reuse was the explicit goal, and this selection
rule achieves it without needing a special case.

Eligibility required, for every row, all four of: rubric available
(assignment 1–3), an extractable submitted-link URL, a `downloads.db`
record with `validation_status=VALID` and the recorded PDF actually present
on disk, and identity agreement (team/PS/student fields, normalized)
between the workbook row and that record — exactly the same four checks
used for the first-50 pre-run validation, re-run here against the full
workbook.

Assignment-number distribution in the frozen 100: **81 × Assignment 1, 10 ×
Assignment 2, 9 × Assignment 3.**

## 4. Identity and PDF Verification

- **Identity mismatches found in the frozen 100: 0.** Checked for every one
  of the 100 — not assumed.
- **Invalid/unavailable PDFs in the frozen 100: 0.** `validation_status`
  confirmed `VALID` and the file confirmed present on disk for all 100 —
  not merely "a database row exists."
- **Duplicate submission keys in the frozen 100: 0.** `len(set(keys)) == 100`
  asserted directly, not inferred.
- **Missing rubrics in the frozen 100: 0** — by construction (rubric
  availability was one of the four eligibility gates).

## 2. Gemini / Luna reuse classification

| | Count |
|---|---:|
| Gemini result already available and reusable | **45** |
| Gemini evaluation pending | **55** |
| GPT-6 Luna result already available and reusable | **3** |
| GPT-6 Luna evaluation pending | **97** |
| Submissions with **both** models already done (rows 7, 9, 10) | 3 |

**Reusability was verified, not assumed**, against every one of the 5
conditions in the brief: for each of the 100, I checked that a cache file
exists at the exact path `a{assignment}_{submission_key}_{model}_{prompt_version}.json`,
that the cache's own stored `submission_key.digest` matches the pool
entry's key (catching any accidental filename/content divergence), that
its `model` field equals the exact current model string (`gemini-3.1-flash-lite`
or `gpt-6-luna`), and that its `prompt_version` field equals the current
`PROMPT_VERSION` constant (`evaluation_system_v3`) read live from
`tf_eval.evaluation.prompt_builder` — not hard-coded or assumed stale. All
45 Gemini and all 3 Luna cache files matched on every condition; zero were
found stale, mismatched, or otherwise non-reusable.

## 5. Cost and Token Baseline

**Already spent (not to be re-spent — these are the reusable results above):**

*(INR figures below use the mid-market rate of ₹92.8/$1 as of 2026-12-23 — an approximate reference conversion, not a transaction rate.)*

| | Calls | Input tokens | Output tokens | Cost |
|---|---:|---:|---:|---:|
| Gemini (real) | 45 | 174,459 | 32,086 | $0.09174 (₹8.51) |
| GPT-6 Luna (real) | 3 | 68,898 | 5,329 | $0.00955 (₹0.89) |

**Projected cost for the remaining pending calls** — using the real
per-call cost distribution actually observed, not a single fixed ratio:

| Provider | Pending calls | Observed per-call cost range (n, real) | Low estimate | Mid estimate (avg) | High estimate |
|---|---:|---|---:|---:|---:|
| Gemini | 55 | $0.001687–$0.003308 (n=45) | $0.0928 (₹8.61) | $0.1121 (₹10.40) | $0.1819 (₹16.88) |
| GPT-6 Luna | 97 | $0.001494–$0.005370 (n=3) | $0.1449 (₹13.45) | $0.3089 (₹28.67) | $0.5209 (₹48.34) |

**Gemini's range is tight (max is under 2x min across 45 real samples) — this
estimate is reasonably reliable.** **GPT-6 Luna's range is wide (max is
3.6x min, from only 3 real samples)** — its PDF handling renders page
images internally (confirmed from OpenAI's own documentation, and directly
observed: one submission's input-token count was 9x another's for a
same-size task), so cost scales with document complexity (likely page
count/image density) far more than Gemini's does. **This estimate should be
treated as a wide, low-confidence range, not a reliable prediction** — it
will not sharpen until more real Luna calls are made, which is exactly
what Stage 7 will provide.

**Combined projected total (already spent + pending, both providers):**
low **$0.339 (₹31.46)**, mid **$0.522 (₹48.44)**, high **$0.804 (₹74.61)** — all well inside the
stated $5 (₹464.00) Luna budget, with no indication of a Gemini-side cost problem
either (total Gemini spend across all 100, low-to-high, projects to
roughly $0.18–$0.27 / ₹16.70–₹25.06).

## 8. Budget / Shortfall Check

- **GPT-6 Luna**: stated budget $5.00 (₹464.00). Already spent $0.00955 (₹0.89). Projected
  additional spend (pending 97 calls): $0.14–$0.52 (₹13–₹48). **Total projected Luna
  spend: well under $1 (₹93), against a $5 (₹464) budget — no shortfall, large margin.**
- **Gemini**: no explicit budget figure was given beyond "credits may be
  replenished if required." I have **no way to check remaining Gemini
  account balance programmatically** (no balance/quota endpoint was found
  or used) — this is a real, acknowledged gap, not a silent assumption.
  What is verified: billing is demonstrably working (45 real, successfully
  billed calls already completed this session), and the projected
  additional spend is trivial ($0.09–$0.18 / ₹8–₹17). **Recommend you independently
  confirm sufficient remaining Gemini credit before Stage 6**, though the
  amount needed is small enough that this is unlikely to be a real
  constraint.

## 6/7/9/10. Counts (consolidated)

| Metric | Count |
|---|---:|
| Total submissions inspected | 1,058 |
| Total eligible submissions (full workbook) | 872 |
| Final selected pool | 100 |
| Existing reusable Gemini results | 45 |
| Pending Gemini evaluations | 55 |
| Pending GPT-6 Luna evaluations | 97 (3 already done) |
| Valid PDFs (in the frozen 100) | 100/100 |
| Missing rubrics (in the frozen 100) | 0 |
| Duplicate submission keys (in the frozen 100) | 0 |
| Identity mismatches (in the frozen 100) | 0 |

## 11. Unresolved Risks

1. **Gemini account balance not independently verifiable by me** — flagged
   above, low-confidence-but-likely-fine given the trivial projected amount.
2. **GPT-6 Luna's cost estimate carries real uncertainty** (n=3, 3.6x
   observed spread) — the $0.14–$0.52 range for the 97 pending calls could
   widen further once more real data exists; this is not a defect in the
   estimate, it's an honest reflection of a genuinely variable cost driver
   (page-image rendering scales with document complexity).
3. **None of the 97 pending Luna submissions have been through the live
   model yet** — Stage 4's 3-submission validation proved the mechanism
   works, but 97 more real calls could still surface a provider-side issue
   (rate limiting, a different document shape triggering a new error) that
   3 samples didn't catch. This is inherent to any phased rollout, not a
   gap in this stage's work.
4. **14 rows within the pool's row-span (4–116) were excluded, all for the
   same reason**: no ingestion-engine record exists for that submission
   (the pre-existing Stage 2 access-exception category already documented
   for the first 50 — e.g. restricted/login-required/folder links). None
   were excluded for identity mismatch, missing rubric, or invalid PDF.
   This is a pre-existing data characteristic, not something this stage
   introduced or needs to resolve.

## 12. Regression check

`evaluation_engine` test suite: 65 passed, 1 skipped. `integration` test
suite (adapter, OpenAI provider, CLI wiring, evaluation integration): 31
passed. Both re-run this stage, after no production code changes (Stage 5
is pool-selection and reconciliation only — no source file was touched).

## Final Decision Gate

# READY

The 100-assignment pool is frozen at
[dual_model/DUAL_MODEL_100_ASSIGNMENT_POOL.xlsx](../dual_model/DUAL_MODEL_100_ASSIGNMENT_POOL.xlsx)
(also [.json](../dual_model/DUAL_MODEL_100_ASSIGNMENT_POOL.json) and
[.csv](../dual_model/DUAL_MODEL_100_ASSIGNMENT_POOL.csv) snapshots).

- **Reusable now**: 45 Gemini results, 3 GPT-6 Luna results (3 submissions
  have both) — zero wasted API spend on these when Stage 6/7 runs.
- **Pending**: 55 new Gemini calls, 97 new GPT-6 Luna calls — both counts
  verified against the frozen list, not estimated.
- **Projected additional cost**: $0.23–$0.70 (₹21–₹65, mid $0.42 / ₹38.98), against a stated
  $5 (₹464) Luna budget with large headroom; Gemini-side balance not independently
  verifiable but the amount needed is trivial.
- **Both models will evaluate the exact same 100 submissions** — confirmed
  by construction: one frozen list, one `submission_key` per row, both
  providers draw their PDF bytes from the same `get_pdf_bytes(submission_key)`
  call for the same key.
- Zero identity mismatches, zero duplicate keys, zero missing rubrics, zero
  invalid PDFs across all 100 — each checked directly, not assumed.

**Waiting for your approval before Stage 6.**
