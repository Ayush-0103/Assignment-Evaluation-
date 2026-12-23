# Stage 2: Link Accessibility & Permission Checking — Report

## 1. Architecture implemented

A new `access/` subpackage, independent of Stage 1's parsing logic except for
reusing Stage 1's existing `links.classify_url()` for platform detection (no
second, competing classifier).

- **`access/http_utils.py`** — the one safe HTTP primitive every adapter is
  built on: `probe(url, method, transport=...)`. Follows redirects itself
  (never relies on an HTTP client's automatic redirect-following), re-running
  the SSRF guard at every hop; reads at most 8,192 bytes of any response body;
  retries only transient failures (connection errors, timeouts, 429/5xx) with
  exponential backoff + jitter; gives up after a fixed redirect limit. The
  `transport` parameter is the seam that makes every adapter testable without
  a network call.
- **`access/common.py`** — shared helpers: case-insensitive header lookup,
  URL normalization, the generic 2xx/4xx/5xx-to-status mapping most adapters
  share, and the fallback for a probe-level failure (SSRF block, too many
  redirects, timeout).
- **Platform adapters** (`google_adapter.py`, `github_adapter.py`,
  `onedrive_adapter.py`, `canva_adapter.py`, `gemini_share_adapter.py`,
  `shortener_adapter.py`, `direct_adapter.py`) — one module per platform
  family; each encodes only what is actually platform-specific.
- **`access/dispatch.py`** — routes a URL to its adapter via Stage 1's own
  `classify_url()`. Short-circuits two cases without any network call: a
  non-http(s) scheme (`UNSUPPORTED_PLATFORM`) and a link pointing at the
  platform's own site (`MANUAL_REVIEW_REQUIRED`, reusing the anomaly Stage 1
  already flagged rather than re-discovering it).
- **`access_records.py`** — the `access.v1` output contract (see §6).
- **`access_store.py`** — sqlite table recording the last result per
  `submission_key`, so a re-run skips what's already checked unless `force=True`.
- **`access_pipeline.py`** — batching, bounded concurrency
  (`ThreadPoolExecutor`), and fault isolation: one adapter crash is caught
  and recorded as `ACCESS_CHECK_FAILED`, never aborts the batch.

## 2. Platform adapters — what each actually does

| Platform | Mechanism | Nuance handled |
|---|---|---|
| Google Drive | GET `drive.google.com/uc?export=download&id=...` (or the newer `drive.usercontent.google.com` redirect target) | A 200 with `text/html` and "you need access" text is RESTRICTED, not public; a sign-in redirect is LOGIN_REQUIRED; a virus-scan interstitial (large files) is MANUAL_REVIEW_REQUIRED |
| Google Docs/Slides/Sheets | GET the `/export?format=pdf\|xlsx` endpoint | No raw bytes exist for these - success means ACCESSIBLE_EXPORT_REQUIRED, not ACCESSIBLE_PUBLIC |
| GitHub | Unauthenticated REST API (`api.github.com/repos/...`) for repos; HEAD on `raw.githubusercontent.com` for blob files | 404 and private-without-auth are indistinguishable via the public API - reported as NOT_FOUND with that caveat, not guessed; 401/403 is flagged as possibly just the 60/hr unauthenticated rate limit |
| OneDrive / SharePoint | GET, redirect-aware, content-type sniff | HTML viewer page → MANUAL_REVIEW_REQUIRED (never claimed as a confirmed download); sign-in redirect → LOGIN_REQUIRED. True permission state needs Microsoft Graph API (see §7) |
| Canva | GET, login-text/redirect sniff | Share pages are client-rendered; default is honestly MANUAL_REVIEW_REQUIRED, not a false ACCESSIBLE_PUBLIC |
| Gemini Share | GET, reachability only | No documented export mechanism exists; always MANUAL_REVIEW_REQUIRED on success |
| Link shorteners | HEAD through the same safe redirect-follower, then **re-classify and re-check** whatever it resolves to | A shortener leading to Drive gets real Drive handling, not a generic guess; a shortener using a JS-side redirect (confirmed in the real-data pilot, see §5) is honestly MANUAL_REVIEW_REQUIRED, since no HTTP-level redirect exists to follow |
| Direct / unknown | GET, content-type sniff against known document MIME types | HTML response is never classified as a successful file access |

## 3. Access-status definitions actually used

| Status | Meaning here |
|---|---|
| `ACCESSIBLE_PUBLIC` | Raw bytes reachable directly, confirmed non-HTML |
| `ACCESSIBLE_EXPORT_REQUIRED` | Reachable only through a known conversion/export endpoint (Google-native docs) |
| `RESTRICTED` | Reachable path returned an access-denied signal (401/403, or a 200 "need access" page) |
| `LOGIN_REQUIRED` | Redirected to a known sign-in host (`accounts.google.com`, `login.microsoftonline.com`, `login.live.com`) or an explicit sign-in page |
| `INVALID_URL` | URL doesn't match any known pattern for its platform |
| `NOT_FOUND` | HTTP 404 |
| `UNSUPPORTED_PLATFORM` | Non-http(s) scheme |
| `TEMPORARILY_UNAVAILABLE` | Persistent 429/5xx after retries, or a request timeout |
| `ACCESS_CHECK_FAILED` | SSRF block, too-many-redirects, or an unexpected exception |
| `MANUAL_REVIEW_REQUIRED` | Reachable, but the response cannot be trusted as a confirmed document (HTML viewer page, JS-rendered page, folder link, undocumented platform, unresolved shortener) |

## 4. Test results

**94/94 tests pass**, all fully offline (a `conftest.py` fixture stubs DNS
resolution for every test, and HTTP responses are scripted via a
`FakeTransport`, so no unit test makes a real network call):

- Stage 1 (unchanged): 35/35
- Stage 2: 59/59 — covering public/restricted/login-required/invalid/404
  links, redirects, retries-then-success, persistent-5xx, timeouts, direct
  PDF vs. HTML-viewer responses, OneDrive, Canva, GitHub (public, 404,
  rate-limited, blob), shortener resolution and re-dispatch, SSRF attempts
  (loopback literal, redirect to a private IP, redirect to the
  `169.254.169.254` link-local metadata address), the multi-URL-cell case,
  bounded-read verification of the real socket transport (`Range` header,
  `read(MAX_PREFIX_BYTES)`, connection always closed), and pipeline-level
  batching/skip-state/force-recheck/fault-isolation.

A real bug was caught and fixed during the real-data pilot (not by the mocked
suite, which used Title-Case header fixtures throughout): Google returns
`location`/`content-type` headers in lowercase, but the original code did a
case-sensitive dict lookup, so a Google Docs export's redirect was silently
missed. Fixed with a case-insensitive header lookup (`http_utils.get_header`)
used everywhere a header is read; all 94 tests still pass after the fix.

## 5. Five-record real-data pilot

Selected for platform-distribution representativeness (Drive 91%, Docs 5% -
the two largest buckets) plus ecosystem/anomaly coverage, from the real
1,058-row Stage 1 output (`stage1_92daadea96c0.jsonl`):

| Row | Submission key | Platform (Stage1→Stage2) | Original URL | HTTP | Access status | Auth req'd | Download method |
|---:|---|---|---|---:|---|:---:|---|
| 4 | `15132179e73600ec` | google_drive → google_drive | drive.google.com/file/d/1dBXSh.../view | 206 | **ACCESSIBLE_PUBLIC** | No | `drive_uc_export` |
| 72 | `7f865b3faab966de` | onedrive → onedrive | 1drv.ms/b/c/7A48D6FF.../IQDfI... | 200 | **MANUAL_REVIEW_REQUIRED** | No | — |
| 83 | `962907c2126641e7` | google_docs → google_docs | docs.google.com/document/d/18k4cYv.../edit | 200 | **ACCESSIBLE_EXPORT_REQUIRED** | No | `docs_export_pdf` |
| 94 | `fb0cf76e1b0915ac` | platform_self → platform_self | technoindia.talentfarm.ai/ | — | **MANUAL_REVIEW_REQUIRED** | No | — |
| 205 | `c8df0a74687704c3` | link_shortener → link_shortener | go.fliplink.me/view/CE493842-... | 200 | **MANUAL_REVIEW_REQUIRED** | No | — |

Detail and evidence for each:

- **Row 4 (Drive)**: resolved to `drive.usercontent.google.com/download?...`;
  body prefix genuinely starts with `%PDF-1.4`, confirming a real PDF behind
  the link, not just a 200.
- **Row 72 (OneDrive)**: `1drv.ms` resolved to a full `onedrive.live.com`
  viewer page (HTML). Correctly NOT claimed as a confirmed download -
  reported as `MANUAL_REVIEW_REQUIRED` / `VIEWER_PAGE`, exactly the
  distinction the task required ("a viewer page... must never be classified
  as a successful file download").
- **Row 83 (Docs)**: resolved to a signed
  `doc-0c-68-docstext.googleusercontent.com/export/...?format=pdf` URL with
  HTTP 200 → `ACCESSIBLE_EXPORT_REQUIRED` via `docs_export_pdf`. (This is the
  case that caught the header-casing bug, see §4 - re-verified correct after
  the fix.)
- **Row 94 (platform-self anomaly)**: no HTTP request was made at all - the
  dispatcher recognized this as the known Stage 1 anomaly and short-circuited
  to `MANUAL_REVIEW_REQUIRED` with `PLATFORM_SELF_LINK`, preserving the flag
  exactly as instructed rather than re-probing or silently resolving it.
- **Row 205 (shortener)**: both HEAD and GET returned HTTP 200 directly from
  `go.fliplink.me` with no `Location` header. Inspecting the real response
  body shows why: it's a client-side JavaScript redirect
  (`<script>... var u = new URL(window.location.href) ...`), not an HTTP-level
  one. There is no server redirect for this agent's HTTP-only check to
  follow, so `MANUAL_REVIEW_REQUIRED` / `NO_REDIRECT_RESOLVED` is the
  correct, honest result - not a shortcoming of the redirect-follower (which
  is verified working correctly by the Drive/Docs/OneDrive redirects above
  and by the dedicated SSRF-redirect tests).

**Summary**: 1 ACCESSIBLE_PUBLIC, 1 ACCESSIBLE_EXPORT_REQUIRED, 3
MANUAL_REVIEW_REQUIRED, 0 failures, 0 unexpected exceptions, 0
authentication-required (none of these 5 happened to need it, though the
mechanism is tested and works - see the mocked LOGIN_REQUIRED tests).

No submission outside this set of 5 was checked. `data/output/stage2_db6eb7f994a6.jsonl`
and `..._summary.json` hold this run's full output; `data/state/access.db`
records it so a future run would skip these 5 unless `force=True`.

## 6. `access.v1` schema

Documented in full in `docs/OUTPUT_CONTRACT.md`. Summary: a new, separately
versioned schema joined to `ingestion.v1` by `submission_key` - Stage 1's
output format is untouched.

## 7. Known limitations (tested functionality vs. honest gaps)

**Genuinely tested and working**: Google Drive/Docs/Slides/Sheets (both the
mocked branch coverage and the real pilot), GitHub repo + raw-file checks
(mocked only - no GitHub link in the 5-record pilot; one exists in the full
1,058 at row 3 and was not included in this pilot), the SSRF guard (mocked +
structurally verified), redirect-following (mocked + real, 3 of 5 pilot
records redirected), retry/backoff, bounded reads.

**Implemented but deliberately conservative, not "fully supported"**:

- **OneDrive/SharePoint**: can detect reachability, a sign-in redirect, and
  "this is an HTML viewer page" - cannot confirm actual download capability
  or true permission scope. **Requires Microsoft Graph API** (an OAuth app
  registration, then `GET /drives/{drive-id}/items/{item-id}`) for a real
  answer. Not implemented; the gap is reported via `MANUAL_REVIEW_REQUIRED`,
  never guessed at.
- **Canva**: share pages are client-rendered; a static HTTP check only ever
  sees the initial HTML shell. Confirmed login detection works when Canva's
  shell itself contains sign-in markers; everything else is honestly
  `MANUAL_REVIEW_REQUIRED`. **Requires the Canva Connect API with OAuth** for
  a real export check.
- **Gemini Share**: no documented API at all. Always `MANUAL_REVIEW_REQUIRED`
  on a successful response - this is a statement of "we don't know," not a
  claim of support.
- **Link shorteners**: resolution assumes an HTTP-level 3xx + `Location`
  header. The real pilot found a shortener (`fliplink.me`) that instead uses
  a client-side JavaScript redirect, which no static HTTP check (by this
  agent or any other without a headless browser) can follow. Confirmed
  working for the case that matters structurally (safe redirect resolution +
  re-dispatch to the real platform); confirmed by evidence that the
  JS-redirect case is correctly reported as needing manual review rather than
  silently failing or lying about success.
- **GitHub private-vs-missing ambiguity**: the unauthenticated public API
  returns 404 for both; disambiguating requires a GitHub token. Reported as
  `NOT_FOUND` with that caveat in `error_detail`, not guessed.

## 8. Authentication requirements for later stages

- **Google**: none currently needed for public Drive/Docs/Slides/Sheets
  links (confirmed by the real pilot). A restricted file would need either
  the student to re-share it, or a Google service account with delegated
  access - out of scope for this agent.
- **Microsoft**: Graph API OAuth app registration needed for a real
  OneDrive/SharePoint permission/download check.
- **GitHub**: a personal access token would raise the rate limit from 60 to
  5,000 requests/hour and is recommended before running this at the
  10,000-submission scale, but is not required for correctness at small scale.
- **Canva**: Canva Connect API OAuth needed for a real export check.
- None of the above were used; no paid or authenticated API call was made
  anywhere in Stage 2.

## 9. Security controls implemented

Per-request timeout; manual redirect-following with a hard cap (5 hops);
every hop's hostname re-resolved and checked against private/loopback/
link-local/reserved/multicast ranges before connecting (blocks SSRF,
including mid-redirect-chain, verified against the classic `169.254.169.254`
cloud-metadata target); non-http(s) schemes rejected before any network
access; at most 8,192 bytes read from any response body - no full file is
ever downloaded during access checking; retries limited to transient
failures with exponential backoff + jitter, never retrying a definitive 4xx;
no credentials sent anywhere (none exist to send); bounded concurrency via a
fixed-size thread pool; one adapter exception is caught per-submission and
never aborts a batch.

## 11. Addendum: Stage 2B — 50-record expansion

Conditionally approved expansion from the 5-record pilot to 50 real
submissions, selected for full coverage of every non-Drive/Docs/Slides
platform in the dataset (every remaining GitHub/OneDrive/Canva/Gemini-Share/
link-shortener instance not already in the pilot) plus all 5 known PS-ID
collision groups (15 rows, all google_drive) plus additional Drive/Docs/
Slides rows for general representativeness. Selection and execution script:
`scripts/run_stage2b_batch.py`.

**Two real bugs found and fixed while investigating this batch's results**
(same category as the header-casing bug from the original pilot — found via
real traffic, not the mocked suite):

1. A OneDrive redirect chain to `login.live.com` genuinely needs 7 hops; the
   cap was 5, so it was misclassified `ACCESS_CHECK_FAILED` /
   `TOO_MANY_REDIRECTS` instead of the correct `LOGIN_REQUIRED`. Raised
   `MAX_REDIRECTS` from 5 to 8 (`http_utils.py`) - still a hard, SSRF-checked
   cap, not unbounded.
2. A different OneDrive redirect's `Location` header contained a raw,
   un-escaped space inside an embedded filename (`...file=ESD ASSIGNMENT-1.pptx`),
   which `http.client` rejects as `InvalidURL`. Added `http_utils._sanitize_url()`
   (percent-encodes unsafe characters while leaving existing `%XX` sequences
   untouched) applied to every redirect target before it's requested.

Both fixes are covered by new mocked tests (`tests/test_access_http_utils.py`)
and verified against the real URLs that originally failed - both now
correctly resolve to `LOGIN_REQUIRED`. Full suite: **95/95 passing**.

### Results (final run, both fixes applied; run_id `112f78c2ad10`)

- **Total checked**: 50/50, 0 skipped (all new, no overlap with the 5-record pilot)
- **Platform distribution**: google_drive 29, google_docs 5, link_shortener 5,
  onedrive 4, google_slides 3, canva 2, github 1, gemini_share 1
- **Access-status distribution**: ACCESSIBLE_PUBLIC 28, ACCESSIBLE_EXPORT_REQUIRED 8,
  MANUAL_REVIEW_REQUIRED 10, LOGIN_REQUIRED 3, RESTRICTED 1
- **Successful checks** (ACCESSIBLE_PUBLIC + ACCESSIBLE_EXPORT_REQUIRED): **36**
- **Manual-review cases**: **10** (OneDrive viewer pages, Canva, Gemini Share,
  unresolved shorteners - the same honest categories as the pilot, now with
  more real examples)
- **Temporarily-unavailable**: **0**
- **Unexpected adapter failures**: **0**
- **Retries**: **0** this run (no transient failures hit); an earlier run of
  this same batch, before the fixes, hit `InvalidURL` 3 times on the same
  URL (2 retries before giving up) - that's what led to finding bug #2 above
- **Execution time**: **18.76 s** wall-clock for 50 submissions (112 total
  HTTP requests across redirects/exports/shortener-resolution), bounded
  concurrency of 8
- **Rate-limit/reliability issues found**: the GitHub repo check (row 3)
  returned `RESTRICTED`/403 - confirmed via a direct call to
  `api.github.com/rate_limit` that this session has used 60/60 unauthenticated
  requests this hour (from this batch plus earlier development testing), so
  this is very likely the documented rate limit, not a genuine permission
  error. A GitHub token is recommended before any larger run that includes
  more GitHub links.
- **Identity/metadata integrity**: confirmed unchanged - a before/after
  fingerprint of every field in the Stage 1 `stage1_92daadea96c0.jsonl` file
  (submission_key, student_id, team_name, ps_id, ps_name per row) is
  byte-identical after this run. Stage 2 never writes to Stage 1 output.
- **PS-ID collisions retained**: all 15 rows across the 5 known collision
  groups (`8aec`: 10,39 · `b19a`: 102,475,979,1053 · `343c`: 194,435,541 ·
  `a6e3`: 246,535,854 · `47a6`: 547,548,856) were checked in this batch and
  remain correctly identified by their original `submission_key`/`ps_id` -
  Stage 2 does not merge, dedupe, or otherwise resolve the collision; it is
  still visible to anyone joining on `ps_id`.
- **Output**: `data/output/stage2_112f78c2ad10.jsonl` (50 records) +
  `stage2_112f78c2ad10_summary.json`; state in `data/state/access.db`.

Only these 50 (plus the original 5) of 1,058 submissions have been
access-checked. The remaining 1,003 were not touched.

## 12. Addendum: Stage 2C — 200-record expansion + GitHub rate-limit fix

### GitHub 403 investigation (requested before this batch)

Stage 2B's one GitHub check returned `RESTRICTED`/403, with a code comment
speculating it "may be" a rate limit. Investigated directly: GitHub's API
confirmed via `api.github.com/rate_limit` that this session was at 60/60
unauthenticated requests used. The adapter was reporting every 403 as
`RESTRICTED` regardless of *why* - a real misclassification, since a rate
limit is temporary and a permission block is not.

**Fixed** (`github_adapter.py`): before classifying a 401/403 as `RESTRICTED`,
check GitHub's own rate-limit signals - `X-RateLimit-Remaining: 0`, or
"rate limit exceeded" in the response body (covers the secondary/abuse limit,
which doesn't always zero out the header). If either is present, the result
is now `TEMPORARILY_UNAVAILABLE` / `RATE_LIMITED`, with the reset time
included when available. Only a 403 with no rate-limit signal at all is
still `RESTRICTED`.

**Tests added** (`tests/test_access_github.py`): 403 with
`X-RateLimit-Remaining: 0` → `TEMPORARILY_UNAVAILABLE`/`RATE_LIMITED`; 403
with the rate-limit message in the body (no header) → same; 403 with quota
remaining → still genuinely `RESTRICTED`; 403 with no headers at all → still
`RESTRICTED`; plus a direct test of the `rate_limit_signal()` helper. **Full
suite: 99/99 passing.**

Re-verified against the real, still-rate-limited repo from the pilot: now
correctly reports `TEMPORARILY_UNAVAILABLE` / `RATE_LIMITED` with
`"resets at 2026-12-21T16:09:35+00:00"`, instead of the misleading
`RESTRICTED`.

### An important structural fact this batch surfaced

Before selecting 200 new records, the actual remaining pool was checked
rather than assumed. Result: **every platform except Drive/Docs/Slides is
now fully exhausted** - the pilot (5) plus Stage 2B (50) already covered all
1 GitHub, all 5 OneDrive, all 2 Canva, all 1 Gemini Share, all 6 link-
shortener, and the 1 platform-self instance that exist anywhere in the whole
1,058-row dataset. Zero unchecked instances of any of them remain. So
"representative platform coverage" for this batch necessarily means
proportional coverage across only the three platforms with anything left:
google_drive (933 remaining), google_docs (46 remaining), google_slides (24
remaining) - sampled at 186/9/5, matching their ~93%/4.6%/2.4% share of that
remaining pool.

### Results (run_id `b48f1eedf0b0`)

1. **Total records checked**: 200/200, 0 skipped
2. **Platform distribution**: google_drive 186, google_docs 9, google_slides 5
3. **Access-status distribution**: ACCESSIBLE_PUBLIC 166, ACCESSIBLE_EXPORT_REQUIRED 14,
   LOGIN_REQUIRED 8, MANUAL_REVIEW_REQUIRED 11, NOT_FOUND 1
4. **Successful**: 180 (166 public + 14 export-required) · **Restricted**: 0 ·
   **Login-required**: 8 (genuine Google sign-in redirects - real restricted
   files in the dataset) · **Manual-review**: 11 (all 11 independently
   confirmed as `FOLDER_LINK` - students who shared a Drive *folder* instead
   of a single file; none were a false "can't tell" call)
5. **Rate-limit/HTTP errors**: 1 genuine `NOT_FOUND`/404 (row 110 - file no
   longer exists or was never public); zero rate-limit hits this batch (no
   GitHub calls in it); the GitHub fix above was verified separately
6. **Retries**: 0 (no transient failures hit) · **Execution time**: 54.39s
   for 200 submissions, 394 total HTTP requests, concurrency 8
7. **Test-suite result**: 99/99 passing (includes the 4 new GitHub
   rate-limit tests)
8. **Identity integrity**: confirmed unchanged - the same before/after
   field-level fingerprint of `stage1_92daadea96c0.jsonl` used in 2B is
   byte-identical after this run
9. **Duplicate check**: the script positively queried `access.db` for the 200
   selected `submission_key`s *before* running and asserted zero overlap
   (not just inferred from selection logic) - confirmed zero duplicates.
   255 distinct submissions now checked in total across pilot + 2B + 2C
   (5 + 50 + 200)
10. **Output**: `data/output/stage2_b48f1eedf0b0.jsonl` (200 records) +
    `stage2_b48f1eedf0b0_summary.json`; state in `data/state/access.db`

All 15 PS-ID-collision rows remain exactly as confirmed in Stage 2B (none
fell into this batch's selection, since they were already checked); no new
collision rows exist beyond that known set of 5 groups.

Resumability note: each result is written to `access.db` as soon as that
individual check completes (inside the batch, not just at the end), so an
interruption mid-batch loses no completed work and a re-run with the same
selection would skip everything already done and finish only the remainder.
The per-run `.jsonl`/summary files are written once the whole batch
completes, which this run did cleanly.

255 of 1,058 submissions have now been access-checked (5 pilot + 50 in Stage 2B
+ 200 in Stage 2C, all distinct, confirmed by direct query against `access.db`).
803 remain untouched pending further approval.

## 13. Addendum: Stage 2D, Batch 1 — 400-record expansion

Pre-execution checks (all confirmed before running): GitHub rate-limit fix
intact in `github_adapter.py` (`rate_limit_signal()`, `RATE_LIMITED`); full
suite 99/99 passing; remaining-unchecked count verified directly - queried
`access.db` for distinct checked `submission_key`s (255) and cross-referenced
against `stage1_92daadea96c0.jsonl`'s 1,058 rows, giving exactly 803
unchecked, matching the expected arithmetic (803 − 400 = 403, the "final
403" referenced for the next approval).

Same structural situation as Stage 2C: every non-Drive/Docs/Slides platform
remains fully exhausted. 400 selected proportionally across google_drive
(747 remaining before this run), google_docs (37), google_slides (19) at
373/18/9.

**One set of results investigated before reporting** (same discipline as the
GitHub 403 investigation in 2C - verify anomalies directly rather than just
counting them): 3 `RESTRICTED`/401 results on Google Docs/Slides export
checks (rows 67, 503, 509). Fetched the raw response for one directly: HTTP
401, `text/html`, body is Google's standard access-denied/sign-in
interstitial template - these are genuine restricted files, not a
misclassification. No fix needed; existing 401/403-on-export-endpoint
handling is correct.

### Results (run_id `9f70b3772da3`)

1. **Total records checked**: 400/400, 0 skipped
2. **Platform distribution**: google_drive 373, google_docs 18, google_slides 9
3. **Access-status distribution**: ACCESSIBLE_PUBLIC 344, ACCESSIBLE_EXPORT_REQUIRED 24,
   MANUAL_REVIEW_REQUIRED 20, LOGIN_REQUIRED 9, RESTRICTED 3
4. **Successful**: 368 · **Login-required**: 9 (genuine Google sign-in
   redirects) · **Manual-review**: 20 (all `FOLDER_LINK` - Drive folder
   shares, same confirmed-correct category as Stage 2C) · **Not-found**: 0 ·
   **Restricted**: 3 (confirmed genuine via direct response inspection, see
   above)
5. **HTTP errors / rate-limit events**: 0 rate-limit events (no GitHub calls
   in this batch - that platform is exhausted); the only non-2xx/3xx
   statuses were the 3 genuine 401s above
6. **Retries**: 0 · **Execution time**: 116.29s for 400 submissions, 775
   total HTTP requests, concurrency 8
7. **Test-suite result**: 99/99 passing (unchanged from pre-execution check -
   no code changes were needed this batch)
8. **Identity integrity**: confirmed unchanged via the same field-level
   fingerprint of `stage1_92daadea96c0.jsonl` used in every prior stage
9. **Duplicate-key verification**: positively queried `access.db` for all 400
   selected `submission_key`s before running - zero overlap. 655 distinct
   submissions now checked in total (5 + 50 + 200 + 400)
10. **Output**: `data/output/stage2_9f70b3772da3.jsonl` (400 records) +
    `stage2_9f70b3772da3_summary.json`; state in `data/state/access.db`

The row 964 multi-URL anomaly (flagged by Stage 1) fell into this batch:
confirmed it checked only the Stage-1-chosen primary URL (the Drive link,
not the malformed duplicate with a trailing typo), resolving cleanly to
`ACCESSIBLE_PUBLIC` - the anomaly flag itself is untouched and still visible
in the Stage 1 output. All 15 PS-ID-collision rows remain exactly as
confirmed in Stage 2B/2C (none fell into this batch, since all were already
checked).

655 of 1,058 submissions have now been access-checked. 403 remain -
exactly the figure anticipated before this batch, confirming no drift in
the running count. Stopping here as instructed.

## 14. Addendum: Final batch — Stage 2 complete (403 records, full dataset)

Pre-execution checks: GitHub rate-limit fix intact; full suite 99/99 passing;
655 already-checked submission keys confirmed directly against `access.db`;
exactly 403 unchecked rows confirmed by cross-referencing against
`stage1_92daadea96c0.jsonl` (374 google_drive, 19 google_docs, 10
google_slides - the same three platforms as every batch since 2C, for the
same reason: everything else was exhausted by Stage 2B).

### Results (run_id `676e015a9476`)

1. **Total records checked**: 403/403, 0 skipped
2. **Platform distribution**: google_drive 374, google_docs 19, google_slides 10
3. **Access-status distribution**: ACCESSIBLE_PUBLIC 338, ACCESSIBLE_EXPORT_REQUIRED 27,
   MANUAL_REVIEW_REQUIRED 23, LOGIN_REQUIRED 13, RESTRICTED 2
4. **Successful**: 365 · **Restricted**: 2 (same genuine 401-on-export-endpoint
   signature already confirmed real in the previous batch) · **Login-required**:
   13 (genuine sign-in redirects) · **Manual-review**: 23 (all `FOLDER_LINK`) ·
   **Not-found**: 0
5. **HTTP errors/rate limits**: one transient HTTP 500 occurred and was
   **automatically retried to a successful result** - the first time the
   status-based retry logic fired for real in production, confirming it
   works as designed. Zero rate-limit events (no GitHub calls - exhausted).
6. **Execution time**: 193.98s for 403 submissions, 785 total HTTP requests,
   concurrency 8
7. **Test-suite result**: 99/99 passing, both before and after this batch
   (no code changes were needed)
8. **Identity integrity**: confirmed unchanged via the same field-level
   fingerprint used throughout every stage
9. **Duplicate-key verification**: positively queried `access.db` for all 403
   keys before running - zero overlap

### Final cumulative totals (all of Stage 2, full 1,058-row dataset)

Computed from `access.db`'s authoritative latest-result-per-`submission_key`
state (**not** by summing every `stage2_*.jsonl` file on disk - two early
runs, from before the Stage 2B redirect/URL-sanitization fixes, remain on
disk for audit trail and would double-count those 55 submissions if summed
naively; `access.db` always holds only the current, corrected result per key
via its upsert):

- **1,058 of 1,058 submissions checked. Zero unchecked. Zero duplicates.**
  (Verified directly: `stage1_92daadea96c0.jsonl`'s 1,058 distinct
  `submission_key`s and `access_checks`' 1,058 distinct `submission_key`s are
  set-equal, and `access_checks` has exactly 1,058 rows - no duplicate key
  ever recorded twice.)
- **Platform distribution**: google_drive 963, google_docs 52, google_slides 27,
  link_shortener 6, onedrive 5, canva 2, gemini_share 1, github 1, platform_self 1
  - identical to Stage 1's original guess, since no shortener in this dataset
  ever resolved to a different platform (confirmed: all 6 either hit a
  client-side JS redirect Stage 2 cannot follow, or had no distinct
  destination at all).
- **Access-status distribution**: ACCESSIBLE_PUBLIC 877, ACCESSIBLE_EXPORT_REQUIRED 74,
  MANUAL_REVIEW_REQUIRED 67, LOGIN_REQUIRED 33, RESTRICTED 6, NOT_FOUND 1.
  **951 submissions (89.9%) are ACCESSIBLE_PUBLIC or ACCESSIBLE_EXPORT_REQUIRED**
  and ready for Stage 3 to act on directly via their recorded `download_method`.
- All 15 PS-ID-collision rows and the row 964 multi-URL anomaly remain
  exactly as confirmed in earlier addenda - checked, correctly identified,
  never merged or silently resolved.
- Two real bugs were found and fixed across this whole Stage 2 effort (both
  via real traffic, not the mocked suite): the header-casing bug (pilot) and
  the redirect-cap/URL-sanitization pair (Stage 2B). One GitHub
  misclassification was found and fixed (2C/2D prep): rate-limit responses
  no longer reported as `RESTRICTED`.

### Output files

- `data/output/stage2_676e015a9476.jsonl` (this batch, 403 records) +
  `..._summary.json`
- Full run history on disk: `stage2_db6eb7f994a6.jsonl` (pilot, corrected),
  `stage2_112f78c2ad10.jsonl` (2B, corrected), `stage2_b48f1eedf0b0.jsonl`
  (2C), `stage2_9f70b3772da3.jsonl` (2D), `stage2_676e015a9476.jsonl` (final).
  Two superseded pre-fix files (`stage2_6f5f7ab9b4ba.jsonl`,
  `stage2_2107c4a94edd.jsonl`) and one empty file from a skipped-everything
  diagnostic run (`stage2_16ec35ea1e21.jsonl`) remain on disk, kept for audit
  trail rather than deleted - not authoritative for any total above.
- **Authoritative state for the full dataset**: `data/state/access.db`
  (`access_checks` table, one row per `submission_key`, always the latest
  result).

**Stage 2 is complete.** No downloading, PDF conversion, or evaluation-engine
invocation has occurred at any point. Awaiting review before Stage 3
(Download Manager) is authorized.

## 10. Recommendations for Stage 3 (Download Manager)

1. For `ACCESSIBLE_PUBLIC`/`ACCESSIBLE_EXPORT_REQUIRED` rows, Stage 3 can go
   straight to the identified `download_method` and `resolved_url` - no need
   to re-probe.
2. `MANUAL_REVIEW_REQUIRED` rows (OneDrive viewer pages, Canva, Gemini Share,
   unresolved shorteners, folders) need either a human pass or a follow-up
   investment (Graph API / Canva API / a headless-browser-based resolver for
   JS redirects) before Stage 3 can act on them automatically.
3. Consider acquiring a GitHub token before scaling past a few hundred
   GitHub links, to avoid the 60/hour unauthenticated ceiling.
4. The `access.db` skip-state means re-running Stage 2 batches is cheap;
   Stage 3 can safely be developed against partial Stage 2 output without
   re-checking already-checked links.
