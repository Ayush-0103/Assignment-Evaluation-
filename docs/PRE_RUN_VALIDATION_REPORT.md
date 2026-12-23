# Pre-Run Validation Report — First 50 Workbook Rows

**Workbook used:** `C:\Users\dell\OneDrive\Desktop\converting agent\APPROVED ASS.xlsx`
(read in place, not copied into this workspace; SHA-256-identical to the
Desktop's `APPROVED ASS (1).xlsx` copy — confirmed same file, and it is the
exact file Stage 1/2/3 of the ingestion engine were run against, so its row
order matches the already-built `downloads.db`/`access.db` exactly).

**Ingestion database used:** `C:\Users\dell\OneDrive\Desktop\converting agent\data\state\downloads.db`
(951 records) and `...\access.db` (for exclusion-reason lookups), read-only,
via the same `INGESTION_STATE_DIR` already configured in `ingestion_agent/.env`.

**Method:** loaded the real workbook with `tf_eval.importing.excel_reader.read_source_table`
(the same function the evaluation engine itself uses), took the first 50 data
rows (Excel rows 3–52; rows 1–2 are title/header), computed each row's
`submission_key` digest with `tf_eval.identity.submission_key.submission_key`
(the evaluation engine's own identity code, unmodified), and looked each key
up directly in the ingestion engine's own `downloads.db`. Nothing was
written to either database. No Gemini call was made.

## Summary

| Check | Count |
|---|---:|
| **Total rows selected** | **50** |
| Rows with a usable link (`extract_urls` found ≥1 URL) | 50 |
| Rows with an available rubric (assignment 1–3) | 50 |
| **Matching ingestion-engine records** | **45** |
| **Valid PDFs available** (record found, `validation_status=VALID`, file exists on disk) | **45** |
| **Missing/unavailable PDFs** | **5** |
| Identity mismatches (team/PS/student fields disagree between the row and the matched record) | **0** |
| Missing rubrics | 0 |
| Duplicate submission keys within this batch of 50 | 0 |
| Test accounts flagged (`@talentfarm.ai` / `candidate*`) | 1 (row 3 — also one of the 5 missing-PDF rows) |
| **Fully eligible for evaluation** | **45** |

All 50 rows parsed cleanly, all 50 have an extractable link, and all 50 map to
an assignment with a rubric (all are Assignment 1, 2, or 3). **Zero identity
mismatches** — for every one of the 45 matched records, the row's own
`team_name`/`ps_id`/`ps_name`/`student_id` (normalized) agree exactly with the
`DownloadRecord`'s stored identity fields. **Zero duplicate keys** within this
batch — no risk of evaluating the same submission twice inside this run.

## The 5 excluded rows, with their exact reason

| Row | Team | Submission key | Reason | Source |
|---|---|---|---|---|
| 3 | Team ABC *(also a test account — `@talentfarm.ai`/`candidate*` pattern)* | `9c81a4b5da7b7aa1` | Link is a GitHub URL; Stage 2 access check: `RESTRICTED`, HTTP 403 — "may be a GitHub API rate limit (unauthenticated: 60 requests/hour/IP) rather than a genuine permission error" | `access.db` |
| 8 | Third Angle | `508ba7375bd76a3e` | Google Drive link; Stage 2: `LOGIN_REQUIRED` — "redirected to Google sign-in" (HTTP 200, but an interstitial page, not the file) | `access.db` |
| 13 | RedPulse | `c2eab1b26a2865e3` | Google Drive link; Stage 2: `LOGIN_REQUIRED` — "redirected to Google sign-in" | `access.db` |
| 24 | Attack on Titan | `a5b5a8f9eaf5416b` | Google Drive **folder** link; Stage 2: `MANUAL_REVIEW_REQUIRED` — "folder share: needs listing, not a single file" | `access.db` |
| 52 | SiLiC | `4de22ce711666690` | Google Drive **folder** link; Stage 2: `MANUAL_REVIEW_REQUIRED` — "folder share: needs listing, not a single file" | `access.db` |

None of these 5 are a bug in the integration — each is a real, already-recorded
access exception from the ingestion engine's own Stage 2, part of the
previously-reported 107 access exceptions. The adapter will correctly return
`UNSUPPORTED`/`NOT_FOUND` for each (no record exists in `downloads.db` because
Stage 3 never attempted a download for a submission Stage 2 already marked
inaccessible) and `evaluate_row` will skip them with a clear note — not crash,
not fabricate a result.

## Other data-quality flags noted (informational — not exclusions)

tf_eval's own existing anomaly checks (`importing/checks.py`, run unmodified)
flagged the following on rows otherwise eligible — surfaced here for
visibility, not acted on, since they don't block evaluation:

- **`TEAM_NAME_MULTIPLE_PS`** (info) — rows 4, 17, 18, 25, 41, 42, all team
  "SmartConnect AI": the same team name appears against more than one problem
  statement elsewhere in the workbook. Not a blocker — each row's own
  submission_key is still unique and correctly resolved.
- **`PS_ID_MULTIPLE_NAMES`** (warning) — rows 10 (SSPL), 39 (AASR): the same
  Problem Statement ID appears with more than one PS name elsewhere in the
  workbook. Pre-existing data-quality note in the source workbook, not
  introduced by this integration.
- **`REPEATED_SUBMISSION`** (info) — rows 6, 7, 8 (all "Third Angle"): more than
  one submission recorded for the same assignment. Each still has its own
  distinct submission_key (confirmed: no duplicate keys in this batch); row 8
  is additionally excluded above for a separate, unrelated access reason.

## Conclusion of Phase 1 validation

**45 of the first 50 rows are fully eligible for evaluation right now** — a
real, already-downloaded, already-validated PDF exists for each, correctly
attributed to the right team/student by submission_key, with a rubric
available. The remaining 5 have clear, previously-recorded, non-bug reasons
for exclusion. **This validation did not assume all 50 rows would be ready —
it checked each one individually, and 10% were correctly found not to be.**

Phase 1's CLI wiring (see below) and this validation are both complete.
**Phase 2 (the live Gemini smoke test) cannot proceed** — see
[INTEGRATION_REPORT.md](INTEGRATION_REPORT.md)'s companion note; no
`GEMINI_API_KEY` is configured anywhere in this environment (checked: the
shell environment, `evaluation_engine/.env`, and the original project's
`.env` — all blank or unset). Per the standing rule against fabricating
results or making unapproved paid API calls, Phases 2–5 are paused here
pending an authorized key.

## CLI wiring completed this phase

`evaluation_engine/src/tf_eval/cli.py` was given one small, additive hook
(`fetcher_override`, defaulting to `None` — today's exact behavior,
`fetch_public`, when left unset) so the ingestion engine can be wired in
without `tf_eval` importing anything ingestion-related. `integration/cli.py`
(new) sets that hook to an ingestion-engine-first, `fetch_public`-fallback
composition. Full detail, the exact diff, and the regression tests proving
default behavior is unchanged are in
[INTEGRATION_REPORT.md](INTEGRATION_REPORT.md)'s updated "Files modified"
section.

Usage once a key is available:
```
.venv\Scripts\python -m integration.cli evaluate --row 4 5 6 7 9 10 11 12 14 15 ... --workers 1
```
(pass the 45 eligible row numbers explicitly via `--row`, skipping 3, 8, 13,
24, 52 — or pass all 50 and let the 5 skip naturally with the exact notes
above, which is equally safe and arguably better for an honest record of what
was attempted).
