# Integration Architecture

## The problem this adapter solves

`tf_eval.evaluation.pipeline.evaluate_row` (Project A) calls its injectable
`fetcher` as `fetcher(urls[0]) -> FetchResult` — **a URL string, nothing else.**
`ingestion_agent.pdf_retrieval.get_pdf_bytes` (Project B) only accepts a
`submission_key` — it has no concept of a URL at all. A naive adapter cannot just
swap one callable for the other; something has to bridge URL → submission_key
first.

**The bridge exists for free, in Project B's own data.** Every `DownloadRecord`
Project B writes stores `original_url` — the exact submitted-link-cell URL it
ingested. Both projects extract that URL with a byte-for-byte identical regex
(`access/links.py:extract_urls` in Project A, `links.py:extract_urls` in Project
B — diffed directly, this session, confirmed identical including the
multi-URL-concatenation handling). So `original_url -> submission_key`, read once
from Project B's own `downloads.db`, is enough to answer every call
`evaluate_row` will ever make — **with zero modification to `tf_eval`.**

```
             Assignment Metadata (real Excel workbook, read by tf_eval only)
                     |
                     v
          evaluate_row(row, ..., fetcher=<adapter>)       [tf_eval, UNMODIFIED]
                     |
                     v                 urls[0]  (a URL string, not a key)
          integration.ingestion_fetcher.fetch_via_ingestion(url)
                     |
                     v
          url_index[url]  ->  submission_key              (built once from downloads.db's own original_url field)
                     |
                     v
          ingestion_agent.pdf_retrieval.get_pdf_bytes(submission_key)   [ingestion_agent, UNMODIFIED]
                     |
                     v
          validated PDF bytes  (or PdfNotAvailable)
                     |
                     v
          FetchResult(status="ok", content_type="application/pdf", data=pdf_bytes, detail=...)
                     |
                     v
          evaluate_row continues exactly as it always has:
          sniff_kind -> gate on "pdf" -> build_task -> evaluate_pdf (Gemini) -> QC -> cache -> Excel report
```

## Integration principles (all verified, not assumed)

1. **The ingestion engine remains separate and self-contained.** `integration/`
   imports `ingestion_agent` and `tf_eval`; neither of those imports
   `integration` or each other. Confirmed: `grep` of both `src/` trees for
   `integration` and for each other's package name returns zero hits outside
   this new `integration/` package.
2. **The evaluation engine remains authoritative for evaluation.** The adapter
   never imports `google.genai`, never constructs a prompt, never reads a
   rubric, never computes a rating or decision. It does exactly one thing:
   produce a `FetchResult`.
3. **Raw PDF bytes reach the evaluation pipeline unchanged.** `fetch_by_submission_key`
   returns `get_pdf_bytes()`'s output verbatim as `FetchResult.data`; nothing
   transforms, re-encodes, or truncates it.
4. **MIME type is always `application/pdf`** — hard-coded in the adapter (Project
   B's retrieval interface doesn't carry a MIME type itself, but every record it
   serves has already passed Project B's own PDF-magic-byte validation, so this
   is a true statement, not an assumption).
5. **Prompts, rubrics, scoring logic, and output formats are byte-for-byte
   unchanged.** Confirmed by the regression test results in
   [INTEGRATION_REPORT.md](INTEGRATION_REPORT.md) — `tf_eval`'s own 66-test suite
   passes identically (65 passed, 1 skipped) after this integration exists
   alongside it, because no file under `evaluation_engine/src/` was edited.
6. **The ingestion engine never calls Gemini, selects rubrics, awards marks,
   or touches evaluation results.** Confirmed: `ingestion_agent`'s dependencies
   (`openpyxl`, `pydantic`, `python-dotenv`, `pymupdf`) contain no AI SDK; `grep`
   for `genai`/`gemini` (case-insensitive, excluding the `gemini_share_adapter`'s
   name, which refers to Google's Gemini *file-sharing* product, not the AI
   model) across `ingestion_agent/src/` returns no model-calling code.

## The adapter (`integration/`)

### `integration_config.py`

Resolves where the ingestion engine's **authoritative** `downloads.db` actually
lives — by delegating to `ingestion_agent.download_settings.load_download_settings()`,
which reads `INGESTION_STATE_DIR` from `ingestion_agent/.env`. This module
invents no second configuration scheme. `resolve_state_dir()` raises
`FileNotFoundError` immediately, with an actionable message, if `downloads.db`
isn't where configured — fail loudly at startup, not silently on row 1 of a
multi-thousand-row batch.

### `ingestion_fetcher.py`

- `fetch_by_submission_key(submission_key, *, state_dir=None) -> FetchResult` —
  the core primitive. Calls `get_pdf_bytes`; maps `PdfNotAvailable` →
  `FetchResult(NOT_FOUND, detail=...)`; maps any other exception (a corrupt
  database, an unreadable file, an unexpected record shape) →
  `FetchResult(ERROR, detail=...)`. **Never raises** — every failure mode becomes
  a `FetchResult`, matching `fetch_public`'s own contract exactly, so a bad
  lookup degrades to the pipeline's existing SKIPPED/FAILED handling instead of
  crashing a batch.
- `build_ingestion_fetcher(state_dir=None) -> Callable[[str], FetchResult]` — the
  thing actually passed as `evaluate_row(..., fetcher=...)`. Builds the
  `original_url -> submission_key` index once (a single `SELECT * FROM
  downloads`, not one query per row), then returns a closure that looks up the
  key and delegates to `fetch_by_submission_key`. A URL with no matching record
  → `FetchResult(UNSUPPORTED, detail="no ingestion engine record for this URL")`
  — the same status `fetch_public` already uses for "I don't know this host," so
  downstream code (anomaly counts, the evaluation report's note column) needs no
  new case to handle.

### Error handling matrix (all five required cases, each a distinct test)

| Case | FetchResult.status | Verified by |
|---|---|---|
| Missing submission key | `not_found` | `test_fetch_by_submission_key_missing_key_returns_not_found` |
| Missing/invalid PDF record (bad `validation_status`) | `not_found` | `test_fetch_by_submission_key_invalid_pdf_returns_not_found` |
| Recorded file missing from disk | `not_found` | `test_fetch_by_submission_key_missing_file_on_disk_returns_not_found` |
| Database unavailable / unexpected error | `error` (never an uncaught exception) | `test_fetch_by_submission_key_unexpected_error_returns_error_not_exception` |
| URL the ingestion engine never saw | `unsupported` | `test_built_fetcher_unknown_url_is_unsupported_not_a_crash` |

No path returns empty bytes with a fake `"ok"` status. No path lets an exception
escape to the caller.

## Known limitation (pre-existing, not introduced by this adapter)

`tf_eval` always fetches `urls[0]` (the first URL in a cell, by position).
`ingestion_agent`'s Stage 1 picks a "primary" URL by **platform priority** when a
cell has multiple URLs of different types — for ties, it also falls back to
position, so the common case agrees. The two can disagree only for a submitted-link
cell containing two *different-platform* URLs (e.g. a Drive link and a GitHub
link in the same cell) — `tf_eval`'s own `checks.py` already flags this as the
pre-existing `MULTIPLE_URLS` warning, confirmed exceedingly rare in the real data
(`ingestion_agent/docs/ARCHITECTURE.md`'s own Stage 1 run against the real
1,058-row workbook recorded exactly **1** `MULTIPLE_URLS_IN_LINK_CELL`). When it
does occur and the two engines disagree, the adapter's behavior is safe, not
silently wrong: the mismatched URL simply isn't in the index, so the row returns
`UNSUPPORTED` and is skipped with a clear note — the existing, already-tested
failure mode for an unrecognized link — never a wrong PDF for a right-looking URL.

## Fallback composition (documented, not wired by default)

The brief asked this integration to *connect* the two systems, not to change
Project A's default fetch behavior. If a future run wants "try the ingestion
engine first, fall back to a live Drive/Docs fetch for anything it doesn't have
yet," that is a two-line composition the adapter already supports without
modification:

```python
from tf_eval.access.drive import fetch_public, UNSUPPORTED
from integration.ingestion_fetcher import build_ingestion_fetcher

def fetch_with_fallback(url: str):
    primary = build_ingestion_fetcher()(url)
    return fetch_public(url) if primary.status == UNSUPPORTED else primary
```

This is not enabled in `evaluate_row`'s default call path by this integration;
it's documented here because the brief explicitly asked whether the ingestion
engine replaces or supplements the old fetcher. **Answer: it supplements it.**
`fetch_public` is untouched and still callable on its own; nothing was removed.

## Database and storage locations

| What | Where | Owner |
|---|---|---|
| Ingestion engine's authoritative state (`downloads.db`, `access.db`, `ingestion.db`) | `C:\Users\dell\OneDrive\Desktop\converting agent\data\state` (original location; referenced via `ingestion_agent/.env`'s `INGESTION_STATE_DIR`, never copied) | ingestion_agent |
| Downloaded/converted PDFs (1.1GB) | `C:\Users\dell\OneDrive\Desktop\converting agent\data\downloads` (original location; referenced via `INGESTION_DOWNLOAD_DIR`; also hard-referenced per-record via each `DownloadRecord.final_pdf_path`, which is already absolute) | ingestion_agent |
| Evaluation per-submission cache (JSON) | `evaluation_engine/data/output` (default; created on first real run) | tf_eval |
| Evaluation per-run Excel report | `evaluation_engine/data/output/evaluations/run_<timestamp>.xlsx` | tf_eval |
| Real input workbook (`APPROVED ASS.xlsx`, `Techno India - Mentor Dashboard.xlsx`) | Neither copy exists in this workspace — private student data, not needed for the retrieval-only integration | — |

There is exactly one `downloads.db` in existence. This workspace never creates a
second one.
