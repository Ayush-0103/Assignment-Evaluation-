# Stage 3 Pilot Report — Download, Conversion & Validation

## Phase 1: inspection before coding

Read `README.md`, `docs/ARCHITECTURE.md`, `docs/OUTPUT_CONTRACT.md`,
`docs/STAGE_2_ACCESS_CHECK_REPORT.md`; inspected all of `src/ingestion_agent/`
(Stage 1 + Stage 2, read-only); inspected `data/state/access.db`'s real
schema directly (`access_checks(submission_key PK, source_row, original_url,
access_status, checked_at, last_run_id, record_json)` — `record_json` is the
authoritative source for `resolved_url`/`download_method`, not the top-level
columns) and `data/state/ingestion.db`'s schema. Queried the real eligible
pool directly rather than assuming: **951 eligible, all either
`drive_uc_export` (877), `docs_export_pdf` (50), or `slides_export_pdf`
(24)** — zero `sheets_export_xlsx`, `github_raw`, or `direct_http` exist in
this dataset's eligible pool.

**Environment inspected before choosing a conversion implementation**:
LibreOffice is **not installed** (checked PATH and both standard Windows
install locations); none of `PyMuPDF`/`Pillow`/`python-docx`/`python-pptx`/
`olefile`/`reportlab`/`fpdf` were present except `openpyxl`. `pymupdf` was
added as the one new dependency — it's explicitly required for validation
by the task, and it turns out to natively handle image-to-PDF and
text-to-PDF conversion too (verified empirically), so no second conversion
library was needed. DOCX/PPTX/XLSX/DOC/PPT/XLS conversion is implemented
against LibreOffice via subprocess, detected at runtime
(`find_libreoffice()`: `INGESTION_LIBREOFFICE_PATH` env var, then PATH, then
the two standard Windows install paths) — fully wired and tested with a
mocked subprocess, but **not exercised against real LibreOffice** since it
isn't installed here. To enable it: install LibreOffice from
https://www.libreoffice.org/download/ and either put `soffice` on PATH or
set `INGESTION_LIBREOFFICE_PATH`.

## Phase 2: architecture

New, independent modules under `src/ingestion_agent/` — no edit to any
Stage 1 or Stage 2 file, and no import from the existing evaluation engine:

- **`download/http_download.py`** — full-file download. Reuses Stage 2's
  `validate_url` (its SSRF guard) via plain import — re-implementing that
  safety check from scratch would risk silent divergence from the
  already-reviewed one — but has its own transport, since Stage 2's is
  hard-capped to an 8,192-byte prefix by design and can't download a whole
  file. Manual redirect-following (own SSRF re-check per hop), retry with
  exponential backoff limited to transient failures (connection errors,
  timeouts, 429/5xx), a 60MB safety bound that reports `FileTooLarge`
  rather than silently truncating.
- **`download/file_signatures.py`** — magic-byte detection only; never
  trusts a URL, extension, or Content-Type. Detects PDF, DOCX/PPTX/XLSX (by
  reading the zip's internal folder structure), legacy OLE compound files
  (.doc/.ppt/.xls share one signature — flagged as `ole_compound`, not
  disambiguated; would need `olefile`, not installed, not needed by this
  dataset), PNG/JPEG/GIF/BMP/WEBP, and heuristic HTML/TXT/unknown/empty.
- **`download/pdf_conversion.py`** — PDF passthrough (`NOT_NEEDED`), image
  and text conversion via PyMuPDF (verified: PNG/JPEG/GIF only — BMP/WEBP are
  recognised as images but explicitly reported `UNSUPPORTED_FORMAT` since
  they weren't empirically verified in this pilot, not silently assumed to
  work), Office formats via LibreOffice subprocess (works when installed,
  explicit `NO_CONVERTER_AVAILABLE` with install instructions when not —
  never silent).
- **`download/pdf_validation.py`** — the five mandated checks in order:
  non-zero size, `%PDF-` magic bytes, PyMuPDF can open it, ≥1 page, no
  parser exception. All five must pass for `VALID`.
- **`download_records.py`** — the `download.v1` output contract, joined to
  `ingestion.v1`/`access.v1` by `submission_key`. No binary PDF bytes in the
  JSON — every file reference is a path on disk.
- **`download_store.py`** — `downloads.db` (own file, parallel to Stage 1's
  `ingestion.db` and Stage 2's `access.db`), keyed by `submission_key`:
  duplicate-submission protection and resume-after-interruption, same
  pattern as Stage 2.
- **`download_settings.py`** — reuses Stage 1's `load_settings()` read-only
  (for `output_dir`/`state_dir`) without touching `settings.py`, then layers
  Stage-3-only config (`download_dir`, `libreoffice_path`,
  `max_download_bytes`) on top.
- **`download_pipeline.py`** — orchestration: joins Stage 1 identity with
  Stage 2's `access.db` by `submission_key`; **hard-refuses anything not
  already `ACCESSIBLE_PUBLIC`/`ACCESSIBLE_EXPORT_REQUIRED`**, both at
  batch-selection time and defensively inside the per-submission worker
  (never even a network call for a refused one); bounded concurrency
  (`ThreadPoolExecutor`, default 5); one submission's exception is caught
  and recorded, never aborts the batch.
- `cli.py` gained `download --ingestion-jsonl PATH [--batch-size N] [--force]`
  (purely additive — `run` and `access-check` untouched).

### A real bug found and fixed during this pilot

Stage 2's cached `resolved_url` for a Docs/Slides export is a **short-lived
signed link** (an embedded timestamp + token). Confirmed directly: the
pilot's first run downloaded that cached URL for the two Docs/Slides records
and got an HTML page back (not a PDF) — the signed link had expired between
Stage 2 running (hours earlier) and Stage 3 running now. Re-deriving the
*stable* `docs.google.com/.../export?format=...` endpoint fresh from the
file id in `original_url` (verified directly: the same file, re-requested
this way, returned a real PDF immediately) fixed it. Drive's `resolved_url`
does not have this problem (confirmed: all 18 Drive downloads in the pilot
succeeded using the cached URL as-is), so only `docs_export_pdf`/
`slides_export_pdf`/`sheets_export_xlsx` re-derive — implemented as
`download_pipeline._effective_download_url()`, covered by two new tests,
and the pilot was re-run after the fix to produce the corrected numbers
below. Full suite: **156/156 passing** (both before and after this fix).

## Phase 3: pilot results (run_id `572ec57dbfcc`, post-fix)

Selected 20 unique submissions proportionally from the 951 eligible records
by their real platform share (Drive 877/951, Docs 50/951, Slides 24/951 →
18/1/1) — all three required platforms represented. Verified 20 unique
`submission_key`s before execution (asserted in the pilot script, not just
assumed).

1. **Submissions selected**: 20
2. **Successful downloads**: 20/20
3. **Download failures**: 0
4. **Original file-type distribution**: `pdf` × 20 (see gap note below)
5. **PDFs already available (no conversion needed)**: 20/20
6. **Successful conversions**: 0 attempted (none needed)
7. **Conversion failures**: 0
8. **PDF validation results**: 20/20 `VALID` (non-zero size, `%PDF-` magic
   bytes, PyMuPDF opened cleanly, ≥1 page, no parser error)
9. **Page-count distribution**: `{2: 2, 3: 3, 4: 9, 5: 3, 6: 1, 7: 1, 8: 1}`
   (min 2, max 8, median 4)
10. **Storage consumed**: 7,819,605 bytes downloaded (≈7.5 MB); 15,655,161
    bytes on disk (≈14.9 MB) — roughly double, because every already-PDF
    submission is stored twice by design (`original.pdf` + `final.pdf`,
    kept as genuinely separate files per the "never overwrite the original"
    requirement, not a hard link). Worth noting for capacity planning before
    a full 951-record run: roughly 2× the true downloaded-bytes total.
11. **Execution time**: 5.9 seconds for 20 submissions (22 total HTTP
    requests — 20 downloads + 2 redirect hops for the Docs/Slides export
    endpoints)
12. **Retry statistics**: 0 retries needed; retry logic itself is covered by
    8 dedicated mocked tests (429/500/transient-exception × retry-then-
    succeed and give-up-after-max-retries)
13. **Test results**: **156/156 passing** (99 Stage 1+2 unchanged + 57 new
    Stage 3 tests), fully offline
14. **Identity integrity**: `stage1_92daadea96c0.jsonl` confirmed
    byte-identical before and after this run (field-level fingerprint, same
    method used in every Stage 2 batch); every `DownloadRecord`'s
    `student_id`/`student_name`/`team_name`/`ps_id`/`ps_name`/`source_row`
    matches its Stage 1 source exactly
15. **Output folder structure**:
    ```
    data/downloads/<submission_key>/
        original.pdf      # the exact bytes downloaded, never modified
        final.pdf          # the canonical validated PDF (here: identical
                           # bytes to original.pdf, since no conversion ran)
    data/output/stage3_572ec57dbfcc.jsonl         # 20 DownloadRecords
    data/output/stage3_572ec57dbfcc_summary.json
    data/state/downloads.db                        # skip-state, keyed by submission_key
    ```
    (An earlier, pre-fix pilot run's output, `stage3_97e31624cb2b.jsonl`,
    remains on disk for audit trail — same practice as Stage 2's superseded
    files — and is not authoritative; `572ec57dbfcc` is.)
16. **Unsupported formats / manual-review cases**: none encountered in this
    sample (every file was already a valid PDF). **Explicit gap, not
    pretended coverage**: this pilot did not exercise —
    - Image conversion (PNG/JPEG/GIF via PyMuPDF) — unit-tested only
    - Text conversion (TXT via PyMuPDF) — unit-tested only
    - Office format conversion (DOCX/PPTX/XLSX/DOC/PPT/XLS via LibreOffice)
      — unit-tested with a mocked subprocess only; LibreOffice itself isn't
      installed in this environment
    - `sheets_export_xlsx` re-derivation — the fix above was verified for
      `slides_export_pdf`; no Google Sheets submission exists anywhere in
      this 1,058-row dataset, so this path has no real data to test against
    - Any non-Drive/Docs/Slides platform (OneDrive, Canva, GitHub, link
      shorteners, Gemini Share) — **not a testing gap**: these have zero
      eligible (`ACCESSIBLE_PUBLIC`/`ACCESSIBLE_EXPORT_REQUIRED`) records at
      all per Stage 2's results, so Stage 3 correctly never attempts them;
      downloading for them was never in scope (Phase 2A only requires Drive
      direct + Docs/Slides export)

## Phase 4: test suite

57 new Stage 3 tests, all offline (mocked HTTP transport, mocked
`subprocess.run` for LibreOffice, real PyMuPDF calls for genuinely-valid
conversions since that's pure local computation with no network):

- `test_download_http.py` (10): successful download, redirect-following,
  404, 403, 429-then-succeed, persistent-500, transient-exception retry,
  SSRF block, truncation/`FileTooLarge`, too-many-redirects
- `test_file_signatures.py` (17): every supported signature, malformed zip,
  html/txt heuristics, empty, unknown, and the explicit "ignores claimed
  extension/content-type" case
- `test_pdf_validation.py` (6): valid single/multi-page, empty file, wrong
  magic bytes, corrupted-after-valid-header, truncated real PDF
- `test_pdf_conversion.py` (11): PDF passthrough, image success, text
  success, long-text pagination, invalid UTF-8 text failure, unverified
  image format (BMP) explicit-not-silent, unknown-type explicit-not-silent,
  LibreOffice absent/mocked-success/mocked-timeout/mocked-nonzero-exit
- `test_download_pipeline.py` (13): the export-URL fix (×2), eligibility
  filtering (never touches MANUAL_REVIEW_REQUIRED/LOGIN_REQUIRED/RESTRICTED,
  including a network-call-count assertion of zero), successful PDF
  passthrough end-to-end, image-gets-converted end-to-end, unsupported
  format end-to-end, empty-file end-to-end, corrupted-PDF-fails-validation
  end-to-end, download-failure-skips-conversion, **duplicate-submission
  protection and resume-after-interruption** (run twice, second run
  processes only the remainder, zero overlap), one-failure-doesn't-abort-
  the-batch, identity-fields-preserved

**Full Stage 1 + Stage 2 + Stage 3 suite: 156/156 passing.**

## Recommendations before a larger batch

1. The export-URL fix should be considered load-bearing for any batch that
   includes Docs/Slides/Sheets records — without it, those will silently
   degrade to HTML given enough delay between Stage 2 and Stage 3.
2. Install LibreOffice before a batch likely to include non-Drive uploads
   (the 877 Drive records' actual file types are unknown until downloaded —
   this pilot's 18 Drive samples all happened to already be PDF, but that is
   this sample, not a guarantee about the other 859).
3. Plan storage for roughly 2× the true downloaded-bytes total, per the
   original+final duplication above.
4. Consider whether `ole_compound` (legacy .doc/.ppt/.xls) disambiguation via
   `olefile` is worth adding if any real file lands in that bucket.

Stopping here as instructed. 20 of 951 eligible submissions processed; 931
remain, pending review and explicit approval for a larger batch.

## Addendum: Stage 3B — 30-record validation batch (run_id `ccf642794c07`)

**Objective**: determine whether non-PDF formats actually exist in this
dataset, and exercise the conversion pipeline (including LibreOffice) against
real files if they do. Pre-execution: confirmed 20 previously-processed
`submission_key`s directly against `downloads.db` (not assumed); confirmed
931 remaining eligible directly from `access.db` minus those 20; full suite
156/156 passing before starting.

**Selection**: 30 NEW submissions, deliberately biased toward Drive (28
Drive, 1 Docs, 1 Slides) rather than proportional, because Docs/Slides
exports always produce PDF by construction (Google's own export endpoint) —
Drive is the only pool where a genuinely non-PDF upload could exist, and the
objective was specifically to find one. Verified 30 unique keys with zero
overlap against the 20 already processed (asserted in the script, not
assumed) before running.

**Result: all 30 were already valid PDFs. Zero non-PDF formats found in
this batch.** Combined with the pilot (20/20 PDF), **50 of 951 eligible
submissions sampled so far are 50/50 PDF** — strong evidence (not proof)
that this dataset's submitters consistently uploaded PDFs as instructed,
even via direct Drive links. LibreOffice was not exercised against a real
file this batch either, because no Office document appeared to convert.

**LibreOffice dependency — resolved proactively, not yet exercised**: since
the objective explicitly asked to resolve this dependency if needed, and
whether it would be needed wasn't knowable before downloading, a real
install was started via `winget install TheDocumentFoundation.LibreOffice`
*before* running the batch (in the background, so it wouldn't block). It
was still downloading the installer when this batch finished and found no
Office documents to convert — `find_libreoffice()` still returns `None` as
of this writing. The install was left running rather than cancelled, since
it's explicitly wanted for whenever an Office document does appear; its
completion will be confirmed before (or during) any future batch that
needs it, rather than assumed.

1. **Successful downloads**: 30/30
2. **Actual file-type distribution**: `pdf` × 30
3. **PDFs already available**: 30/30
4. **Non-PDF files found**: 0
5. **Successful conversions by format**: none attempted (none needed)
6. **Conversion failures**: 0
7. **PDF validation results**: 30/30 `VALID`
8. **Storage consumed**: 9,940,292 bytes downloaded this batch (≈9.5MB);
   19,880,584 bytes added to disk (≈19MB, the same ~2× original+final
   duplication as the pilot); 35,535,745 bytes total across all 50
   submissions processed so far
9. **Execution time**: 11.48 seconds for 30 submissions (32 HTTP requests —
   30 downloads + 2 redirect hops for the Docs/Slides export endpoints)
10. **Full test-suite results**: 156/156 passing (unchanged — no code fix
    was needed this batch, unlike the pilot)
11. **Identity-integrity verification**: `stage1_92daadea96c0.jsonl`
    confirmed byte-identical before and after this run (same field-level
    fingerprint method as every prior batch)
12. **Output locations**: `data/output/stage3_ccf642794c07.jsonl` (30
    records) + `..._summary.json`; files under
    `data/downloads/<submission_key>/{original.pdf, final.pdf}` for each of
    the 30; state in `data/state/downloads.db` (now 50 total processed,
    confirmed zero duplicates by the pre-run overlap check)

50 of 951 eligible submissions processed; 901 remain. Stopping here as
instructed.

## Addendum: Stage 3C — 100-record batch, LibreOffice now installed

**Pre-execution**: confirmed 50 already-processed `submission_key`s directly
against `downloads.db`; confirmed 901 remaining eligible directly from
`access.db` minus those 50; full suite 156/156 passing.

**LibreOffice installation**: completed via `winget install
TheDocumentFoundation.LibreOffice --silent` (started during Stage 3B,
finished before this batch) — confirmed present at
`C:\Program Files\LibreOffice\program\soffice.exe`.

**LibreOffice smoke test** (`scripts/libreoffice_smoke_test.py`, a
synthetic, minimal, valid DOCX built in-memory — not a real submission):
first attempt failed (`services.rdb: no such file` — the winget install was
still mid-copy at that exact moment); re-ran moments later once the install
genuinely finished and it **passed**: the synthetic DOCX converted to a
1-page, 21,001-byte PDF, which then passed every validation check (magic
bytes, PyMuPDF parse, ≥1 page, non-zero size). LibreOffice's real,
end-to-end conversion path is now confirmed working — this is the first
real (non-mocked) confirmation since Stage 3's original pilot report flagged
it as untested.

**Selection**: 100 NEW submissions, proportional to the remaining pool's
real platform split (831 Drive / 48 Docs / 22 Slides out of 901 → 92/5/3).
Verified 100 unique keys with zero overlap against the 50 already processed
before running.

**Result: all 100 were already valid PDFs.** Combined with the pilot and
Stage 3B, **150 of 951 eligible submissions sampled so far (15.8%) are
150/150 PDF, zero non-PDF, zero LibreOffice conversions needed against a
real file.** The evidence continues to point the same direction: this
dataset's submitters consistently uploaded PDFs, including on direct Drive
links where any format was possible.

### Report

1. **Download success/failure**: 100/100 success, 0 failures
2. **File-type distribution**: `pdf` × 100
3. **PDF validation results**: 100/100 `VALID`
4. **Conversion results by format**: none needed (100/100 `NOT_NEEDED`); no
   real Office/image/text file was available this batch either to exercise
   the now-working LibreOffice path or the PyMuPDF image/text paths against
   real data — still unit-tested only, now with the smoke test as additional
   real-but-synthetic confirmation for LibreOffice specifically
5. **LibreOffice smoke-test result**: **PASSED** (see above)
6. **Storage consumed**: 50,491,989 bytes downloaded this batch (≈48MB);
   136,519,723 bytes total on disk across all 150 submissions processed so
   far (≈130MB; the consistent ~2× original+final duplication pattern holds)
7. **Execution time**: 34.83 seconds for 100 submissions (108 HTTP requests
   — 100 downloads + 8 redirect hops for the Docs/Slides export endpoints)
8. **Test-suite results**: 156/156 passing (unchanged — no code fix needed
   this batch)
9. **Identity-integrity verification**: `stage1_92daadea96c0.jsonl`
   confirmed byte-identical before and after this run
10. **Raw PDF bytes retrievable by `submission_key`**: confirmed for all
    100/100 - the script actually read `final_pdf_path` back off disk for
    every successful record and verified real `%PDF-` bytes, non-zero
    length (not just that the path field was set). Zero retrieval failures.
11. **Output locations**: `data/output/stage3_6f9d8cfd117a.jsonl` (100
    records) + `..._summary.json`; files under
    `data/downloads/<submission_key>/{original.pdf, final.pdf}` for each of
    the 100; state in `data/state/downloads.db` (now 150 total processed,
    zero duplicates, confirmed by the pre-run overlap check)

150 of 951 eligible submissions processed; 801 remain. Stopping here as
instructed — no evaluation, no Gemini call, no evaluation-engine
modification, no tracker modification, no push to GitHub occurred anywhere
in this batch.

## Addendum: Stage 3D — 300-record batch + the retrieval interface

**Pre-execution**: confirmed 150 already-processed `submission_key`s
directly against `downloads.db`; confirmed 801 remaining eligible directly
from `access.db` minus those 150; confirmed LibreOffice operational via the
*functional* smoke test (`scripts/libreoffice_smoke_test.py`) rather than
`soffice --version`, which prints nothing useful in this non-interactive
shell and is not a reliable signal either way; full suite 156/156 passing
before starting.

**Selection**: 300 NEW submissions, proportional to the remaining pool's
real platform split (739 Drive / 43 Docs / 19 Slides out of 801 → 277/16/7).
Verified 300 unique keys with zero overlap against the 150 already
processed before running. 8 of the 15 known PS-ID-collision rows (10, 39,
194, 435, 475, 535, 548, 854) fell into this batch - processed like any
other row, identities untouched, collision still visible to anyone joining
on `ps_id`.

**Result: all 300 were already valid PDFs.** Combined total: **450 of 951
eligible submissions processed so far (47.3%), 450/450 PDF, zero non-PDF
found, zero conversions needed against real data.** The dataset continues
to look like a PDF-only submission set at every scale sampled.

1. **Download success/failure**: 300/300 success, 0 failures
2. **File-type distribution**: `pdf` × 300
3. **Conversion results**: none needed (300/300 `NOT_NEEDED`)
4. **PDF validation results**: 300/300 `VALID`
5. **Storage**: 177,474,972 bytes downloaded this batch (≈169MB);
   491,469,667 bytes total on disk across all 450 submissions processed so
   far (≈469MB)
6. **Execution time**: 96.6 seconds for 300 submissions (323 HTTP requests)
7. **Retry statistics**: 0 retries needed this batch (retry logic itself
   remains covered by 8 dedicated mocked tests)
8. **Test-suite results**: 163/163 passing (156 unchanged + 7 new for the
   retrieval interface below)
9. **Identity-integrity verification**: `stage1_92daadea96c0.jsonl`
   confirmed byte-identical before and after
10. **Byte-retrieval verification**: confirmed for all 300/300 - each
    `final_pdf_path` was actually read back and verified as real, non-empty
    `%PDF-` bytes

### The retrieval interface (architectural point raised with this batch)

Added `pdf_retrieval.py`: `get_pdf_bytes(submission_key) -> bytes` is now a
real, working function - exactly the seam described. It knows nothing about
Drive/Docs/LibreOffice/conversion internals; it reads `downloads.db`'s
authoritative state and either returns the validated PDF's bytes or raises
`PdfNotAvailable` with a specific reason (never processed / never validated
/ file missing from disk - distinguished explicitly, never a silent empty
read). `get_pdf_record()` (full metadata: page count, team/student/PS
identifiers, statuses) and `is_pdf_available()` (a non-raising check) are
also provided for a caller doing its own batch planning.

Verified two ways: 6 unit tests against synthetic fixtures, plus a 7th that
calls `get_pdf_bytes()` against this session's *real* `downloads.db` and
confirms real `%PDF-` bytes come back for an actual processed submission -
not just a mocked path.

This is the function a future evaluation-engine adapter would call; it does
not call Gemini or evaluate anything itself, and has no dependency on the
existing evaluation engine.

### Output locations

`data/output/stage3_61773ff48760.jsonl` (300 records) + `..._summary.json`;
files under `data/downloads/<submission_key>/{original.pdf, final.pdf}` for
each of the 300; state in `data/state/downloads.db` (now 450 total
processed, zero duplicates, confirmed by the pre-run overlap check);
`src/ingestion_agent/pdf_retrieval.py` for the new retrieval interface.

450 of 951 eligible submissions processed; 501 remain. Stopping here as
instructed.

## Addendum: Stage 3E — 300-record batch (backfilled report)

This batch actually executed in full before the final large-scale run below
was authorized, but its report was never delivered before the next
instruction arrived — backfilled here for the record, since its finding
(the dataset's first non-PDF file) materially affects everything after it.

**Selection**: 300 NEW submissions, proportional to the then-remaining pool
(462 Drive / 27 Docs / 12 Slides out of 501 → 277/16/7). Verified 300 unique
keys, zero overlap with the 450 already processed.

**Result**: 299/300 were already PDF. **Row 358 — the dataset's first
non-PDF file** — was a PPTX (`ARKA PPT..pdf` as named by the student despite
being a real `.pptx`, 4.5MB; student Sanjeev Das, team PHOENIX, PS "Digital
Payment Scams"). Detected correctly from bytes (ignoring the misleading
`.pdf`-claiming filename entirely). Converted via LibreOffice
(`libreoffice_headless`) to a 10-page, 2.56MB PDF in ~8 seconds, which then
passed every validation check. **This is the first real, non-synthetic
confirmation that the whole download→detect→convert→validate pipeline works
end-to-end on an actual non-PDF student submission**, not just the
synthetic smoke test or mocked unit tests.

Download/validation: 300/300 success, 300/300 `VALID`. Conversion: 299
`NOT_NEEDED` + 1 `SUCCESS`. Storage: 192,168,991 bytes downloaded this
batch; 876,388,100 bytes total on disk across 750 submissions at that point.
Execution time: 108.19s, 323 HTTP requests, 0 retries. `get_pdf_bytes()`
verified for all 300/300. Identity confirmed unchanged. Output:
`data/output/stage3_0dba0e95daf5.jsonl` (300 records) + `..._summary.json`.

750 of 951 eligible processed at this point; 201 remained (not the 501
assumed in the next instruction - see the reconciliation immediately below).

## Addendum: Stage 3 FINAL EXECUTION — all remaining eligible submissions complete

### Pre-execution count reconciliation (reported before processing, per instruction)

The authorizing instruction expected 450 processed / 501 remaining. Direct
audit of `data/state/downloads.db` (the authoritative source, not assumption)
found **750 already processed** (the 450 from the pilot/3B/3C/3D, *plus*
the 300 from Stage 3E above, whose report had not yet been delivered) —
leaving **201 true remaining**, not 501. Root cause: Stage 3E had already
executed and persisted its results in a prior turn before this authorization
was written. No records were duplicated, invented, or silently dropped;
`downloads.db`'s per-`submission_key` primary key structurally guarantees
no duplicate row. The authoritative figure (201) was used for this final
run, per instruction, rather than the stale assumption (501).

### Full pre-execution audit

1-4. Re-read `README.md`, `docs/ARCHITECTURE.md`, `docs/OUTPUT_CONTRACT.md`,
   this report.
5. Stage 1 dataset: **1,058** records, 1,058 distinct `submission_key`s - confirmed.
6. `access.db`: 1,058 rows, **951 eligible** (`ACCESSIBLE_PUBLIC`/
   `ACCESSIBLE_EXPORT_REQUIRED`) - confirmed.
7. `downloads.db`: **750** rows, 750 distinct keys, zero duplicates - confirmed
   (see reconciliation above for why this wasn't 450).
8. Reviewed all five prior Stage 3 run_ids in `downloads.db`
   (`572ec57dbfcc` 20, `ccf642794c07` 30, `6f9d8cfd117a` 100,
   `61773ff48760` 300, `0dba0e95daf5` 300 = 750).

Also confirmed: full test suite 163/163 passing; LibreOffice operational
(functional smoke test, not `--version`); row 964's `MULTIPLE_URLS_IN_LINK_CELL`
flag still present and untouched in Stage 1 output; `APPROVED ASS.xlsx`
MD5 unchanged (`6c98b43e961bbb3bb1e015bb1f57869e` - identical to every prior
check this project).

### Execution (run_id `9b1ced7eb95b`)

Selected **all 201** true-remaining eligible submissions in one call (no
artificial 100/200/300 chunking - `run_stage3()`'s own `ThreadPoolExecutor`
bounded concurrency, 6 workers, handled internal batching). Verified 201
unique keys with zero overlap against the 750 already processed, by direct
set intersection, before running.

**Result: all 201 were already valid PDFs.**

### Report

1. **Total eligible submissions**: 951
2. **Previously processed**: 750 (reconciled above)
3. **Newly processed this run**: 201
4. **Total successfully processed**: **951** (750 + 201)
5. **Remaining eligible**: **0**
6. **Actual file-type distribution (this run)**: `pdf` × 201
7. **Download success/failure**: 201/201 success, 0 failures
8. **PDF conversion counts by format**: none needed this run (0 conversions)
9. **PDF validation results**: 201/201 `VALID`
10. **Byte-retrieval verification**: 201/201 verified via `get_pdf_bytes()` -
    actual bytes read back, `%PDF-` confirmed, non-empty, and
    `get_pdf_record().submission_key` cross-checked to match the key
    requested (not merely a path-exists check)
11. **Failed / unsupported submissions**: 0
12. **Manual-review cases**: 0 (eligibility already excludes anything
    `MANUAL_REVIEW_REQUIRED`/`LOGIN_REQUIRED`/`RESTRICTED` at the Stage 2
    layer - e.g. row 541, part of the `343c` collision group, remains
    correctly excluded as `LOGIN_REQUIRED` and was never attempted)
13. **Retry statistics**: 0 retries needed this run
14. **Storage consumed**: 121,293,298 bytes downloaded this run (≈116MB)
15. **Execution time**: 73.57 seconds, 217 HTTP requests
16. **Test-suite results**: 163/163 passing, unchanged
17. **Identity-integrity verification**: `stage1_92daadea96c0.jsonl`
    confirmed byte-identical before and after
18. **Output locations**: `data/output/stage3_9b1ced7eb95b.jsonl` (201
    records) + `..._summary.json`; files under
    `data/downloads/<submission_key>/` for each of the 201; state in
    `data/state/downloads.db` (951 total, zero duplicates)

### Final cumulative totals — all 951 eligible submissions (project complete)

Computed from `downloads.db`'s authoritative per-`submission_key` state
(951 rows, 951 distinct keys):

- **download_status**: 951 `SUCCESS`, 0 `FAILED` — **100%**
- **conversion_status**: 950 `NOT_NEEDED`, 1 `SUCCESS` — the single PPTX
  found anywhere in the dataset (row 358, Stage 3E), converted and validated
- **validation_status**: 951 `VALID` — **100%**
- **file_type distribution**: `pdf` × 950, `pptx` × 1
- **Total bytes downloaded** (sum of `file_size_bytes`): 559,189,147 (≈533MB)
- **Total disk storage** (`data/downloads/`, original + converted + final
  files for all 951): **1.1GB**
- **Byte-retrieval verification, full population**: ran `get_pdf_bytes()` +
  `get_pdf_record()` against **all 951** processed keys (not just this
  run's 201) - **951/951 verified**, 0 failures
- **Identity/anomaly integrity**: all 15 known PS-ID-collision rows checked
  by `source_row` - 14 processed and `VALID` (10, 39, 102, 194, 246, 435,
  475, 535, 547, 548, 854, 856, 979, 1053), 1 (row 541, group `343c`)
  correctly excluded as `LOGIN_REQUIRED` at the Stage 2 layer, never
  attempted, still fully visible with its real status. Row 964's multi-URL
  anomaly: processed, checked only its Stage-1-chosen primary URL, `VALID`,
  flag untouched. No submission was ever merged on name/PS-ID similarity.
- **`APPROVED ASS.xlsx`**: unchanged (MD5 `6c98b43e961bbb3bb1e015bb1f57869e`)
- **Full test suite**: 163/163 passing throughout every batch of this project

**Stage 3 is complete.** Every one of the 951 eligible submissions has a
validated PDF retrievable via `get_pdf_bytes(submission_key)`. No
evaluation, no Gemini call, no evaluation-engine modification, no Stage 1/2
source-logic change, no tracker modification, and no push to GitHub
occurred anywhere in this project. Awaiting review before any
evaluation-engine integration work begins.
