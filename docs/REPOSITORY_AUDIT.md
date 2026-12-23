# Repository Audit — TF_Ai-evaluation (Project A) and ingestion_agent (Project B)

Both audits below were produced by reading and executing the actual source code in
this workspace, not by trusting either project's README or slide decks. Project A
was independently re-verified against a companion audit performed the previous day
in a separate clone (`pdf/TF_Ai-evaluation`, branch `audit-investigation`) at the
same commit; every claim about Project A below was re-checked against the fresh
clone used in this integration, not copied blind.

## Part 1 — Project A: TF_Ai-evaluation (the evaluation engine)

**Cloned from:** `https://github.com/HarshadChaudhari49/TF_Ai-evaluation.git`
**Commit:** `1fca59d837871200d24518bf8c9ff0741dd355d2` ("first commit"), branch `main`
**Clone location (this workspace):** `evaluation_engine/`
**Working tree status at clone time:** clean, no uncommitted changes
**Remote:** `origin -> https://github.com/HarshadChaudhari49/TF_Ai-evaluation.git` (fetch+push) — never pushed to, never modified

### 1.1 What this repository actually is

The README states, accurately: **"Status: scaffold only."** This is a ~1,400-line
Python package (`src/tf_eval/`) that: reads the mentor-dashboard Excel export,
validates it, fetches a submitted **Google Drive/Docs link only**, and — only if
that link resolves to a **PDF file** — sends the PDF directly to Gemini for
evaluation against one of three JSON rubrics, with a quote-verification QC pass
and an Excel report writer. GitHub/Canva/Office-doc support, PDF/image conversion
for non-PDF inputs, a database, a Django review app, duplicate detection, and a
second-opinion model pass are all named in the README/architecture deck but **not
implemented** (several are a one-line docstring placeholder and nothing else).

### 1.2 Folder structure

```
evaluation_engine/
├── .env.example          # GEMINI_API_KEY (blank), model names, INPUT_WORKBOOK path
├── pyproject.toml        # deps: pandas, openpyxl, pydantic>=2, python-dotenv (+optional google-genai, pymupdf, pytest)
├── README.md             # correctly says "scaffold only"
├── config/
│   ├── prompts/          # evaluation_system_v1/v2/v3.md — only v3 is loaded by code
│   └── rubrics/          # assignment_1/2/3.json — rubrics 4,5,6 do not exist
├── data/                 # input/temp/evidence/output/logs — all empty, git-ignored
├── docs/                 # DECISIONS.md, proof_stats.json, architecture deck
├── scripts/              # 3 standalone helpers (probe_links, verify_evidence, compare_models) - not part of the installable package, need the real private workbook and/or a live API key
├── src/tf_eval/          # the package — see module table below
└── tests/                # 11 files, 66 tests collected
```

### 1.3 Entry points and execution flow

- **Entry point:** `src/tf_eval/__main__.py` → `main()` in `cli.py:114`. Invoked as
  `python -m tf_eval <anomalies|evaluate> ...`.
- **Main function:** `cli.py:57 cmd_evaluate` — loads `.env`, resolves the model,
  reads the workbook, picks rows, runs `evaluate_row` (`evaluation/pipeline.py:79`)
  per row on a `ThreadPoolExecutor` (`--workers`, default 3).
- There is no scheduler, daemon, queue consumer, or web server. Every run is a
  one-shot CLI invocation over an in-memory list of rows.

**Traced execution flow, end to end** (function/file:line references):

1. **Excel ingestion** — `read_source_table` (`importing/excel_reader.py:53`): streaming
   `openpyxl` read, header located by scanning for the literal string `"Student
   Name"`; the 19-column header must match `columns.py`'s tuple **exactly** or
   `HeaderMismatch` is raised. Every cell read as text, specifically to protect
   4-hex-digit IDs like `0674` from Excel's numeric auto-coercion.
2. **Student/team identity** — `identity/team.py` (`team_key`), `identity/submission_key.py`
   (`submission_key`): a stable digest of normalized `(team_name, ps_id, ps_name,
   student_id, assignment_number)`, SHA-1, first 16 hex chars. The Excel row number
   is deliberately **not** part of it (rows reorder between exports).
3. **Assignment/problem-statement mapping** — `identity/assignments.py:assignment_number`
   parses `"Submission N: ..."` / `"Session N: ..."` → N; the un-numbered intro
   name → 1; anything else → `None` (row is then skipped, no rubric to apply).
4. **Rubric selection** — `knowledge/rubric.py:load_rubric(n)` — only assignments
   1–3 have rubric JSON files; 4–6 raise `RubricNotSupplied` by design.
5. **Prompt construction** — `evaluation/prompt_builder.py:build_task` renders the
   rubric's questions, the problem statement, team name, and a deterministic
   feedback-style instruction into one task string; `load_system_prompt` reads
   `config/prompts/evaluation_system_v3.md` once per CLI run.
6. **Submission fetch** — `access/links.py:extract_urls` pulls the URL(s) out of the
   `Submitted Github Link` cell (mislabelled by the platform — it holds the real
   work link); **only `urls[0]` is ever fetched**, even when `MULTIPLE_URLS` is
   flagged. `access/drive.py:fetch_public` is the injectable `fetcher` — it
   recognizes **Google Drive file/folder and Google Docs/Slides/Sheets links
   only**; every other host (GitHub, Canva, OneDrive, a direct PDF URL, any
   generic website) is classified `UNSUPPORTED` with **zero HTTP requests
   attempted**.
7. **PDF validation** — `access/drive.py:sniff_kind` identifies the file from magic
   bytes (`%PDF`, zip-based Office formats, PNG/JPEG, old OLE format). The
   pipeline hard-rejects anything that isn't `"pdf"`:
   `pipeline.py:121-123`, `f"file is {kind}, not a PDF (only PDFs are supported so far)"`.
8. **PDF bytes to Gemini** — `evaluation/gemini.py:evaluate_pdf` sends the raw,
   unmodified PDF bytes as `types.Part.from_bytes(data=pdf, mime_type="application/pdf")`
   (PDFs ≤15MB) or via the Gemini Files API (larger ones, with explicit cleanup in
   a `finally` block). No extraction, no chunking, no page-image generation
   anywhere in this codebase — `src/tf_eval/extraction/__init__.py` is a single
   docstring line with zero code, despite being named as a pipeline stage.
9. **Marks generation** — the Gemini response is validated against a Pydantic
   schema (`evaluation/schema.py:EvaluationResult`), cross-checked against the
   rubric's actual question IDs (`check_against_rubric`), and a deterministic
   ACCEPT/REVIEW suggestion is derived (`evaluation/decision.py:suggest_decision`).
10. **Evidence/feedback** — `qc/evidence_check.py:check_quotes` verifies every
    quoted "evidence" string (≥12 chars) actually appears in the PDF's extracted
    text (via `pymupdf`'s `pdf_text`, text-only — "Images are not read"). Below
    500 extracted characters, the row is flagged `UNVERIFIED` rather than checked.
11. **Result storage** — two places, no database: a per-submission JSON cache
    (`_cache_path`, keyed by the submission-key digest — this is what makes a
    rerun skip already-evaluated rows) and a per-run Excel workbook
    (`outputs/evaluation_report.py`). There is **no** cross-run "Central
    Evaluation Log" despite being named in the README/deck.
12. **Final Excel output** — `write_evaluation_report` writes
    `data/output/evaluations/run_<timestamp>.xlsx` with Summary/Per
    question/Feedback sheets, once per CLI invocation; nothing accumulates across
    separate runs.

### 1.4 Key interfaces (verified directly from source, this session)

```python
# src/tf_eval/access/drive.py
@dataclass(frozen=True)
class FetchResult:
    status: str
    content_type: str = ""
    data: bytes = b""
    detail: str = ""

OK, RESTRICTED, NOT_FOUND, FOLDER, UNSUPPORTED, ERROR = (
    "ok", "restricted", "not_found", "folder", "unsupported", "error",
)

def fetch_public(url: str, timeout: float = 30, max_bytes: int = 60_000_000) -> FetchResult: ...
def sniff_kind(data: bytes) -> str: ...

# src/tf_eval/evaluation/pipeline.py
def evaluate_row(
    row: SourceRow, *, model: str, system_prompt: str, cache_dir: Path, force: bool = False,
    fetcher: Callable[[str], FetchResult] = fetch_public,
    evaluator: Callable[..., tuple[EvaluationResult, Usage]] = evaluate_pdf,
) -> RowOutcome: ...
```

**Confirmed:** `evaluate_row`'s `fetcher` parameter has exactly the shape the
integration brief assumed (`Callable[[str], FetchResult]`, `FetchResult(status,
content_type, data, detail)`), and it is called as `fetcher(urls[0])` —
**a URL string, never a submission key**. This one fact drives the entire adapter
design in [INTEGRATION_ARCHITECTURE.md](INTEGRATION_ARCHITECTURE.md).

### 1.5 Dependency audit

`pyproject.toml`: `pandas`, `openpyxl`, `pydantic>=2`, `python-dotenv` (required);
`google-genai` (`ai` extra), `pymupdf` (`pdf` extra), `pytest` (`dev` extra).
Python `>=3.11`. Installed cleanly in a fresh venv this session
(`google-genai 3.12.0`, `pymupdf 2.3`, `pandas 3.1.2`, `openpyxl 3.1.5`, `pydantic
2.14.4`, `python-dotenv 1.2.4`, `pytest 9.2.0`) with no conflicts. No missing,
duplicated, or conflicting dependencies found. No external system dependency
beyond network access to Google's servers and (unused in this audit) the Gemini
API itself.

### 1.6 Test results (this session, isolated fresh venv, never reused from another project)

```
python -m venv .venv && .venv/Scripts/pip install -e ".[dev,ai,pdf]"
.venv/Scripts/python -m pytest -q
```

**Result: 65 passed, 1 skipped, in 7.55s.** The one skip
(`test_key_is_unique_across_the_real_workbook`) is a deliberate, correct skip — it
needs the real private workbook, which is (correctly) not shipped in the repo.
Zero failures, zero import errors, zero environment-related failures. This
reproduces exactly the result independently obtained in the prior day's audit at
the same commit. No source code was modified to make tests pass.

**Suite limitation, confirmed by reading every test file:** every test that
touches the network (`access/drive.py`) or the AI model (`evaluation/gemini.py`)
does so against a plain mocked callable — no existing test makes a real HTTP
request or Gemini call. This is a reasonable, deliberate choice for a fast unit
suite.

### 1.7 Component classification

| # | Component | Classification | Evidence |
|---|---|---|---|
| 1 | `importing/excel_reader.py` | **ESSENTIAL** | Loads the real 19-column workbook; 3 tests pass |
| 2 | `importing/columns.py` | **ESSENTIAL** | Column constants used throughout |
| 3 | `importing/checks.py` | **ESSENTIAL** | Row/cross-row anomaly detection; dedicated tests pass |
| 4 | `identity/team.py`, `identity/assignments.py`, `identity/submission_key.py` | **ESSENTIAL** | Stable submission-key logic; small, pure, well-tested |
| 5 | `knowledge/rubric.py` | **ESSENTIAL** | Rubric loading/validation for assignments 1–3 |
| 6 | `access/links.py` | **ESSENTIAL** | URL extraction/classification, used by the adapter too |
| 7 | `access/drive.py` (`fetch_public`, `FetchResult`, `sniff_kind`) | **ESSENTIAL / REPLACEABLE SEAM** | The exact function the integration adapter supplements, not replaces in source — see §1.8 |
| 8 | `extraction/__init__.py` | **GENERATED/PLACEHOLDER** | One docstring line, zero code — not wired into anything; safe to leave as-is, nothing depends on it having content |
| 9 | `evaluation/pipeline.py` (`evaluate_row`) | **ESSENTIAL** | Orchestrates fetch→sniff→gate→prompt→model→QC→cache; 9 tests pass |
| 10 | `evaluation/gemini.py` | **ESSENTIAL** | The only module that imports `google.genai`; retry/backoff + Files-API fallback |
| 11 | `evaluation/prompt_builder.py` | **ESSENTIAL** | Builds system+task prompts; 6 tests pass |
| 12 | `evaluation/schema.py` | **ESSENTIAL** | Pydantic schema enforced on the model's JSON answer |
| 13 | `evaluation/decision.py` | **ESSENTIAL** | Deterministic ACCEPT/REVIEW suggestion |
| 14 | `qc/evidence_check.py` | **ESSENTIAL** | Quote-verification QC; 8 tests pass |
| 15 | `outputs/anomaly_report.py`, `outputs/evaluation_report.py` | **ESSENTIAL** | Excel report writers; tests pass |
| 16 | `cli.py`, `__main__.py` | **ESSENTIAL** | The only entry point |
| 17 | `scripts/probe_links.py`, `verify_evidence.py`, `compare_models.py` | **SUPPORTING** | One-off measurement helpers; need real data/API key to run; not part of the installed package; not touched by this integration |
| 18 | `data/`, `.env`, cache files under `data/output` | **GENERATED** | Empty/git-ignored at clone time; runtime output, not source |
| 19 | `docs/TF_AI_Evaluation_Architecture.pptx`, `docs/DECISIONS.md` | **SUPPORTING** | Documentation; DECISIONS.md is more trustworthy than the README for intent, both read but treated as claims to verify, not fact |

**Nothing in Project A is classified REDUNDANT or LEGACY.** It is a small, internally
consistent scaffold with no dead/duplicated implementations of the same
responsibility — the gaps are *missing* features (format coverage), not competing
old/new implementations. **Nothing was removed.**

### 1.8 Should `access/drive.py`'s existing fetcher be removed?

**No — recommend keeping it as a fallback, unchanged.** `fetch_public` is the only
thing in Project A that can reach a Google Drive/Docs link the ingestion engine's
own database has no record for (e.g. a submission made after the ingestion
engine's last run, or for a future cohort before Stage 3 has processed it). The
integration adapter (`integration/ingestion_fetcher.py`) is additive: it does not
modify, call, or depend on `fetch_public`. A caller who wants ingestion-engine-first
behavior with a live-fetch fallback can compose the two trivially (see
[INTEGRATION_ARCHITECTURE.md](INTEGRATION_ARCHITECTURE.md) §"Fallback composition");
this integration does not wire that composition by default, since the brief's
scope is "connect the two systems," not "change the default fetch behavior," and
doing so was not requested.

---

## Part 2 — Project B: ingestion_agent (the ingestion engine)

**Location (original, authoritative):** `C:\Users\dell\OneDrive\Desktop\converting agent`
**Location (code copy, this workspace):** `ingestion_agent/` — **code only**; the
1.1GB `data/downloads/` and the 3MB `data/state/*.db` stay at the original
location and are referenced by path, never duplicated (see
[INTEGRATION_ARCHITECTURE.md](INTEGRATION_ARCHITECTURE.md)).
**Status at inspection time:** Stage 1/2/3 complete — 1,058 submissions
identified, 1,058 validated, 1,058 access-checked, 951 eligible, 951/951
downloaded, 951/951 valid PDFs, 163/163 tests passing (independently re-run this
session from the project's own venv: confirmed 163 passed, 0 skipped; re-run again
from the new shared venv on the code copy: 159 passed, 4 skipped, the 4 skips
being exactly `test_pipeline_real_workbook.py`'s real-workbook-dependent tests,
which correctly self-skip because the private workbook was deliberately not
copied into this workspace — not a regression).

### 2.1 Project structure

```
ingestion_agent/                   (this workspace's code copy)
├── pyproject.toml         # deps: openpyxl>=3.1, pydantic>=2.6, python-dotenv>=1.0, pymupdf>=1.24; dev: pytest>=8.0
├── README.md
├── .env                    # ADDED this session — points INGESTION_STATE_DIR / INGESTION_DOWNLOAD_DIR at the original project's data/ (see §2.4)
├── .env.example            # original template (no secrets)
├── docs/                    # ARCHITECTURE.md, OUTPUT_CONTRACT.md, FILE_INVENTORY.md, STAGE_2/3 reports
├── scripts/                 # pilot/batch-runner scripts (make real network calls by design; not part of the test suite)
├── src/ingestion_agent/
│   ├── settings.py, download_settings.py        # env-driven config
│   ├── columns.py, excel_reader.py, identity.py, links.py, validation.py   # Stage 1
│   ├── records.py, store.py, pipeline.py, cli.py                           # Stage 1
│   ├── access/                                    # Stage 2: per-platform access-check adapters (google, github, onedrive, canva, gemini_share, direct, shortener) + dispatch.py + http_utils.py (SSRF-guarded probe())
│   ├── access_pipeline.py, access_records.py, access_store.py              # Stage 2
│   ├── download/                                  # Stage 3: http_download.py, pdf_conversion.py (LibreOffice-based), pdf_validation.py, file_signatures.py
│   ├── download_pipeline.py, download_records.py, download_store.py       # Stage 3
│   └── pdf_retrieval.py                           # the retrieval seam: get_pdf_bytes/get_pdf_record/is_pdf_available/PdfNotAvailable
└── tests/                   # 23 files, 163 tests, fully offline (DNS + HTTP stubbed; LibreOffice calls mocked)
```

### 2.2 Platform coverage (far broader than Project A's Drive/Docs-only fetcher)

`access/dispatch.py` routes a classified URL to one of: `google_adapter` (Drive,
Docs, Sheets, Slides), `github_adapter`, `onedrive_adapter`, `canva_adapter`,
`gemini_share_adapter`, `shortener_adapter` (re-dispatches after resolving), or
`direct_adapter` (generic/unknown hosts, probed directly). Real-data run against
the actual 1,058-row workbook: `google_drive` 963, `google_docs` 52,
`google_slides` 27, `link_shortener` 6, `onedrive` 5, `canva` 2, `github` 1,
`gemini_share` 1, `platform_self` 1 (per `docs/ARCHITECTURE.md`'s own recorded
Stage 1 run). This is the direct answer to Project A's biggest documented
limitation ("format coverage, not throughput, is the real ceiling") — the
ingestion engine already covers the platforms Project A's own fetcher cannot
reach at all.

### 2.3 Retrieval interface (verified directly from source, this session)

```python
# src/ingestion_agent/pdf_retrieval.py
class PdfNotAvailable(Exception): ...
def get_pdf_record(submission_key: str, *, state_dir: Path | None = None) -> DownloadRecord: ...
def get_pdf_bytes(submission_key: str, *, state_dir: Path | None = None) -> bytes: ...
def is_pdf_available(submission_key: str, *, state_dir: Path | None = None) -> bool: ...
```

`get_pdf_bytes` raises `PdfNotAvailable` (never returns empty bytes or a fake
success) if: no Stage 3 record exists for the key, the record's
`validation_status != "VALID"`, the recorded `final_pdf_path` doesn't exist on
disk, or the file on disk no longer starts with `%PDF-`. Every one of these is
checked explicitly, confirmed by reading the function body.

`DownloadRecord` (the Stage 3 output contract, `download.v1`) stores, per
submission: `submission_key`, `original_url`, `resolved_url`, `final_pdf_path`
(an **absolute** path — confirmed by querying the real `downloads.db`, see
§2.4), `validation_status`, `download_status`, `conversion_status`, plus the
identity fields `student_id`, `student_name`, `team_name`, `ps_id`, `ps_name`.

### 2.4 Hard-coded paths, and what "portable" actually required

`settings.py`: `PROJECT_ROOT = Path(__file__).resolve().parents[2]` — i.e. the
ingestion_agent project's own root, wherever that code physically sits. All paths
(`INGESTION_STATE_DIR`, `INGESTION_DOWNLOAD_DIR`, `INGESTION_SOURCE_WORKBOOK`,
`INGESTION_OUTPUT_DIR`) are environment-variable-driven, resolved relative to
`PROJECT_ROOT` only if not already absolute. **No path is hard-coded in the source
itself.** The only genuinely environment-specific values are in `.env`
(deliberately git-ignored, not committed in the original project either).

Querying the real `downloads.db` directly, this session:
```
final_pdf_path = 'C:\Users\dell\OneDrive\Desktop\converting agent\data\downloads\964e15705c84bee1\final.pdf'
```
**This path is absolute, and already points at the original project's `data/`
directory.** This is the key fact that makes "don't duplicate 1.1GB of downloads"
and "make it portable" compatible rather than contradictory: copying the
*code* into this workspace and pointing `INGESTION_STATE_DIR`/
`INGESTION_DOWNLOAD_DIR` (via a new `ingestion_agent/.env`, added this session) at
the *original* `data/state` and `data/downloads` directories is sufficient —
`get_pdf_bytes` reads `final_pdf_path` as an absolute path regardless of where the
calling code lives, so no file needed to move. Verified live, this session: see
[INTEGRATION_REPORT.md](INTEGRATION_REPORT.md) §"Smoke test".

### 2.5 What was explicitly NOT copied into this workspace, and why

| Not copied | Why |
|---|---|
| `.venv/` (either project's) | Virtual environments are never portable; a fresh one was built for each |
| `data/downloads/` (1.1GB, Project B) | The master brief's explicit "no large generated artifacts, no duplicate source of truth" rule; referenced by absolute path instead |
| `data/state/*.db` (3MB, Project B) | Same reason — this is the authoritative database; a copy would silently diverge over time |
| `APPROVED ASS.xlsx` (Project B's real input workbook) | Real student data; not needed for the retrieval interface this integration uses (only Stage 1 re-ingestion would need it, which this integration does not re-run) |
| `.env` (actual, with secrets) | Neither project's actual `.env` contained a real `GEMINI_API_KEY` (both were blank) or any other secret — confirmed by reading both files directly — but the convention of never committing `.env` was preserved regardless |
| `src/ingestion_agent.egg-info/`, `__pycache__/`, `.pytest_cache/` | Build/cache artifacts, regenerated on install |

### 2.6 What Project B's own documentation already says about this integration

`ingestion_agent/docs/ARCHITECTURE.md`, written before this session touched
anything: *"Not yet built: The adapter to the existing evaluation engine... it
would only translate `get_pdf_bytes()`'s output into whatever shape the existing
engine's own `fetcher` seam expects."* This is exactly what
[integration/ingestion_fetcher.py](../integration/ingestion_fetcher.py) does — see
[INTEGRATION_ARCHITECTURE.md](INTEGRATION_ARCHITECTURE.md) for the full design.
