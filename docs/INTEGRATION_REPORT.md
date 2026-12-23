# Integration Report

## Files added

```
Assignment-Evaluation-Integrated/
├── evaluation_engine/        fresh git clone of TF_Ai-evaluation @ 1fca59d, UNMODIFIED
├── ingestion_agent/           code copy of the standalone ingestion engine, UNMODIFIED source
│                               + ingestion_agent/.env            [NEW - see "Files modified" below]
├── integration/                [ALL NEW]
│   ├── __init__.py
│   ├── integration_config.py   resolves the ingestion engine's real data/state location
│   ├── ingestion_fetcher.py    the adapter: fetch_by_submission_key, build_ingestion_fetcher
│   └── cli.py                  sets tf_eval.cli.fetcher_override (ingestion-first, fetch_public fallback), delegates to tf_eval.cli.main
├── tests/                      [ALL NEW]
│   ├── __init__.py
│   ├── test_ingestion_fetcher.py       9 adapter unit tests
│   ├── test_evaluation_integration.py  4 evaluate_row integration tests
│   └── test_cli_wiring.py              5 CLI-hook regression tests
├── docs/                        [ALL NEW]
│   ├── REPOSITORY_AUDIT.md
│   ├── INTEGRATION_ARCHITECTURE.md
│   ├── PRE_RUN_VALIDATION_REPORT.md
│   └── INTEGRATION_REPORT.md (this file)
├── pyproject.toml               [NEW] pytest config only (testpaths), so `integration`/`tests` are importable as packages from the workspace root
└── README.md                    [NEW]
```

**Not added, by design:** `ingestion_agent/data/`, `evaluation_engine/data/`
(beyond what each project creates at runtime), any real student workbook, any
real `.env` secret.

## Files modified

**One file was modified inside `evaluation_engine/src/`, explicitly requested
and authorized by the project owner for the first controlled evaluation run:**

- **`evaluation_engine/src/tf_eval/cli.py`** — added a module-level hook,
  `fetcher_override: Callable[[str], FetchResult] | None = None`, and changed
  `cmd_evaluate`'s one `evaluate_row(...)` call site to pass
  `fetcher=fetcher_override or fetch_public` instead of omitting `fetcher`
  entirely (which defaulted to `fetch_public` anyway). **Net effect when the
  hook is left unset: byte-for-byte identical behavior to before this
  change** — `fetcher_override or fetch_public` evaluates to the exact same
  `fetch_public` object `evaluate_row` already defaulted to. Proven, not
  assumed: `tf_eval`'s own 65-test suite still passes identically after this
  change (see "Existing evaluation functionality preserved" below), plus two
  new dedicated regression tests
  (`test_default_behaviour_unchanged_when_override_is_unset`,
  `test_override_is_honored_when_set` in `tests/test_cli_wiring.py`) assert
  the exact object passed to `evaluate_row` in both the unset and set cases.
  No prompt, rubric, scoring function, or output writer was touched. This is
  the smallest change that makes the CLI wireable at all — the alternative
  (teaching `tf_eval` to import `ingestion_agent`/`integration` directly)
  would have coupled the evaluation engine's only entry point permanently to
  one specific ingestion implementation, which was deliberately avoided.

**`ingestion_agent/src/` remains completely unmodified** — confirmed by
`git status --short`/`git diff --stat` staying clean inside the original
"converting agent" project (the code copy in this workspace isn't under git,
but is a byte-for-byte copy, never edited after copying — see
`REPOSITORY_AUDIT.md` §2.1).

One file was added (not modified) outside both packages' source trees:

- **`ingestion_agent/.env`** — new, not present in the original "converting
  agent" project (which only ships `.env.example`). Contains
  `INGESTION_STATE_DIR` and `INGESTION_DOWNLOAD_DIR`, set to the **original**
  ingestion project's absolute `data/state` and `data/downloads` paths. This is
  configuration, not code — it exists so this workspace's copy of
  `ingestion_agent`'s code resolves to the one real, authoritative database
  instead of an empty/local one. No secret is present in it (neither project's
  real `.env` ever contained a non-blank `GEMINI_API_KEY` either, confirmed by
  reading both).

## Files removed

**None.** No file from either source project was deleted, in this workspace or
in either original project. Per the audit in
[REPOSITORY_AUDIT.md](REPOSITORY_AUDIT.md) §1.7, nothing in Project A was
classified REDUNDANT or LEGACY, so there was nothing to remove.

## Why each addition was necessary

- `integration/` exists because neither existing package can call the other:
  `tf_eval`'s `fetcher` seam takes a URL; `ingestion_agent`'s retrieval API takes
  a submission key. Something has to bridge them — see
  [INTEGRATION_ARCHITECTURE.md](INTEGRATION_ARCHITECTURE.md) for why that bridge
  needed no modification to either side.
- `ingestion_agent/.env` exists because the code copy, run from a new location,
  would otherwise default to a local, empty `data/state` directory and report
  every submission as unavailable — not because the code is non-portable, but
  because pointing at the *one* real database is the entire point of "don't
  duplicate the source of truth."
- `tests/` exists because the brief requires adapter unit tests, evaluation
  integration tests, and a demonstrated regression check — see below.

## Existing evaluation functionality preserved

- `evaluation_engine`'s own 66-test suite: **65 passed, 1 skipped**, run from a
  fresh isolated venv on the unmodified clone (Phase 2 audit) **and again** from
  the shared integrated venv alongside `ingestion_agent` and `integration`
  (regression check) — **identical result both times.**
- No prompt file, rubric JSON, scoring function, or output-writer function was
  read-then-changed. Only read, to design the adapter interface.

## Ingestion functionality integrated

- `ingestion_agent`'s own 163-test suite: **163 passed, 0 skipped**, run from its
  original project's own venv (untouched). Re-run from the shared integrated
  venv on the code copy: **159 passed, 4 skipped** — the 4 skips are exactly
  `test_pipeline_real_workbook.py`'s tests, which correctly self-skip because the
  real private workbook was deliberately not copied into this workspace. Same
  159 non-workbook tests pass in both locations.
- `get_pdf_bytes`, `get_pdf_record`, `is_pdf_available`, `PdfNotAvailable` are
  used exactly as published, imported from the copied `ingestion_agent` package
  — not re-implemented or duplicated.

## Tests executed and results

| Suite | Command | Result |
|---|---|---|
| `evaluation_engine` (isolated venv, Phase 2 audit) | `evaluation_engine/.venv/Scripts/python -m pytest -q` | 65 passed, 1 skipped |
| `evaluation_engine` (shared integrated venv, regression) | `.venv/Scripts/python -m pytest -q evaluation_engine/tests` | 65 passed, 1 skipped — **identical** |
| `ingestion_agent` (its own original venv) | `"converting agent"/.venv/Scripts/python -m pytest -q` | 163 passed, 0 skipped |
| `ingestion_agent` (shared integrated venv, code copy) | `.venv/Scripts/python -m pytest -q ingestion_agent/tests` | 159 passed, 4 skipped (workbook-dependent, expected) |
| **New: adapter unit tests** | `.venv/Scripts/python -m pytest -q tests/test_ingestion_fetcher.py` | **9 passed** |
| **New: evaluation integration tests** | `.venv/Scripts/python -m pytest -q tests/test_evaluation_integration.py` | **4 passed** |
| **New: CLI wiring regression tests** | `.venv/Scripts/python -m pytest -q tests/test_cli_wiring.py` | **5 passed** |

All 18 new tests, plus both full original suites, pass — re-confirmed again
after the `cli.py` change (see commands above, run a second time post-change).
**No existing test started failing because of this integration, including
after the CLI modification.**

### What the new tests actually prove

- `test_correct_submission_key_is_resolved_from_the_row` — the submission_key
  `tf_eval`'s own identity code computes for a row is the *exact* key the
  adapter looks up and the *exact* key `ingestion_agent` would have computed
  independently. This is the one fact the whole design depends on, and it's
  asserted directly, not assumed.
- `test_evaluate_row_reaches_evaluator_with_ingestion_engine_bytes` — runs the
  real, unmodified `evaluate_row` with the adapter as `fetcher`; confirms the
  exact PDF bytes retrieved from the (synthetic, temporary) ingestion database
  reach the (mocked) evaluator unchanged, and that `sniff_kind` on those bytes
  returns `"pdf"`.
- `test_evaluate_row_is_skipped_when_ingestion_engine_has_no_valid_pdf` /
  `..._for_a_url_the_ingestion_engine_never_saw` — confirm the pipeline's
  existing SKIPPED handling triggers correctly, and that the evaluator is
  provably never called (`AssertionError` if it is) when the PDF isn't
  available — no wasted Gemini calls on unavailable submissions.
- The 5-case error-handling matrix in
  [INTEGRATION_ARCHITECTURE.md](INTEGRATION_ARCHITECTURE.md) is each a dedicated
  test; none of them let an exception escape the adapter.

## Smoke test — real data, zero Gemini calls

No `GEMINI_API_KEY` is available or was fabricated in this environment
(confirmed: unset). The brief explicitly prohibits paid API calls without an
authorized key and explicit approval, so **no Gemini evaluation was performed.**
What *was* verified, live, against the real 951-submission database at its
original location (read-only; no writes to that database):

1. `integration.integration_config.resolve_state_dir()` correctly resolves to
   `C:\Users\dell\OneDrive\Desktop\converting agent\data\state` via
   `ingestion_agent/.env`.
2. `fetch_by_submission_key` retrieved 5 real, distinct submissions' PDF bytes —
   each `status == "ok"`, each `content_type == "application/pdf"`, each
   `data.startswith(b"%PDF-")`, sizes 33KB–641KB, team names correctly attached
   to the right bytes (`AuthentiX`, `SmartConnect AI`, `Future Engineers`, `BCom
   2025-2029 Group 10`, `Group-1`).
3. `build_ingestion_fetcher()()` resolved the **same 5 submissions by their real
   `original_url`** (the exact call shape `evaluate_row` makes) — same byte
   counts, same submission_key in each result's `detail`, confirming the
   URL→key bridge works end to end against real, not synthetic, data.

**What this smoke test does *not* prove:** that a real Excel row from the actual
private workbook, run through `tf_eval`'s own `submission_key()`, produces a key
that matches one of these real `DownloadRecord`s. Proving that would require
reading the real, private student workbook — which this integration deliberately
avoided touching beyond what Project B's own prior, already-completed work
required. The *algorithm-level* equivalence (both engines compute the identical
digest from identical inputs) is proven instead, in
`test_correct_submission_key_is_resolved_from_the_row`, using a synthetic row with
the real schema. This is the honest boundary of what was verified versus assumed.

## Remaining issues

1. **No live Gemini evaluation has been run through this integration**, by
   design (no key available, none fabricated). The adapter's output shape
   (`FetchResult`) is exactly what `evaluate_row` already consumes and has 65
   passing tests exercising, so the remaining risk is narrow, but it is not
   zero until a real run happens.
2. **The MULTIPLE_URLS edge case** (documented in
   [INTEGRATION_ARCHITECTURE.md](INTEGRATION_ARCHITECTURE.md)) means a tiny
   number of rows (measured: 1 out of 1,058 in the real workbook) could resolve
   to `UNSUPPORTED` via this adapter even though the ingestion engine does have
   a record — because `tf_eval` takes `urls[0]` by position while
   `ingestion_agent` picked a different URL as "primary" for that one row. Safe
   failure (skipped with a clear note), not silently wrong, but worth a manual
   check before a full run.
3. **`ingestion_agent/.env` contains an absolute, machine-specific path.** If the
   original "converting agent" project ever moves, or this integration is run on
   a different machine, that file needs updating. This is documented inline in
   the file itself and in `INTEGRATION_ARCHITECTURE.md`'s storage-locations
   table.
4. **107 submissions have no ingestion-engine record at all** (the stated
   "access exceptions" from Stage 2/3). For those, `build_ingestion_fetcher`
   correctly returns `UNSUPPORTED` — they will be skipped exactly as an
   unreachable link is skipped today. No code change makes them evaluable; they
   need either a corrected submission link or Project B's own
   access-exception remediation, which is out of scope for this adapter.

## Recommended next steps

1. Get an authorized `GEMINI_API_KEY` and explicit approval for a **2–5
   submission** live smoke test (Phase 7D) before anything larger — the adapter
   plumbing is proven; the live model call through it is the one remaining
   untested hop.
2. Before a full run, resolve the "real workbook row → tf_eval submission_key →
   matches a real `DownloadRecord`" question directly (Remaining Issue #1) using
   the actual private workbook, under proper authorization — this closes the one
   verification gap this audit deliberately left open.
3. Decide, with the project owner, whether the 107 access-exception submissions
   should be retried, manually reviewed, or explicitly recorded as
   un-evaluable before any run that reports completion numbers.
4. Do not scale to 951 or 10,000 until step 1 succeeds at small scale and the
   project owner has reviewed this report.

## Update — first controlled 50-row run, Phase 1 only (this session)

Resolved Remaining Issue #1 above, directly: using the real
`APPROVED ASS.xlsx`, the first 50 workbook rows' `tf_eval`-computed
submission keys were checked against the real `downloads.db` — **45 of 50
match exactly, with zero identity mismatches**, closing the verification gap.
Full detail in [PRE_RUN_VALIDATION_REPORT.md](PRE_RUN_VALIDATION_REPORT.md).

The CLI wiring from Remaining Issue #4 (the prior report's open item) is now
built — see "Files modified" above.

**Phase 2 (the live Gemini smoke test) and Phase 3 (the 50-row run) did not
run.** No `GEMINI_API_KEY` is configured anywhere in this environment (shell
env, `evaluation_engine/.env`, and the original project's `.env` were all
checked - all blank/unset). Per this project's standing rule against
fabricating results or spending an unapproved API budget, execution stopped
here. Phases 2–5 require the project owner to supply an authorized key before
they can proceed - nothing beyond this point should be read as having run.
