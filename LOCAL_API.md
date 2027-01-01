# Local API and cache

M3 supplies a single-user FastAPI service. The [M4 reader](READER.md) is served at / when the web build is present. GET /v1/library returns the offline flag and sorted cached editions. Hosted readers receive an empty list, privateLibrary=true and an unrestricted flag reflecting whether the effective admission level is 0. Keep the service on loopback with one worker. The cache contains documents and reading history. Keep it private and outside version control.

## Column and line maps

GET `/v1/documents/{edition}/{revision}/folio` returns a locally computed scan map or HTTP 204 for browser text-layer processing. The first scan build may take several seconds. The headers array records each detected page with its left and right column numbers. The unknownPages array reports skipped pages from the start of the numbered body onward. [Dependencies, coordinates and cache invalidation](FOLIO.md).

## Run offline

Use Python 3.12, Poppler (pdfinfo, pdfimages, pdftoppm) and Tesseract with English data. In an activated virtual environment, run from the project root.

```sh
python -m pip install -r requirements-dev.txt
OMP_THREAD_LIMIT=1 python -m pytest -q
export PATENT_READER_CACHE=runs/m3-pair
export PATENT_READER_OFFLINE=1
python -B local_reader.py
```

The development machine has a populated runs/m3-pair directory. A fresh checkout has no private files. With the original M1 snapshot, seed a cache without contacting any provider before starting the server.

```sh
OMP_THREAD_LIMIT=1 python -m patent_reader.replay runs/20261212T193126Z evidence/2026-12-12 runs/m3-pair US12500000B2 US20040000001A1 US20010000001A1
```

In another terminal, open a cached edition.

```sh
curl -sS http://127.0.0.1:8000/v1/documents -H 'Content-Type: application/json' -d '{"identifier":"US 12,500,000","mode":"cached"}'
```

The default cache directory is runs/cache. Without PATENT_READER_OFFLINE=1 the server can send requested publication numbers to Google Patents and the public USPTO PDF endpoint. Public downloads use separate anonymous HTTPX requests, with redirects and environment credentials disabled. No ODP or account integration is used.

## Contract

Metadata keeps the edition’s own `publication_date` for verification. The header uses `application_publication_date` and `grant_date` separately. For grants, the earlier publication must match a directly associated application publication in the event history. The filing date and application number come from the document record. Prefer explicit applicants. When `applicant_from_filing` is true, the names come from “Application filed by” on the filing date. Assignee fields alone cannot establish applicant identity. Optional missing fields have no effect on core metadata readiness. Opening a previously saved edition upgrades these fields locally from the original HTML.

An online `open` can send `Accept: application/x-ndjson` on the regular or private documents POST. Clients must also accept the ordinary JSON response, including cache hits, offline opens, ineligible text and ODP fallback. HTTP errors before streaming retain their existing status and retry behavior.

Regular and private text GETs and progressive responses support explicit `Accept-Encoding: gzip` for text bodies or first records of at least 1,024 bytes. Decode the HTTP content encoding before checking hashes or splitting records. Responses vary by Accept-Encoding. Stored artifacts and revision identifiers are unchanged.

The optional v1 stream uses UTF-8 JSON with a newline after each record. First comes `{"preview":{"title":…,"sha256":…,"metadata":…},"tree":…}` with a provisional schema-1 Google text tree. The optional metadata uses the same bibliography fields as the manifest. Clients can use the title alone with older responses. The digest identifies the serialized tree bytes. The terminal record is `{"manifest":…}` with the validated v1 response, or `{"error":429}` with a numeric error status after headers were sent. Discard an interrupted stream. Require the same edition throughout. Reuse early text only when the final text digest matches. Otherwise load the final text URL if present. Only the final manifest supplies asset URLs and authoritative status. Older clients receive only the original two frames.

Clients opting in with `X-Reader-PDF: 1` can also receive one intermediate `{"verifiedPdf":{"edition":…,"sha256":…,"ticket":…}}` record. Use a single full GET to `/v1/opening-pdf` or `/v1/private/opening-pdf` with the ticket in `X-Reader-PDF` and the usual session headers. Never put it in a URL, storage or logs. The offer expires when claimed or when processing finishes. On a missed offer, wait for the final verified PDF. Reject a missing or different final PDF digest after an offer. The standard JSON response, published files and cache format are unchanged.

POST /v1/documents accepts an identifier and an optional mode. See the [response model](patent_reader/contract.py) and the local /openapi.json schema.

| Mode | Behavior |
| --- | --- |
| open | Default. Reuse intact inputs and fetch missing ones when online. |
| cached | Never contact providers. A cache miss returns 404. Local derivatives can be rebuilt. |
| retry | Also retry flagged HTML and uncertain sheet extraction. |
| refresh | Request both sources again when online. Preserve an intact prior revision after a failed or degraded refresh. Inspect errors even when complete is true. |

The server-wide offline flag overrides all modes. Invalid or ambiguous identifiers return 422. Recognized non-US numbers and Google Patents links return 422 with a structured detail such as `{"code":"non_us","publication":"CN109797436B"}` before retrieval. This is a format check only. It does not verify existence. If neither source resolves a new edition, the response is 502. A resolved edition can return partial results. Inspect status for metadata, text, pdf and drawings. States include ready, review, missing and, for drawings, confirmed_absent. Complete means all four availability checks passed. Source accuracy, corrections and legal effect still require separate review.

Follow the revision-specific href values with GET to read text JSON, the PDF and each PNG sheet. Sheet page is a one-based PDF position. Printed is a detected sheet number and total, or null when unavailable. Read each sheet against the PDF in the same manifest. GET never downloads or repairs files. A damaged asset returns 409. Reopen the edition to attempt repair. Raw provider HTML is kept private.

## Storage and checks

Every input and processed artifact is hashed. Files are staged in the objects directory, flushed and atomically renamed. SQLite publishes a manifest only after the referenced writes. The manifest includes source URLs, timestamps, hashes and processor versions. Old revisions retain their own links. An interrupted write can leave unreferenced files. Automatic eviction defaults to off. The [administrator policy](DEPLOYMENT.md#automatic-cache-cleanup) applies to every process sharing this cache. Treat the cache as local working data. Processor changes require version bumps in the affected adapter. A [background check](DEPLOYMENT.md#saved-document-updates) upgrades saved inputs offline after startup and preserves old revision links until cleanup. The server serializes opens and performs extraction synchronously, so initial retrieval of a large document may take time.

The service prioritizes PDF sheets because direct drawing requests failed for recent records in M1. Tesseract checks the first-page identifier area and the existing extractor checks sheet and cover markings. Neither supplies specification or claim text. An unreadable or conflicting PDF identifier leaves the verified PDF unavailable. See the preview rules below. Older scans without a recognizable identifier may require future manual verification. No date cutoff applies. A zero sheet count requires review unless a [manual absence determination](RETRIEVAL.md) matches the exact PDF digest and edition.

## December 12 verification

[Restart results](evidence/2026-12-12/cache.csv) cover three editions. The HTML for US12500000B2 and US20250062032A1 lists the same application number US18/649,982. The grant came from the saved pass and its related application from a separate anonymous retrieval. Both retained separate revisions with eleven sheets each. US20040000001A1 contributed four sheets. Two sequential offline Uvicorn processes each resolved three identifiers per edition and checked all 32 asset digests. The test servers shut down after the run.

```sh
python check_cache.py runs/m3-pair US12500000B2 US20250062032A1 US20040000001A1
```

The restart check uses POSIX socket inheritance and an ephemeral loopback port. It needs the three populated records. The related application is outside the M1 manifest. Offline [tests](test_api.py) separately check zero upstream calls, edition conflicts, recovery, interrupted writes, changed processor versions, confirmed absence and wrong PDF identity. The M1 multi-day reliability checks remain open.

## Drawing labels

`GET /v1/documents/{edition}/{revision}/family` (or the corresponding private route) reads the selected HTML snapshot only. Returns edition, revision, incomplete flag and links containing edition, group (edition, parent, child or family), application and relation. Missing sources return 404 and damaged sources return 409. Opening another edition uses the normal reader request.

With `?numerals=true`, the figures endpoint returns `pdfSha256`, `page` and `numerals` instead of the ordinary figure list. Each candidate has a literal `label` and normalized `box` [left, top, width, height] on the unrotated sheet. The client checks identity and bounds. An empty list does not establish absence.

`GET /v1/documents/{edition}/{revision}/figures/{page}` accepts only a drawing page in that saved revision. Returns `pdfSha256`, `page` and `figures`. Each detection has a string `label` and a nullable `box` giving left, top, width and height as fractions of the original PNG from its upper left. An empty list means no accepted reading. Missing sheet membership returns 404, damaged bytes 409 and unavailable local recognition 503. Sheet navigation remains available without recognition.

`GET /v1/documents/{edition}/{revision}/representative` returns `pdfSha256` and `match`. A match contains the original one-based PDF `page` and a normalized `box` locating the cover artwork within that drawing sheet. The box is for matching against figure regions, not a replacement image. A null match means no clear winner. Missing document inputs return 404 and a failed comparison returns 503. This optional comparison never contacts a remote service.

### Reviewed historical scan

For US2000000A, the exact [reviewed scan](patent_reader/historical.py) establishes PDF identity and page 1 drawing coverage. A conflicting identifier or date fails verification. Other scans receive the normal checks. The verified PDF and drawing can both be ready while the electronic text still requires review. See [historical claim boundaries](NORMALIZATION.md#us2000000a-drawing-first-grant).

### Unrecognized page layouts

With a resolved HTML edition and a readable scan whose header cannot establish identity, the manifest may contain `preview` with its own retrieval URL, timestamp, digest and revision-specific local link. `status.pdf` remains `missing`, `complete` remains false, and `errors.pdf` reports `UnrecognizedHeader`. The optional `/preview` and `/preview/pages/{page}` routes support inspection only. Preview bytes never supply drawings, paragraph labels, claim boundaries or citations. A fresh verified PDF replaces the preview. Open reuses it and Retry checks the upstream again.

`ConflictingEdition` and `InvalidPdf` do not expose a preview. A failed download alone is not evidence of an unfamiliar layout. With an identified PDF and `UnsupportedDrawingLayout`, the reader retains the PDF and displays it directly alongside available text. Earlier failed revisions that never saved the PDF require an online retry to inspect the file.

### Application cover validation

For a matching application number whose A1 suffix reads as Al or AI, retry the same cover crop using sparse text segmentation. Require an exact A1 reading and check both passes for conflicting identifiers. A readable labeled publication date that disagrees with the structured record also blocks verification. [US20260380856A1 regression](test_api.py) covers the original ambiguous readings, synthetic conflicts and an optional local replay of all 23 drawing sheets.

## Processing capacity

Two CPU or retrieval jobs can run at once. Up to ten more wait for up to 15 seconds. When the queue is full or a wait expires, v1 returns HTTP 503 with `Retry-After: 5`. Retry explicitly. The reader keeps any previously displayed document. Verified cached documents, completed analyses and ordinary asset reads bypass processing admission. HTTP concurrency limits remain separate.

## Private tab API

POST `/v1/private` returns `{token, offline}`. Keep the token only in memory. Send it in `X-Reader-Session` on POST `/v1/private/documents`, its returned private asset paths and POST `/v1/private/end` (204). Normal document routes reject the private header. Missing, expired or mismatched private sessions return 410. Hosted requests also require the original admitted browser. Never put the token in a URL or log it.

Each successful open replaces the tab's document. Online opens bypass the shared cache. Offline opens copy saved inputs under the shared cache lock without recording access. The per-process limits are four sessions (429) and 192 MiB of retained artifact bytes per document (413). These limits exclude working memory. Test with `python -m pytest test_private.py`, the reader Playwright suite and `bash test_invitations_https.sh`.

### Processor changes on a running local reader

Run port 8000 with local_reader.py and the intended cache. It builds the web client before serving, watches both source trees and the generated assets, and stops serving on build failure. Reload already-open tabs after a rebuild. A restart ends private sessions. For multiple worktrees set CITEDREF_DEPLOYED_COMMIT_FILE to a shared local file containing the full deployed Git commit. Update that file after each verified deployment or rollback. The launcher waits offline if the current checkout lacks the marked release. This check does not query production. Confirm the served web asset and document processor after a release.

## Level 2B local preview

For explicitly authorized personal testing only, use public sample numbers on a trusted Mac. ODP sees queries associated with the personal key. The public PDF service and, on comparison or fallback, Google Patents receive anonymous requests. Keep confidential research out of this preview. Other local processes can access the loopback listener.

Build once from the repository root with installed dependencies, then start the preview in Terminal.

```sh
(umask 077 && mkdir -p runs/odp-level-2b && cd web && node_modules/.bin/vite build --outDir ../runs/odp-level-2b/web)
./Level-2B.command --compare
```

Enter the separate personal key only at the hidden prompt. Never put it in command arguments, files, environment settings or chat. The launcher starts with a clean environment. Control-C ends the session.

The comparison opens US12500000B2 and US20260100000A1 through both routes and checks US4000000A for fallback. Each cold open uses an empty document cache followed by a cached open. Timings include server processing and full PDF retrieval on cold opens. They exclude browser rendering. The comparison uses temporary caches. Local timings, status and request counts remain in runs/odp-level-2b/*-timings.jsonl.

After comparison, open http://127.0.0.1:18682/ on this machine. Omit `--compare` to skip the benchmark. Preview documents persist in runs/odp-level-2b/cache. A cached fallback stays on HTML until a refresh. Private opens bypass ODP. Never forward the port or use the preview as a hosted server.

## Level 2C paired benchmark

Run `./Level-2C.command` from the repository root on the trusted local Mac. Enter the authorized personal ODP key only at the hidden Terminal prompt. The process starts with a clean environment and exits after the run. No listener or preview is started. Do not pass credentials in arguments, files, environment variables or chat.

The [benchmark](odp_benchmark.py) uses the pinned Level 1C study. ODP sees the 36 public identifiers under the personal account. Anonymous full PDF requests run on both routes. Google Patents receives the baseline and any fallback HTML requests. Each route uses its own disposable cache. Control-C stops the run. Access, rate and server errors pause the benchmark after the current measurement. Review partial results before restarting.

Each invocation creates a private local file under `runs/odp-level-2c/paired-*.jsonl`. Expect 144 rows for a finished run. Check errors, identity, XML digest, PDF status, previews, drawings, cold and cached revisions, and request counts. A different XML digest warrants review. Keep the raw measurements local.

## Automatic Google-to-ODP fallback in the personal reader

This separate local process is the only reader entry point with automatic Google-to-ODP fallback. The hosted reader and the ordinary local server still use anonymous sources. Use only public sample numbers with an explicitly authorized personal ODP session. During Google outages or cooldowns each eligible uncached identifier may be associated with the key holder's account. Do not use confidential material, expose the listener, or forward its port. Other processes on this computer can access loopback.

Build the isolated frontend from the repository root with the installed dependencies.

```sh
(umask 077 && mkdir -p runs/odp-fallback && cd web && node_modules/.bin/vite build --outDir ../runs/odp-fallback/web)
```

### Local ODP operator controls

Stop any existing Level 2B or fallback process using port 18682. The launcher requires a private runs/odp-fallback directory and refuses hosted or offline settings. Running the personal reader can contact anonymous public sources. For offline testing use the fixtures below.

- `./Fallback.command` starts without a key. Google and the public PDF service remain available.
- Only for explicitly authorized personal testing, `./Fallback.command --with-odp` accepts a key at the hidden Terminal prompt. Never put it in an argument, URL, environment variable, file, browser or chat. Fallback starts disabled in both modes.
- The Terminal prints **Reader** and **Administrator** links. Treat both as passwords. Each works once within ten minutes. Open the reader link in a trusted personal browser and select **Open personal reader**. The reader session lasts up to four hours.
- For administration, open the separate administrator link and select **Activate administrator access**. The operator session lasts one hour. Both links use fresh loopback hostnames for each launch. Reload the paired pages directly during the session. Restart for new links. Browser settings, labels and bookmarks are origin-specific and do not follow a restart. Regular browser data may remain on old origins. Use an isolated temporary browser profile when appropriate.
- **Enable fallback** requires both sessions, a loaded key and confirmation. Eligible Google failures can then send publication numbers to the personal account. Previously verified XML stays labeled and cached until a successful refresh.
- **Revoke reader** invalidates reader access and disables fallback. **Sign out** invalidates administration, disables ODP and unloads the key while leaving the reader available. Expiry blocks new access immediately. The cleanup worker releases expired credentials on its next minute poll. Closing a tab alone does not sign out. Stop the launcher with Control-C to end everything.
- **Disable ODP now** requires no confirmation. New ODP work stops. Requests already authorized for dispatch can finish. A stop discards any XML still being prepared. A final cache commit already underway finishes before the stop is acknowledged. Previously published results remain available. Google, PDFs and cached content remain available. If the dashboard cannot confirm the stop, use Control-C in the launcher Terminal.
- **Unload key** disables ODP and releases the provider after outstanding work drains. To rotate, stop the process and start another authorized session. Unloading does not revoke the key at USPTO or guarantee a memory wipe. Stop the process to end the operator session.

The dashboard polls every five seconds. Fallback attempts include blocked attempts. Verified XML measures successful provider resolution before final reader checks. Published recoveries counts committed XML results. Interrupted work is included in the blocked total and can overlap with verified XML. Provider errors include paused responses. Missing XML, identity or payload conflicts, blocked work, authenticated API calls and anonymous redirects have separate totals. These counters reset on process restart.

The local defaults are 60 outbound requests per UTC hour, 200 per UTC day and a fixed 300 per process session. These are application limits, not a statement of provider quotas. Both editable limits count each attempted request, including redirects and failures. A single lookup may use four. Limits must be positive whole numbers with hourly ≤ daily ≤ 300. Saving limits retains consumption and cancels pending authorizations. A reduced budget can pause lookups immediately. UTC clock boundaries restore hourly and daily availability. A provider pause still requires a restart after reviewing the cause.

Only aggregate usage and limits persist in the private limits.sqlite3 file. A storage or clock fault disables ODP. The regular document cache separately stores publication content under runs/odp-fallback/cache. Private reads bypass the provider. The personal server is single-process and intended only for a trusted Mac. Loopback connectivity alone grants no fallback session. A process with access to your Terminal, browser profile or user account can still compromise this setup. Keep the historical Level 2B preview and benchmark tools separate. Their standalone launchers do not use this session system.

The [offline tests](test_odp_fallback.py) use saved sources, synthetic examples and simulated transport failures. No credential is required to run them.

```sh
(cd web && npm run build)
PATENT_READER_OFFLINE=1 .venv/bin/python -B -m pytest -q test_odp_controls.py test_odp_fallback.py test_odp_local.py test_odp_benchmark.py test_private.py test_package.py test_admin.py
.venv/bin/python -B check_odp_admin.py
```

### Local hosted ODP smoke test

Run `Check hosted ODP.command` from a trusted personal Terminal after authorizing live local testing. It takes a hidden key once, with core dumps disabled and a clean environment. This test needs the saved study inputs. It uses in-process HTTPS test clients, disposable local admissions, saved full PDFs and a simulated Google outage. Only US12500000B2 and US20260000001A1 can reach the live ODP adapter. The test permits at most eight requests, checks identity, text, date, PDF digest and warm reuse, disables the fallback and discards its temporary store. The local result file contains aggregate counters and status only. Archive a prior result locally before repeating.

### Reader reports

GET `/v1/bug-reports` returns the enabled flag and advertises `automatic: true` only on the configured online local reader. Hosted POST requires a same-origin admitted browser and JSON containing a supported category, a description of 1–1500 characters and optionally a US edition. The maximum request size is 8192 bytes. Extra keys are rejected. The reader never preselects an edition or offers one in private mode. Only the report fields become message content. The server fixes the envelope and subject format.

A single worker allows five attempts per browser and 30 total per rolling hour. Status 204 confirms SMTP acceptance and returns the email reference in `X-Report-Reference`, 429 indicates a limit, 502 indicates unconfirmed mail submission and 503 indicates disabled delivery. The UI preserves drafts on failure. Offline instances disable email.

For the local online reader only, opt in by creating `~/.config/citedref/local-report.json` with sender and recipient fields. The separate `ses.json` in that directory contains only username and password for Ohio SES SMTP. Use an owner-only directory (0700) and regular files (0600). Restart the local reader after configuration changes. Removing local-report.json and restarting disables delivery without deleting the credentials. Only same-origin submissions on the IPv4 loopback listener at port 8000 are accepted, with five attempts per hour shared across local tabs. The hosted service ignores these files.

The local reader posts the same diagnostics as the copy button to `/v1/bug-reports/automatic` in the background. Each visible report gets one attempt per appearance. The regular library advertises `automaticReports: true` for the home disclosure when enabled. Create an empty `~/.config/citedref/disable-automatic-reports` file to suspend new automatic submissions immediately without affecting manual reports. Remove it to resume. Refresh the home screen to update the disclosure.

The local cache stores only a diagnostic digest and expiry in `automatic-reports.sqlite3` for duplicate prevention. The digest ignores the reproduction line so a retry of the same issue does not send another email. A 24-hour reservation starts before delivery. Failed SMTP attempts release it, while interrupted processes may leave a reservation until expiry. Expired entries are pruned on the next committed reservation transaction. A duplicate returns 200 without a reference or a new email. Only 204 with a valid reference displays a receipt. This suppression window does not delete email in the recipient mailbox.

The separate allowance is 20 per rolling hour per worker. Long reports are marked and truncated to fit 12,000 characters and 16 KiB of JSON. Emails carry the Automatic category and a reference. There is no retry queue. Hosted and offline servers do not accept this route.

### Shared SES allowance

Both reporting routes share a rolling 24-hour budget. Local development allows 30 attempts with the last 5 reserved for manual reports. The hosted budget is 150 with the last 20 reserved for manual reports. The threshold uses the combined count. Count every SMTP attempt including uncertain failures. Duplicate diagnostics and rejected requests do not count. No overlapping deliveries are allowed. Wait at least one second after each attempt finishes. A blocked request returns 429 with Retry-After in seconds. Manual drafts stay available. An automatic report gets no background retry.

The local quota database and its lock are in `~/.config/citedref`. Hosted installations use the private admission database directory. Preserve `report-quota.sqlite3` and `report-quota.lock` through restarts and deployments. The database stores only completion times or an unfinished reservation, with expired entries removed on the next check. The separate hourly windows remain per worker. Existing receipt records still suppress identical diagnostics.

### Offline European preview

Run from the Phase B worktree with installed Python and web dependencies, local PDF tools and the original Phase A evidence folder. The example points to the separate development checkout. Everything runs locally.

```sh
export EP=/Users/jordan/sandbox/patent-reader/runs/phase-a-international-20261223/epo
(cd web && npm --offline run build)
.venv/bin/python -m pytest -q test_epo.py
(cd web && ./node_modules/.bin/playwright test -c epo.config.ts)
.venv/bin/python epo_preview.py "$EP"
```

Open [EP3267333A1](http://127.0.0.1:18682/#EP3267333A1) or choose an edition from the EP library. Stop the preview with Ctrl+C before running the browser suite. Port 8000 and the normal cache stay separate. Records are rebuilt when the preview restarts.

Use EP4678927B1 for mathematics, EP4848635A1 for tables, EP0066899B1 for historical claims and EP3820579A1 for a bibliography-only record. English source text only. No live downloads, WO substitution, machine translation, verified pinpoint citations or automatic reports. Drawing images are independent of PDF page numbers.

### Live European reader

In the separate local checkout, build the web client and launch a single process.

```sh
(cd web && npm --offline run build)
.venv/bin/python epo_live.py
```

Open [the local EP reader](http://127.0.0.1:18683/) and enter a complete identifier such as EP 3 774 197 B1. Regular opens use runs/library and the shared transfer ledger lives at runs/ep-traffic.sqlite3. Keep this ledger when restarting. An ordinary open reuses intact files. The cached mode never downloads. Retry or refresh requests can consume EPO allowance. Private opens always make fresh requests. Stop with Ctrl+C.

For offline tests run `.venv/bin/python -m pytest -q test_epo_live.py test_epo.py` with the EP fixture directory configured as described above. The opt-in browser check `cd web && ./node_modules/.bin/playwright test -c epo-live.config.ts` starts the service itself on a free port 18683 and contacts the EPO.

The seven-edition local trial used three concurrent opens per publication. Each group made one package request. Median elapsed time was 1.37 s for the group and 5 ms for a fresh reader reopening its disk cache, before browser rendering. Six records included verified PDFs and 38 drawing images in total. EP3820579A1 had only bibliography. EP3668146B1 retained a math-layout warning. Live browser checks additionally opened EP3785419B1 and a private EP2278894B1. All live samples were English. Other publication languages need independent live review.

### Local EP and WO preview

Build with `(cd web && npm run build)` and start `.venv/bin/python wo_live.py` with Poppler and Tesseract on PATH. Open [EP3820579A1](http://127.0.0.1:18685/#EP3820579A1) and choose **Open WO2020012442**, or enter **WO 2003/079141 A2** directly. This entry point handles EP and WO only.

Regular opens reuse runs/library. Google requests have a local ceiling of 12 transfers per minute and 1 GB per rolling week, spaced at least two seconds apart in the single server process. HTML and PDF each count. Upstream cooldowns survive restarts. EPO limits remain separate. Each checkout has its own ledgers. Avoid simultaneous bulk trials in different checkouts.

Run `WO="$PWD/runs" EP=/path/to/epo .venv/bin/python -m pytest -q test_wo.py` to replay saved local sources. Without the variables the source-dependent tests skip. The opt-in browser suite `(cd web && ./node_modules/.bin/playwright test -c wo-live.config.ts)` starts its own server on the same port and can make anonymous public requests. Stop this preview first.

The December 23 local sample included three bibliography-only EP links and two grants. Six reviewed WO PDFs provided 49 drawing sheets. WO2023108697A1 exercised automatic cover verification and the whole-PDF view. All seven have text review notices. The checks establish navigation, identity and structural coverage. They do not establish word-by-word accuracy or general availability.

### Testing the WO drawing preview

Try [WO2023108697A1](http://127.0.0.1:18685/#WO2023108697A1) for sheets on PDF pages 20–23 and [WO2009065610A1](http://127.0.0.1:18685/#WO2009065610A1) for the single-sheet fallback. To replay the additional scans, set `WO_MARGINS` to the directory of edition-named PDFs and run `.venv/bin/python -m pytest -q test_wo_drawings.py`. The hashes and visually reviewed page intervals are in [the test manifest](evidence/wo-margin-validation.json). Keep the preview library idle during the browser suite because it compares the whole library before and after a private open.

The local trial used the prior unpinned example plus 15 more anonymous Google Patents PDF downloads. WO2025207803A1 had no matching downloadable PDF link and was excluded from the drawing sample. The 16 comparison PDFs include A1 and A2 publications from 2004–2024, with Chinese and Japanese examples. Compare rendered page overviews with the first and last drawing, including adjacent claims and search pages. All 126 sheets across the 15 multi-sheet examples matched the reviewed ranges. The lone 1/1 marker on page 17 of WO2009065610A1 remained in PDF view. The original six hash-reviewed publications retained their 49 sheets. These examples informed detector tuning, so the results describe this sample only.

### Combined US, EP and WO reader

Use the normal local API factory with a dedicated cache. Build the web client first. From the repository root run the following command.

```sh
PATENT_READER_CACHE=runs/combined .venv/bin/python -m uvicorn patent_reader.api:create_app --factory --host 127.0.0.1 --port 18686 --no-access-log
```

Try [US12500000B2](http://127.0.0.1:18686/#US12500000B2), [EP3785419B1](http://127.0.0.1:18686/#EP3785419B1), [WO2023108697A1](http://127.0.0.1:18686/#WO2023108697A1) or [the EP bibliography with a related WO](http://127.0.0.1:18686/#EP3820579A1). Cache reopens saved documents. Online Random uses the existing US sample. Offline Random chooses from saved publications. Printed citation support is US-specific.

Set PATENT_READER_OFFLINE=1 for cache-only use. Regular and private sessions report woEnabled without europeanPreview in the combined reader. The hosted factory advertises woEnabled after admission and returns an empty shared inventory. The public providers receive uncached and private online requests. Mail delivery remains limited to the existing configured endpoints.

The [offline integration checks](test_combined.py) replay sources using WO, EP and the M1 snapshot. Run `./node_modules/.bin/playwright test tests/combined.spec.ts` from web with the mixed sample in runs/m3-pair. The tests require US12500000B2, US20140019331A1, EP3785419B1, EP3820579A1, WO2020012442A1 and WO2023108697A1. No documents or credentials are included in Git.

The local chemistry review job is local.citedref.chemistry-live-8000 and uses runs/chem/review8000. The shared deployment marker is runs/current-production.commit in the main checkout. Require the production commit as an ancestor before starting the local review server. After a successful deployment, update this marker atomically, integrate the release in the local checkout, and verify the running reader before reporting completion. Never overwrite local edits to synchronize a release.

### Cache-only chemical images

`GET /v1/documents/{edition}/{revision}/chemistry/{token}/cached` returns a saved PNG or 404 without scheduling a transfer. The corresponding private route uses only the requesting session’s memory cache. Both routes enforce document access. A denial or rate limit on the transfer route switches subsequent visible images to cache-only reads while retaining PDF fallbacks.

### PDF page numbering

An optional `pdf.pageGap` object records an observed jump in printed numbering. The one-based physical positions `beforePage` and `afterPage` are navigation targets. The corresponding `beforePrinted` and `afterPrinted` numbers describe the printed headers. The PDF href remains usable with `status.pdf` set to `review` and `complete` set to false. Drawing status can independently be `confirmed_absent`. Absence of the field does not guarantee completeness.

Local-only POST /v1/applications accepts `{"serial":"18/680,514"}` and returns a JSON array of edition identifiers matching the latest local application metadata. No external lookup or cache writes. Never mounted on the hosted or private API.

### Optional local public catalog

Run `python build_filing_catalog.py runs/pv-serial-check/lookup.db runs/weekly-2026 runs/filings.db` with the validated research databases. Set PATENT_READER_FILING_INDEX to override the path. Restart after first installation. The builder is pinned to these snapshots and remains the bootstrap step. See DEPLOYMENT.md for incremental updates.

When library or private session startup returns filingIndex=true, POST the same formatted serial to /v1/filings or /v1/private/filings with the private session header on the latter. Each result contains edition, day and withdrawalUnchecked. An empty array means no supported public match. A 503 signals catalog failure. No serial is placed in the API URL. Document retrieval remains separate.

### Local private issue queue

Create a fine-grained GitHub token limited to jordanglassman/citedref-bug-reports with Issues read and write and the default metadata access. Run “Set up local GitHub reports.command” from the local reader checkout in Terminal. Enter the token only at its hidden prompt. It checks the private repository and creates ~/.config/citedref/github-reports.json (0600, parent 0700) without replacing an existing file. Restart the local reader. GET /v1/bug-reports then includes delivery=github. Without that file, existing email configuration applies. An invalid file disables submission. No keychain, browser credential or hosted configuration is used.

Each accepted submission uses the shared report quota. Equivalent diagnostics ignore retry mode, artifact hashes and cache revision. Manual reports compare category, optional edition and whitespace-normalized description. GitHub outage, incomplete listing (more than 20 pages), public visibility or invalid identity prevent confirmation. Copy the report or retry. Do not paste secrets, client information or private publication numbers into the form. Run python -m patent_reader.github_reports in the project environment for a read-only listing of open issues.

For a local launcher with an isolated HOME, an empty ~/.config/citedref/use-owner-github-reports flag in that isolated directory selects only the operating system account's GitHub report credential. Quotas and SMTP settings remain isolated.
