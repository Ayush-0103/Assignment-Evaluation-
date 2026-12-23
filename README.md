# Assignment Evaluation — Integrated Workspace

Connects two independently developed projects:

- **`evaluation_engine/`** — the existing AI evaluation pipeline (Gemini
  integration, rubrics, prompts, scoring, Excel reports). Cloned fresh from
  `https://github.com/HarshadChaudhari49/TF_Ai-evaluation.git` @ `1fca59d`.
  **Unmodified.**
- **`ingestion_agent/`** — the standalone submission ingestion, link
  accessibility checking, download, and PDF-conversion/validation pipeline.
  Code copied from the original "converting agent" project. **Unmodified.**
  Its 1.1GB of downloaded files and its SQLite state database are **not**
  duplicated here — they stay at the original project's location and are
  referenced by path (see `ingestion_agent/.env`).
- **`integration/`** — the only new code: a small adapter bridging the two.

See [docs/REPOSITORY_AUDIT.md](docs/REPOSITORY_AUDIT.md) for the full audit of
both projects, [docs/INTEGRATION_ARCHITECTURE.md](docs/INTEGRATION_ARCHITECTURE.md)
for how the adapter works and why, and
[docs/INTEGRATION_REPORT.md](docs/INTEGRATION_REPORT.md) for exactly what was
added/tested/verified in this integration.

## Why a bridge is needed

`evaluation_engine`'s `evaluate_row` fetches a submission by **URL**
(`fetcher(url) -> FetchResult`). `ingestion_agent`'s `get_pdf_bytes` retrieves a
submission by **submission_key**. `integration/ingestion_fetcher.py` is the
only thing that knows both URLs and keys — it builds a `url -> submission_key`
index from the ingestion engine's own database (which already records each
submission's original URL), then answers `evaluate_row`'s calls using
`get_pdf_bytes` under the hood. Neither existing project was modified to make
this work.

## Repository structure

```
Assignment-Evaluation-Integrated/
├── evaluation_engine/     existing evaluation engine (git clone, unmodified)
├── ingestion_agent/        ingestion engine (code copy, unmodified) + its own .env
├── integration/             the adapter (new)
│   ├── integration_config.py   resolves the ingestion engine's real data location
│   └── ingestion_fetcher.py    fetch_by_submission_key, build_ingestion_fetcher
├── tests/                   adapter + integration tests (new)
├── docs/                     audit, architecture, and integration reports (new)
└── .venv/                    shared venv with both packages installed editable
```

## Setup

```powershell
cd Assignment-Evaluation-Integrated
python -m venv .venv
.venv\Scripts\pip install -e ".\evaluation_engine[dev,ai,pdf]" -e ".\ingestion_agent[dev]"
```

(If pip reports a `WinError 32` file-in-use error, that is OneDrive's sync
client transiently locking a file it just wrote — re-run the same install
command; it succeeds on retry without any code change.)

## Required configuration

`evaluation_engine/.env` (copy from `.env.example`):
```
GEMINI_API_KEY=            # required for any real evaluation call - leave blank to run everything up to (not including) the Gemini call
GEMINI_MODEL=gemini-3.1-flash-lite
INPUT_WORKBOOK=data/input/Techno India - Mentor Dashboard.xlsx   # the real, private workbook - not included in this repo
```

`ingestion_agent/.env` (already present in this workspace, pointing at the
original ingestion project's data):
```
INGESTION_STATE_DIR=<path to the original ingestion project's data/state>
INGESTION_DOWNLOAD_DIR=<path to the original ingestion project's data/downloads>
```
Update these two paths if the original ingestion project ever moves. Never
duplicate its database here — see
[docs/INTEGRATION_ARCHITECTURE.md](docs/INTEGRATION_ARCHITECTURE.md) for why.

No real API key or secret is committed anywhere in this workspace.

## Ingestion workflow (unchanged, standalone)

Stage 1 (Excel ingestion) → Stage 2 (access checking) → Stage 3 (download +
convert + validate) are already complete for the real dataset (1,058
submissions → 951 eligible → 951/951 valid PDFs). This integration does not
re-run any of those stages; it only reads their finished result via
`get_pdf_bytes`/`is_pdf_available`/`get_pdf_record`.

## Evaluation workflow (unchanged, now ingestion-engine-backed)

```python
from integration.ingestion_fetcher import build_ingestion_fetcher
from tf_eval.evaluation.pipeline import evaluate_row

fetcher = build_ingestion_fetcher()   # reads the real downloads.db once
outcome = evaluate_row(row, model=model, system_prompt=system_prompt,
                        cache_dir=cache_dir, fetcher=fetcher)
```

Everything downstream of `fetcher` — rubric selection, prompt construction, the
Gemini call, quote-verification QC, caching, Excel report generation — is
exactly the existing `tf_eval` code, untouched.

## Running tests

```powershell
# Original evaluation engine suite (regression check)
.venv\Scripts\python -m pytest -q evaluation_engine/tests

# Original ingestion engine suite (regression check)
.venv\Scripts\python -m pytest -q ingestion_agent/tests

# New adapter + integration tests
.venv\Scripts\python -m pytest -q tests
```

All three currently pass (65/1-skip, 159/4-skip-expected, 13/0 respectively —
see [docs/INTEGRATION_REPORT.md](docs/INTEGRATION_REPORT.md) for the full
breakdown and what the 4 expected skips are).

## Running a controlled evaluation

1. Set a real `GEMINI_API_KEY` in `evaluation_engine/.env`.
2. Confirm `ingestion_agent/.env`'s paths point at the real `downloads.db`.
3. Run against a **small, explicit row selection** first:
   ```powershell
   .venv\Scripts\python -m tf_eval evaluate --row 3 4 5 --workers 1
   ```
   (after wiring the CLI's default `fetcher` to `build_ingestion_fetcher()` — not
   done by default in this integration, since the brief scoped this to
   "connect the two systems," not "change the CLI's default"; see
   `docs/INTEGRATION_ARCHITECTURE.md`'s fallback-composition note for the exact
   two-line change if you want this wired permanently).
4. Do **not** run against the full 951 (or 10,000) without explicit, separate
   approval — see `docs/INTEGRATION_REPORT.md`'s "Remaining issues" for what
   should be checked first.
