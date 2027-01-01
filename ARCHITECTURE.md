# Proposed architecture

**For review.** [M1](ROADMAP.md) has first-pass retrieval evidence. The [M2 offline adapter](NORMALIZATION.md) uses Python and lxml for structured Google Patents HTML. The [M3 service](LOCAL_API.md) uses FastAPI, HTTPX, SQLite and immutable filesystem objects. It reuses the M1 Poppler and Tesseract command-line tools for PDF identity checks and drawing extraction. Review distribution terms before bundling those binaries. Provider reliability remains under review. Design for one local reader and keep deployment choices reversible.

## Administrator overview

The operator-only [Architecture tab](patent_reader/admin.html) at `/admin?view=architecture` summarizes the implemented system. Keep its request path and short explanations current when hosting, source selection, rendering, storage, citation processing or access changes. Distinguish local preview behavior from production. Leave proposals in this document until implemented.

### Sources for the document information box

On a cache miss, [sources.py](patent_reader/sources.py) independently requests English Google Patents HTML and the USPTO publication PDF. The HTML publication number must match the request. The manifest receives the title, inventor list, application number, applicant and dates from structured fields. Where applicant data is missing, a filing event on the filing date can supply a separately labeled name. Grant publication dates and application publication dates are distinct. For grants, only publication events matching directly associated US A1 publications supply an application publication date. These links alone cannot establish which filing claims the benefit of another.

[The HTML adapter](patent_reader/google_html.py) normalizes the same edition’s description into ordered blocks. [Related applications](web/src/relatedApplications.ts) reads those blocks from the loaded revision, without new requests, storage or schema changes. It recognizes an opening cross-reference, related application or priority heading, then quotes consecutive paragraphs until another heading or nonparagraph block. Without a heading each consecutive opening paragraph must start with an explicit relationship phrase. Unrecognized layouts may be missed. [The family parser](web/src/familyTree.ts) recognizes explicit continuation, continuation-in-part, divisional, priority and benefit phrases with supported US serial numbers and Korean application numbers. It attaches “which” only to an immediately preceding recognized filing, optionally followed by its filing date. A three-digit shorthand must identify one earlier parsed filing. Each path can display a shared ancestor. The parser limits output to 64 relationships and flags unmatched serials or unresolved references. The original wording and labels remain in a separate collapsed disclosure. The tree neither establishes entitlement nor retrieves additional records. The original formatted paragraphs remain the sole navigation, copy-button and Folio targets. The published PDF remains available for visual verification.

### Claim navigation

[The claim parser](web/src/claimDependencies.ts) reads normalized claim blocks from the current revision. It checks printed numbering and explicit numeric references against available source targets. Only earlier, unambiguous numbered claims can become parents. A single reference nests the claim under its parent. Multiple references use one row with links to the parents to avoid duplicating subtrees. Canceled groups retain their source block. An independent label indicates no explicit reference was found. This is a navigation aid and cannot establish legal dependency. [The drawer](web/src/ClaimTree.tsx) sits outside the claims body so Folio and whole-section copying see the original text. Jumps use existing anchors and private-mode link rules.

## Local browser implementation

The [M4 reader](READER.md) uses React, strict TypeScript and Vite. FastAPI serves static files alongside the versioned API. Each document revision owns its pane state. On resize the reader restores the relative position in the visible block or page. PDF.js draws nearby pages on demand and releases offscreen canvas buffers. Fonts, icons, the worker and scan decoders ship locally. The text renderer maps known node types to HTML and MathML without injecting provider HTML. Native selection operates on this tree.

The reader builds issue reports locally from the versioned manifest and text diagnostics. It groups repeated warnings and includes representative source paths for reproduction. Copying the report stays local. Where configured, optional SMTP delivery uses a separate [SQLite allowance](patent_reader/mail_quota.py) shared by both submission routes. A nonblocking file lock serializes SMTP across workers without holding a database transaction during delivery. The worker reserves capacity before contacting the relay and timestamps completion even on failure. A pending entry after a crash is conservatively counted from recovery. Separate local and hosted allowances avoid passing research data or credentials between machines. Neither installation can coordinate instantaneous sends with the other.

[M5 selection and copying](web/src/clipboard.ts) uses the browser’s selected range for completed mouse gestures and a separate whole-target range for button actions. Programmatic selections cannot trigger automatic copying. A detached copy removes control elements and internal identifiers. Rich HTML retains MathML and semantic elements. The plain-text path converts math to a linear form and uses browser layout to extract paragraph breaks and table separators. Clipboard writes stay in the browser. The manual copy handler applies only to an unchanged reader-selected range.

### Copy with citation

The reader resolves the selected DOM range against the current edition’s Folio index or unique numbered text anchors. Reject conflicting labels, gaps, intervening headings and missing coordinates. Reuse clipboard formatting and append the citation using DOM text nodes. Optional rich links use the reader origin and edition plus the printed range or first text anchor. Exclude unrelated view state, approximate links and private links. In regular tabs store format and switches under `citedCopy.v1`. Honor an existing Compact selection. Store optional overrides separately under `citationName.v1.<edition>` and delete them when cleared. Never send these names to the server or include them in link targets. Private tabs bypass both stores.

The manifest supplies display names without separate surname fields. Infer the first surname using comma order, capitalization, suffixes and common particles. Show the inference for review and fall back to the formatted edition number when the name is absent or unusable. Custom names are literal text. Preserve the article range while editing the name and restore it on dismissal.

### Printed citation links

[Reader links](web/src/readerLink.ts) accept a single compact `cite` fragment parameter. It takes precedence over text and PDF page positions. The reader holds it during pane initialization and [Folio](web/src/folio/CitationBar.tsx) resolves it once the current edition’s index is ready. The same checks apply to manual lookups and incoming links. No stored mapping, quoted passage or new HTTP endpoint is needed. The current view retains a high-confidence lookup until navigation changes the position. A manual selection exposes an explicit sharing action without adding its coordinates to browser history. Private workspaces have no link context.

## Appearance preferences

The [appearance menu](web/src/Appearance.tsx) stores the reader theme and two display filters under separate browser keys. The entry page applies the theme before first paint. System mode listens for device color scheme changes. [Theme styles](web/src/themes.css) use CSS properties and apply filters directly to viewer images and PDF canvases. This keeps overlays, saved objects, citation measurements and clipboard markup independent of color preferences. The reader and admin retain separate styles.

## Data flow and ownership

1. **Reader → local API.** Serve built assets and API on one loopback origin. Use Vite during development. Parse a Google Patents URL as an identifier, never as an arbitrary fetch target. Resolve a specific US publication, including kind code when verified. Keep an application publication and its grant distinct.
2. **Resolver → acquisition.** Check the local manifest first. On a miss, ask provider adapters for individual artifacts. Each returns bytes and provenance or a classified failure. Validate identity against the requested edition before combining sources. Quarantine conflicts. Track pending, ready, confirmed absent and failed states per artifact so the reader can open partial results.
3. **Acquisition → local storage.** Stream bounded downloads to temporary files, verify format and checksum, then atomically publish immutable files by content hash. Commit references in SQLite after files exist. Record source locator without secrets, retrieval time, identity, media type, digest and validation result. A failed refresh leaves the previous verified revision available.
4. **Structured source → document model.** Parse into ordered sections, claims, paragraphs, text runs, inline formatting, math, table cells and figure references. Preserve source labels separately from stable node IDs. Bind IDs and text offsets to a revision. Retain original bytes and source locations for audit. Derive HTML, navigation and clipboard output from the same tree. Sanitize markup, disable external entity loading and flag unsupported elements.
5. **Visual assets → reader.** Serve drawing sheets and PDF bytes locally. Maintain sheet order separately from figure numbers. Render PDF pages on demand. Scope scroll state to each pane and use document anchors for explicit jumps.
6. **PDF → geometry → citation index.** Record page, crop, rotation, bounds and printed numbering evidence. Align geometric lines to structured text with reversible offsets through whitespace, ligature and hyphen normalization. Store text spans and page rectangles in a shared relation indexed in both directions. Allow multiple spans per line. Suppress uncertain matches. PDF text layers may aid alignment only. Image-only pages remain unmapped until a geometry method is validated.

Key derived artifacts by input digests, schema and processor versions. A verified paragraph label review adds the matching PDF digest to the text revision. The reader resolves both source artifacts before deciding whether that review applies. A PDF change invalidates its geometry and dependent citation index. A text change invalidates the document model and dependent index. Keep original artifacts for offline reprocessing. Start with bounded local processing and move expensive PDF work off the request thread. Add a separate queue only if measured workloads require it.

## M1 source candidates

The [USPTO XML resources](https://www.uspto.gov/learning-and-resources/xml-resources) describe multiple grant and application formats. Use them to identify schema variants. Documentation alone cannot establish per-document access.

| Candidate to test | Evidence needed |
| --- | --- |
| Official structured grant and application data, including bulk packages | Coverage by era, identifier lookup, download size, authentication, completeness of claims, markup and image references |
| Structured publication HTML from permitted providers, including Google Patents if accessible | Stable section boundaries, fidelity against the published record, access terms and repeatability |
| Official publication PDFs and drawing files or other permitted repositories | Matching edition, page and sheet completeness, latency for recent publications and independent access without viewer scripts |
| Drawing pages extracted from a verified PDF | Reliable sheet boundaries, legibility and ordering. Report separately from direct drawing downloads |

Prefer verified fidelity and repeatable access over convenience. Test fallback paths independently. Do not silently merge conflicting text. Bound redirects to approved hosts, apply timeouts and respect rate limits. Never bypass access controls.

## Technology choices

| Area | Recommendation and tradeoff | Alternative and trigger |
| --- | --- | --- |
| Reader | React with strict TypeScript and Vite suits independent pane state and typed navigation. Use native DOM selection and keep full text mounted to preserve cross-section selection. | Plain TypeScript reduces dependencies if interaction stays simple. Server rendering offers little for a private reader. |
| API | Python and FastAPI keep processors and typed input validation in one service. Keep retrieval callable independently during M1. | Flask is smaller if the contract stays trivial. A Node backend shares frontend types but complicates use of Python processors. |
| PDF geometry | Benchmark pdfplumber first on text-layer pages. Compare PyMuPDF for speed, geometry and rendering if needed. Neither choice establishes accurate printed line numbers by itself. | Evaluate a PDFium binding if extraction or rendering falls short. Review native binaries and their notices first. |
| PDF display | PDF.js provides browser rendering under application control. Test coordinate transforms at multiple zoom levels. | Native browser embedding is simpler but offers less control over highlights and navigation. |
| Persistence | SQLite indexes identities, revisions and processing states. Local files keep large binaries outside transactions. Verify references after interrupted writes. | Consider PostgreSQL and object storage if concurrent writers or multiple hosts become requirements. |
| Tests | Pytest for deterministic parser, adapter, cache and mapping tests. Playwright for real browser selection, clipboard and pane interactions. | Add Vitest for complex pure client logic if browser tests become costly. |

## Licensing and public deployment

[PyMuPDF and MuPDF](https://pymupdf.readthedocs.io/en/latest/about.html) offer AGPL and commercial terms. [AGPLv3 section 13](https://choosealicense.com/licenses/agpl-3.0/) addresses offering corresponding source to remote users of a modified covered program. Review the scope of the combined work before distribution or hosting. Do not assume a service boundary resolves it. If those obligations conflict with the intended release, obtain commercial terms or select a suitable alternative.

[pdfplumber](https://github.com/jsvine/pdfplumber) uses MIT terms and [PDF.js](https://github.com/mozilla/pdf.js) uses Apache-2.0. Before adoption, inventory exact versions, transitive dependencies, bundled workers, fonts and native libraries. Preserve required licenses and notices. Review provider permissions for automated access, caching and republication separately from software licenses.

Keep the local service bound to loopback, validate hosts and origins, and avoid logging reading history unnecessarily. Public deployment needs a separate review of user isolation, retention, access controls, abuse limits and untrusted document processing.

## Review decisions

- Use verified PDF sheets as a fallback for missing or incomplete drawing assets. Record page references and avoid duplicate sheets.
- Generate plain text and sanitized rich HTML from the same selection. Include both in one clipboard operation. Test mathematical formatting in receiving editors, since they may discard markup.
- Use [Folio’s citation and mapping engines](FOLIO.md) with Cited References’s normalized text, local cache and PDF.js viewer. Discover paired column numbers directly in the two numeric header windows of eligible scan pages. Check their sequence, measured gutter marks and correspondence to structured text. Bind the resulting map to the edition and source hashes. See [automatic scan detection](FOLIO.md#automatic-scan-detection). Withhold ambiguous ranges.

- **Older patents.** Apply no date cutoff. Test availability by era in M1. If only the PDF is available, open it and clearly identify missing structured text.
- **Citation availability.** Show verified mappings wherever possible. Track unmapped spans alongside verified mappings. Display a warning when coverage is partial and identify gaps in affected results while keeping verified links active.
- **Open source.** Cited References will always be open source. Evaluate PyMuPDF on technical merit and license compatibility. The project license has yet to be chosen.

## Open engineering questions

- Which document types and years have reliable structured sources and direct drawings?
- Which metadata fields and receiving editors should be included in acceptance tests?
- What latency, cache size and freshness targets fit local use?
- How well does Folio handle scanned pages, and what dependencies and reuse terms accompany it?

### Viewer navigation

[Shared viewer controls](web/src/ViewerControls.tsx) wrap relative steps in the ordered list of figure targets or PDF pages. A second click on the selected last number advances to the first entry. Direct jumps retain validation. PDF clicks advance from the clicked page even when two pages are visible.

### Drawing navigation

[Local detection](patent_reader/figures.py) reads only digest-checked drawing PNGs with the existing Tesseract installation. It tries upright and quarter-turn orientations until it finds isolated, high-confidence figure labels. No recognized text enters the patent document. Cache detections by image digest and algorithm version. The reader skips reviewed single-figure pages and scans remaining sheets sequentially. Reviewed labels are tied to the PDF digest and personal labels to the revision and page. Both outrank detection. Equal-priority duplicates disable the text jump.

Whitespace between printed labels can separate a row or column of drawings. Fit only when the label sets agree and a single partition yields substantial ink in each region. This heuristic can miss a drawing or include extra content. Retain the complete original image for panning and whole-sheet inspection. [Inline links](web/src/figures.tsx) preserve literal text runs for selection, copying and Folio.

### Confirming absent drawing sheets

[The cover check](patent_reader/no_drawings.py) runs only on eligible grants when the scan detector sees a cover, zero candidates and no sheet labels. It uses an isolated cover line, compares two Tesseract segmentation modes and checks identity, claim count and absence of contrary figure evidence against same-edition HTML. Folio's digit templates must verify consecutive printed column pairs on every subsequent scan. This intentionally leaves unusual layouts under review. It never reads the specification or claims through OCR. The empty-result cache key includes the source HTML, PDF and digit font digests and detector version. Existing human reviews remain separately tied to their exact edition and PDF.

### Representative drawing

Use the matching published PDF cover as evidence. The [cover matcher](patent_reader/representative.py) isolates artwork below the front matter by whitespace and compares it to cached drawing PNGs at several scales and orientations using normalized cross-correlation. For short front matter ending between 30% and 37% down the page, a separator must span over 10% of page height and reach below 45% before it qualifies. It uses existing Poppler, Pillow, NumPy and SciPy dependencies, without OCR or additional downloads. A peak below 0.87 or a lead below 0.10 over the second sheet leaves the choice unresolved. These are heuristic thresholds on the development sample. Cache positive and negative results by immutable document revision and matcher version. Discard late results after five seconds so a slow comparison cannot move the reader after navigation begins.

The [drawing pane](web/src/Drawings.tsx) renders the linked or first verified sheet as soon as the final document is available. Cover matching runs independently. A pointer, wheel or keyboard interaction pins the current position. A text jump or linked drawing has priority. Late matches can still mark the appropriate entry without moving the view. If the match is on a different sheet, an untouched pane can load a second image. A failed request is scoped to its sheet.

The first drawing has high fetch priority. Private image requests start during the layout effect with the existing session header. The image consumes the blob URL directly, with cancellation and revocation when replaced. Memoized text and PDF panes avoid rebuilding unrelated content on each recognition update. Context still delivers figure link changes to text references.

The viewer keeps the original sheet at its natural index. A shared sheet needs a unique detected region covering over 80% of the matched artwork to mark a specific figure. Otherwise identify the sheet only. A direct text jump takes priority over pending cover matching.

#### First drawing timing · offline Chrome

On 2026-12-22, compared production build 1be5ca8 with the local change in fresh private tabs, alternating build order. Each tab used the same offline API with saved inputs. Measured from observing the final toolbar in the DOM until two animation frames after the first drawing image loaded. This approximates a paint opportunity and excludes upstream retrieval, initial processing and physical display latency.

| Edition | Baseline (ms) | Candidate (ms) | Initial → final PDF page on candidate |
| --- | ---: | ---: | --- |
| US10927914B2 | 1209 | 37 | 3 → 3 |
| US20260366358A1 | 1035 | 32 | 2 → 5 |
| US20260370164A1 | 1443 | 36 | 2 → 3 |
| US20260383835A1 | 2196 | 43 | 2 → 2 |

All final pages matched the baseline. Median delay fell from 1326 to 36.5 ms. With an immediate synthetic no-match response for both builds, medians were 58 and 35.5 ms. Most of the improvement came from removing the cover wait. The control measures the combined client changes, without isolating the effect of memoization alone. These small loopback samples do not predict hosted latency. See [delayed response tests](web/tests/firstDrawing.spec.ts).

## Hosted mode

[Cloud and invitation design](DEPLOYMENT.md) adds an explicit HTTPS-only application factory. A separate SQLite store handles atomic invitation redemption and anonymous browser sessions. The administrative CLI requires server access. Only the local application lists cached editions. The hosted API retains the v1 privateLibrary flag for compatibility and sends no inventory. The reader uses document fragments for navigation. Regular startup removes only the obsolete privateLibrary and lastEdition browser keys. Explicit personalizations remain local until cleared. Private tabs skip the migration and automatic clipboard writes.

The cache stores one latest UTC day per edition without a visitor identifier. Startup rounds legacy times down in the existing column. Retain documents used today and yesterday to guarantee at least 24 hours of protection despite rounding. Equal dates use edition order for deterministic eviction. The proxy must pass all requests through the hosted access check.

## Processing and monitoring

[The process budget](patent_reader/resources.py) grants two slots in order of arrival among runnable work. Open requests for aliases of the same number serialize and recheck the cache after admission. A private reader serializes its own opens without sharing documents. Ready cache results can return while unrelated work is running. A missing or outdated artifact triggers processing admission before retrieval or normalization. Drawing recognition, Folio, cover matching and fallback page rendering share this budget. Saved analysis is checked before waiting and again under the processor lock. Background rebuilds admit one edition at a time only when the budget is idle. Nested processors reuse the worker’s slot. Cache cleanup retains its separate exclusive storage guard.

The operator-only status response includes a numeric resources object. It retains aggregate counts, elapsed time totals and maximum duration in process memory. Open timing includes queueing. Queued work is transient and has no durable identifier log.

## Hosted administration

The [operator dashboard](DEPLOYMENT.md#administrator-dashboard) is served by the hosted access middleware before reader authentication. Exact HTTPS host and mutation origin checks apply to both. Only a server-side CLI can create a one-time operator link. Its 256-bit random token is replaced atomically with an independent seven-day session using a Secure, HttpOnly, SameSite=Strict host cookie. Store only hashes in a separate SQLite table. The dashboard uses a nonce-based content policy and same-origin calls, with no third-party scripts. It exposes aggregate cache counts and bytes, never the library inventory. Separate reader and operator cookies allow both roles in one browser without either granting the other.

## Private reading sessions

The [private API](LOCAL_API.md#private-tab-api) reuses retrieval, normalization, PDF rendering and Folio with a per-tab memory store and transient SQLite indexes. The server looks up a random token by digest, bound to the visitor in hosted mode. The client uses authenticated fetches and revocable image URLs. No document identifiers enter navigation URLs or page titles. End and page exit request release. A missed exit expires after 30 minutes without requests, with a minute sweep. Work already in progress can finish. Temporary files used by PDF tools are removed on normal completion or handled errors.

## Hosted admission policy

The [Access selector](DEPLOYMENT.md#admission-policy-selector) updates SQLite through the operator-only API. The existing pause flag takes precedence over the saved level. A revision check prevents stale dashboard edits. Policy changes and code invalidation share one transaction. A fresh level 0 visit to the reader root establishes the ordinary browser cookies automatically. Other levels require a server-checked entry step or block admission. Reader APIs and assets continue to require an admitted browser. Administrator authorization is independent.

The entry screen contains only server-generated settings and, for levels 2–3, a random challenge identifier and readable code. SQLite holds their digests and issuance time. A transaction checks the current policy and server time, consumes a matching challenge and issues the usual credentials. Expired codes are unusable and removed when issuing another challenge. No external provider or persistent IP history is involved.

### Pilot safeguards (local Stage A branch)

The hosted dashboard reads a consistent SQLite snapshot with aggregate counts, at most 50 records and a roster version. Inserts, redemptions and deletions advance that version. Routine renewals leave it alone. A confirmed reset checks both roster and policy versions under a write lock, invalidates outstanding codes, selects Level 6 and deletes all reader admissions in one transaction. Already authorized work may finish. Operator authorization stays independent. The dashboard omits last-use times and rounds browser expiration to a UTC date because a precise rolling expiry reveals activity.

[Rolling limits](patent_reader/traffic.py) use bounded queues and monotonic time in the single hosted worker. The only browser key is the existing visitor digest. Events omit IP addresses, editions and content. Expired counters age out on use and on the maintenance poll. New admission attempts share a global allowance because there is no trusted browser identifier yet. Changing profiles can sidestep individual limits, so retain global limits. The [reader](patent_reader/service.py) charges before each HTML or PDF provider invocation, including failures. Private readers use the same callback. Cache hits consume only request and open allowances. Restarts reset counters. Multiple workers would require shared admission budgets.

### Offline Red Book preview

The [Red Book adapter](patent_reader/redbook.py) accepts one local v4 document, a resolved US edition and an ISO publication date. It emits the existing schema 1 tree. The revision includes the processor version, identity, date and digest. No XML markup is interpreted by a web component. The adapter uses the existing lxml dependency with DTD loading, network access and entity resolution disabled. It preserves explicit mixed content, maps each CALS column group to a table, and keeps the outer table and column names for audit. The reader accepts the adapter's restricted MathML spacing attributes.

The [Level 2A replay](redbook_replay.py) is a separate loopback entry point. It checks the frozen manifest and acquisition logs, verifies every saved source against its digest and uses a temporary cache. The regular reader still uses HTML. Only the replay reader retains precomputed XML text while opening verified local PDFs through the existing drawing and Folio processors. The replay uses saved HTML for bibliographic metadata. Private mode retains its existing HTML-only offline path. Automatic upgrades are disabled for this disposable cache. The review build uses a separate static directory so testing does not change the default reader build. No live provider, credential handling, new API schema or hosted configuration is part of this experiment.

### Level 2B local experiment

The [preview](odp_preview.py) stays local. The pilot now shares the [provider](patent_reader/odp_local.py). The preview binds IPv4 loopback, checks host and origin, disables proxy headers and automatic cache upgrades, and uses separate static files and storage. It requests the full anonymous PDF concurrently with ODP number resolution. XML supplies text and bibliography after application, edition and date checks. Missing or unavailable XML permits anonymous HTML fallback. Conflicts withhold the new text. A failed refresh preserves the intact previous edition.

Only HTTPS API calls to api.uspto.gov/api/ carry the in-memory key. Allow one anonymous XML redirect to data.uspto.gov or bulkdata.uspto.gov. Serialize lookups, space authenticated requests by at least one second and cap provider requests at 300 per session including redirects. Suspend on HTTP 401, 403, 429 or server errors. These are local safeguards. No key or temporary locator belongs in manifests or timing logs.

### Level 2C comparison design

Use the Level 2B readers in a terminal process outside the deployment package. Interleave six groups of six public cases, alternating the first route within each group. The panel spans 1836–2026 with 20 previous XML hits and 16 previous misses. It deliberately includes historical and transition years. Its hit rate cannot estimate population coverage.

Measure elapsed server processing from open to result. ODP resolution and anonymous PDF download overlap, so their durations cannot be added. Compare paired complete, identity-matched cold opens by actual source. Report fallback costs and partial outcomes separately. Keep all attempted editions in coverage counts. A single pass cannot establish a stable speed advantage.

### Level 2D offline fidelity decision

Keep XML experimental. The [paired audit](LEVEL_2D.md) found agreement on compact claim text and a measurable loss of approximate table citations. Use the existing Folio verifier, selection and lookup code on separate maps for each tree. Restrict artificial cell separators to diagnostics pending a reversible offset mapping and independent validation.

### Level 2E offline alignment and notation

The [Level 2E comparison](LEVEL_2E.md) uses explicit cells for table word measurements. No synthetic characters enter the document or coordinate system. Share the bounded MathML spacing parser across both sources. Invalidate affected HTML trees using the notation revision and XML trees using redbook-2. Signal missing chemical images with a typed diagnostic and inert marker. Render its notice outside literal text, remove it from reader clipboard formats and warn when the selected range contains one.

### Automatic fallback in the personal local reader

The [fallback engine](patent_reader/odp_reader.py) is shared with the hosted pilot. The paired launcher stays local. It uses the regular reader to process Google HTML in a temporary memory cache with the existing 192 MiB limit. A parallel full PDF request serves both paths. Publish only the chosen edition. A usable cached edition needs no provider request. Private opens use the anonymous fetch function without the fallback provider.

Try ODP for transport failures, block pages without a publication identifier, missing or empty description or claims, and selected structural errors. Keep usable HTML on minor formatting warnings. Reject stated conflicting publication identities and dates. Pin the XML request to an independently resolved edition when available. Verify PDF identity separately. Keep partial assets or the previous usable revision if both sources fail. The reader labels XML fallback even on cached opens. Refresh tests Google again after any cooldown.

Google HTTP 403, 429 and 503 start a process-wide cooldown for regular opens in this reader, at least 60 seconds and longer for a valid Retry-After. During that period eligible misses proceed to ODP without probing Google. This can increase account-associated traffic during an outage. The existing provider request cap, serialization, pacing, pause rules and credential boundaries still apply. This local policy is untested at hosted scale.

The offline trigger replay retained 97 of 100 saved Google records on the primary path. Three historical records lacked usable structure and would have tried ODP. All three were XML misses in Level 1C. No live failure rate can be inferred from this sample.

### Local ODP operations

The [personal operator panel](LOCAL_API.md#local-odp-operator-controls) runs in the fallback process, outside the hosted package. The launcher binds IPv4 loopback before issuing separate random reader and administrator origins under localhost. Each single-use fragment is removed from the address bar before an explicit same-origin exchange. The server serializes redemption and stores only digests of the link and subsequent independent session tokens. Host-only HttpOnly SameSite=Strict cookies isolate roles. The transport is local HTTP. Exact Host, peer and mutation Origin checks remain mandatory. Pairing expires in ten minutes. The four-hour reader and one-hour operator deadlines use monotonic time and never renew on dashboard polling. Administrator logout disables ODP and releases the key. An independent minute poll expires idle private tabs and grants without running cache eviction or reprocessing. Responses disable caching and framing. The web API cannot set or retrieve the ODP key. The credential is supplied only at an explicitly requested hidden Terminal prompt, with core dumps disabled and environment inheritance restricted.

The provider reserves each outbound request after pacing and before transmission. A SQLite transaction charges the UTC hour and day together. The existing provider also enforces its own session cap. No operation refunds a failed attempt. A separate state lock allows the operator to stop a slow lookup without acquiring the network queue lock. Policy changes invalidate the previous generation, including queued lookups. The disable and unload actions work even from a stale page. Re-enabling requires the current generation. This is a local process boundary. Hosted multi-worker coordination, shared secret storage and hosted operator authorization remain separate deployment decisions.

The fallback reader captures the policy generation before waiting for a processing slot. Authorization at dispatch and publication also checks the earlier session deadline. XML, normalized content and PDF work are staged in a bounded memory cache. Publication rechecks the original generation under the same lock as disable, unload and limit changes. A commit that already owns the lock finishes before the stop returns. No network waits or PDF analysis take place inside that lock. Interrupted work and committed recoveries are counted separately from provider verification. No identifiers enter the counters.

### Hosted release safeguards

[Stage C](DEPLOYMENT.md#stage-c-release-checks) pins the viewer and records the isolated Python runtime versions. The full-PDF path stays in use. The reader policy permits inline styles for pane geometry and WebAssembly for the PDF decoders. A hash permits just the existing theme bootstrap to run inline. Admin and admission HTML retain per-response nonces. The journal formatter sacrifices detailed server exception messages for privacy. Reproduce failures with synthetic local data.

Idle expiration is opt-in and uses the existing UTC day per edition. Daily cleanup counts shared object references, including XML, and discards identifiable dependent records alongside idle editions. A pre-write reserve check avoids starting a new blob that already exceeds the available budget. Concurrent writers and external disk use still require headroom. Release rehearsal verifies a disposable archive against its build and tests restored cache behavior with fresh admissions. Real cloud recovery remains a separate exercise.

### Pilot isolation and release integrity

Pilot mode binds a dedicated SQLite store to the exact HTTPS origin at first use. A policy switch alone would leave previously recognized browsers active. The server refuses incompatible stores before pruning them, rejects open admission and exposes the restriction to operators. Existing non-pilot deployments retain their policy. This boundary assumes a trusted operator and protected filesystem.

The package carries SHA-256 hashes for its runtime files. After independent archive verification, the service checks the extracted tree before startup to detect drift, including extra assets from previous builds. The manifest cannot authenticate an archive by itself. Proxy-generated errors and canonical redirects use a separate restrictive header policy so the reader and admin can retain their tailored script policies.

### Hosted pilot fallback integration

The pilot factory connects the shared Google-first reader and controls to the existing operator session and same-origin admission middleware. No client can submit a credential. The separate private reader receives only the anonymous fetch function. The normal cache stores the verified source, normalized text and the existing full PDF. The public manifest exposes the text version and excludes raw XML, locators and account data. An operator stop invalidates queued and staged lookups by generation. The pilot uses the existing single-worker process and one-hour activation windows. See [deployment notes](DEPLOYMENT.md#local-hosted-odp-candidate).

### Hosted automatic fallback

The [automatic candidate](ODP-AUTOMATIC.md) stores a singleton policy beside the existing SQLite counters. The local preview and legacy volatile binding retain their original limits. A separate optional systemd unit isolates decryption failure from application startup. Host encryption avoids external dependencies but a complete snapshot may also contain the host secret. A stopped policy survives missing credentials and restarts. A fresh process revision and explicit automatic-mode consent prevent stale one-hour dialogs from enabling persistent use.

### Offline drawing performance experiment

The hosted reader waits for drawing extraction before returning text. The local `scanned-pages-2` experiment keeps publication and identity checks in place. It sends only eligible running header crops to one Tesseract process per group of up to 12, keeping input order and empty output slots. An unexpected page count or failed batch triggers individual recognition. Small files of up to three pages keep the individual path. Body density is computed only where classification needs it. The normal per-sheet pixel comparison stays in place. The version change triggers local reprocessing of saved drawings on upgrade. Check the one-time CPU cost before rollout.

No added workers, external requests or dependencies. Validate the same labels, page numbers, warnings, image digests and text on Linux before considering deployment. Keep provider latency separate from offline processing measurements.

December 22 local replay against 7ded274 used two grants and four applications. Each run supplied saved HTML and PDF bytes to Reader.open in a fresh temporary cache, with OMP_THREAD_LIMIT=1. The timed interval includes reading back the result and hashing the derived records. Two runs in opposite implementation order took 20.112 and 20.125 seconds total on the baseline, 13.937 and 13.827 seconds on this branch. Per-edition drawing records excluding processor version, text records and status hashes matched across all four passes. These are local results excluding network, browser and citation rendering.

### Drawing batches with automatic ODP fallback

December 22 local integration on faf75f2 retained full PDF downloads and Google-first retrieval. With OMP_THREAD_LIMIT=1, 14 saved HTML/PDF pairs (six grants and eight applications) took 47.833 seconds on the baseline and 33.580 seconds with batching. Each PilotReader.open used a fresh temporary cache and digest-checked inputs supplied from memory. Tesseract launches fell from 211 to 39. All 108 sheet records, text, warnings and statuses matched when excluding the drawing version. Reopens reused the same revisions. Single local passes with concurrent test activity give directional timings only. Network and browser time are excluded.

Five temporary XML/PDF records built with the prior processor were readable before and after offline reprocessing. The complete manifests matched after excluding revision and drawing version. Prior revisions remained readable. The five rebuilds took 13.31 seconds total locally. The [cache regression](test_odp_fallback.py) also checks idempotence and zero retrievals. Before deployment, repeat comparisons with the Linux OCR build and measure resource use during the one-time cache upgrade.

### Reader text compression

Compress text on demand at gzip level 4 to avoid extra cache versions and cover private reads. Use a worker for the large preview. Flush the preview immediately, then store subsequent records as uncompressed DEFLATE blocks in the same gzip member. This keeps one-use tickets outside the compression dictionary and lets browsers decode records incrementally. Leave binary assets and unrelated endpoints alone. Measure encoding overhead on fast connections alongside transfer savings.

### Progressive text on uncached opens

The [v1 open contract](LOCAL_API.md) supports a progressive response with two records by default. A request-scoped callback sends a provisional Google tree only after a unique edition match, a valid publication date and the existing usable-text check. The same worker continues under the original job limits, admission and fetch accounting. The preview has no revision URL. Private tabs use their existing memory-only reader. Authenticated XML still goes through the existing policy and publication checks before release. Offline reads, cache hits, retries and refreshes use the ordinary response.

The processor reuses the provisional normalization only if its edition and text version still match after PDF verification. Digest-specific corrections and paragraph checks still apply. The browser can reuse the tree if the final text digest matches. Otherwise it fetches the revision-specific text. One workspace renders both frames. The preview carries the validated bibliography so that the heading and abstract occupy their final positions. Section navigation is available immediately. Reserve space for drawing sheets and disabled controls. Activate copy tools, drawing links, PDF-dependent labels and citations only after verification. Keep the text pane mounted so that user changes to font size, pane widths and visible panes persist. Preserve a matching visible block where possible and honor explicit deep links first. A disconnected client may leave the bounded open to finish under normal cache policy. Only final revisions have durable asset URLs.

### Early verified PDF

An opt-in intermediate frame lets the browser load a verified full PDF during drawing extraction. This avoids blocking the manifest behind a large inline transfer or publishing partial cache revisions. The worker offers the same immutable bytes used for sheet processing. The single-process API keeps a reference only during the open, indexed by a random one-use ticket and bound to the admitted owner and exact reader instance. The normal guard and session check run on the separate GET. The ticket never enters the URL. A future multi-worker deployment would require routing to the same worker or skipping this optimization.

The reader preloads the PDF through the usual PDF.js viewer, preserves the running task and viewport for a matching final digest, and retries a missed early request with the final asset. The early viewer omits original-file links and server page fallback until durable URLs arrive. A failed stream drops the viewer. Text verification, figure detection, citations, ODP policy and atomic publication remain independent of the offer.

December 22 local replay on the drawing optimization used five saved HTML/PDF pairs supplied from memory. First server frames took 46–209 ms and the final manifests took 1.27–5.08 seconds. All five final text digests matched saved references. US20260100000A1 needed different final text. The pilot reader made zero ODP requests.

Direct headless Chrome on loopback measured form submission through two animation frames after the first claim entered the DOM. US12500000B2 took 141 ms for provisional text and 2,810 ms for the final workspace. US20040000001A1 took 511 and 3,295 ms. US20260100000A1 took 266 and 10,819 ms. These are single runs excluding upstream latency, proxy buffering and subsequent PDF rendering. A separate run with Playwright request interception and a different harness took 4.60–8.36 seconds for provisional text. Timing is sensitive to the harness and machine load. Verify the first frame reaches a browser through the staging proxy while the PDF is delayed before deployment.

### Reuse PDF scans within one open

The reader and offline rebuild share a processing scope. For A1 and A9 applications with HTML, PDF and the digit font, the drawing extractor retains the page-numbered Poppler files and image inventory until text processing finishes. An exit stack removes them on success or exception. This extends the lifetime of temporary disk usage without adding persistent cache entries or keeping decoded pages in memory.

Printed paragraph verification checks the PDF digest, dimensions, page order, rotation, boxes, resolution and complete label sequence independently. Missing or damaged scans allow standalone extraction. Unsupported geometry leaves labels provisional. A cache hit needs no shared files.

During XML fallback, verify the PDF again against the exact edition and XML date. Only reuse matching, intact, warning-free drawing sheets from the same request. Skip empty results and HTML-dependent unnumbered sheets. Preserve publication gating and normal drawing version checks. Output formats and algorithm versions stay unchanged. The offline upgrade signature still detects the service code change.

#### Local replay against 28034c8

Two fresh-cache runs per checkout in opposite order used the progressive pilot reader, saved digest-checked HTML and full PDFs, an offline provider stub and one OpenMP/OpenBLAS thread. The first comparison overlapped other tests. Times are summed seconds to final manifest, excluding network and browser work.

| Sample | Baseline first | Candidate second | Candidate first | Baseline second |
| --- | ---: | ---: | ---: | ---: |
| Eight applications needing printed checks | 86.734 | 75.086 | 73.683 | 77.211 |
| Four controls | 19.106 | 23.112 | 19.577 | 15.989 |
| All twelve | 105.840 | 98.198 | 93.260 | 93.200 |

The eight 2026 US A1 publications (0100000, 0366358, 0370164, 0384463, 0383835, 0385981, 0380870, 0382349) used eight extraction processes instead of 26 and eight image inventories instead of 16 per run. Controls US12500000B2, US20010000001A1, US20040000001A1 and US20260380856A1 kept the same counts. All saved records, previews, final manifests and 146 sheet hashes matched. Warm reopens launched no pdfimages processes. Mean preview latency rose from 241 to 312 ms across both runs. The changes apply after preview emission. Treat slower control and preview timings as unresolved variance and recheck in isolated Linux staging before rollout.

A separate offline Google failure with saved US12500000B2 XML and PDF reduced drawing extractions from two to one and elapsed time from 9.724 to 5.226 seconds. The final manifest matched. This single sample excludes provider latency.

### Concurrent anonymous retrieval

On an online cache miss, Reader starts one anonymous PDF fetch inside the existing open job. The public print URL uses the normalized number, so it can start before HTML resolves the kind code. The request thread fetches and inspects HTML, emits eligible provisional text, then consumes the PDF result. It verifies the full PDF against the resolved identity and applicable date before offering it. Both failures retain independent artifact handling. A conflicting PDF cannot issue an early offer.

Reserve the HTML and PDF together under the rolling traffic lock before starting either request. Each counts as one event. Reject an incomplete reservation without spending either allowance. Retry-After covers enough expirations in both the browser and global windows. A PDF-only repair or an individual ODP call consumes one slot. The worker joins before the open job exits, including on errors. No worker receives request callbacks or writes to storage. Private opens use the ordinary anonymous fetch function and tab memory. Hosted fallback already owns a PDF future, so its inner reader disables parallel fetch. Existing records retain selective repair and refresh behavior. No new cache format, provider or browser transfer protocol.

### Reference numerals

The browser matches complete bold numeric tokens with an optional letter in verified descriptions. It also recognizes plain text after matching source callouts and common part names, following adjacent lists and excluding likely measurements. It keeps the selection out of links, storage and requests. The existing protected drawing endpoint handles on-demand sheet recognition with a distinct version in the drawing cache. Only verified drawing PNGs enter this process. The second numeral cache version compares two scales when available. Overlapping readings must agree. This costs extra processing on first use and can omit a real label if the two readings conflict. Scan serially starting on the displayed sheet and stop requesting more on clear. Overlay candidates within the same rotated image container so clipping and zoom apply to both. These coordinates never feed citations or source text.

### Family navigation

Parse the current revision’s saved HTML on drawer expansion, without a manifest migration, additional provider requests or prefetch of relatives. Require agreement between source publication text and link. Keep explicit parent and child tables distinct from wider family listings and from the independently extracted cross-reference tree. Private navigation uses the existing session and never serializes destinations to browser history.

For a single conflicting continuation, compare the opening description statement with the linked parent serial. Suppress the disputed link and report the conflict. Promote a unique family publication only when its exact serial, edition and link also agree with a unique priority row. The direct relationship comes from the specification.

### Phase B · European publication replay

[epo_preview.py](epo_preview.py) starts an isolated reader with a new temporary cache and no download implementation. The [catalog](evidence/epo-preview.json) pins the Phase A XML, visually checked PDF covers, available packages, image counts and counts of corroborated printed paragraph labels. Only hashes and counts accompany the IDs and dates in Git. Rebuild from these exact inputs on startup. The offline snapshot hook copies a single record into private memory. No scheduled US reprocessing, mail configuration or provider accounts are needed.

[The adapter](patent_reader/epo.py) checks both publication attributes and B100 fields against the catalog. Application filenames cannot establish edition identity. Normalize English sections via the existing XML tree builder. B731 names are proprietors at publication. B871 supplies a related WO number without a verified kind. Keep the EP identity even when only bibliography is present.

Require pinned archive bytes, bounded in-memory members and matching XML/PDF hashes before decoding referenced TIFF or PNG images. Standalone drawing ordinals occupy the existing sheet key. They have no PDF page mapping. Keep their captions and targets independent of PDF pages. Reuse the existing claims, navigation, figures and copy UI. Folio's US printed-column assumptions and cover matching are unverified for EP, so disable those paths. An XML number and a text match cannot establish citation geometry.

The 1980s examples lack corroborated printed paragraph labels. On EP0066899B1 page 5, claim 1 continues into column 8 through “thereafter being removed.” The XML splits that claim at “characterized by” and supplies five printed numbers for six blocks. Join only for the reviewed pair. EP0143580A1 has no drawing sheets across its 17 reviewed PDF pages, including the search report. Any new digest needs a fresh review.

### Live European publications

The dedicated [local entry point](epo_live.py) binds to 127.0.0.1. Hosted startup rejects the EP reader. Use the [publication service](https://www.epo.org/en/searching-for-patents/data/web-services/publication-server) and its [REST format](https://data.epo.org/publication-server/doc/EPS%20REST%20services.pdf) anonymously. Build the endpoint from validated digits and kind only. Disable redirects, inherited proxy settings and ambient credentials. Request the combined ZIP first. A missing package can fall back to XML and an independent PDF request. A package with XML only can be a valid Euro-PCT bibliographic reference. Do not silently substitute a WO document.

Verify XML publication fields against the requested identifier and cross-check the publication date against B100. Require a matching reviewed PDF hash and date or match cover fields 11 and 43/45 from the PDF text layer. Withhold unresolved PDFs and conflicting package artwork. No OCR of specification or claims. Only exact reviewed pairs receive the Phase B paragraph labels and split-claim repair. Use the publication language for the text and claims. Printed citation coordinates remain disabled.

The [transfer budget](patent_reader/epo_transport.py) is shared by regular and private opens. A single local process serializes transfers and spaces starts by one second. SQLite transactions limit requests to 30 per rolling minute and charge up to 4,000,000,000 bytes per rolling seven days. Reserve 64 MiB before each attempt and settle successful requests to actual received bytes. Incomplete attempts are conservatively charged. Keep cooldowns for HTTP 403, 429 and 503 across restarts and honor Retry-After. Only start and expiry times, sizes and cooldowns are recorded. This reader cannot account for other clients using the same IP. Leave headroom under the current 5 GB EPO policy.

Cache checked XML, derived text, verified PDFs and rendered sheets by digest. Check every referenced blob before serving a cache hit. Serialize misses by publication and check again before downloading. Keep previous revisions when an update loses an asset or changes publication date. Private sessions build an independent memory cache. Do not enable the US cache upgrade worker or mail transport here.

### WO retrieval in the loopback reader

Only wo_live.py advertises woEnabled. It uses anonymous Google Patents HTML and the matching PDF on patentimages.storage.googleapis.com. No PATENTSCOPE automation or account is involved. Requests use fixed HTTPS origins, reject redirects and bypass environment credentials. The EPO and Google clients use independent transfer ledgers. Private opens share the rate limiter and retain document bytes only in memory.

An EP link submits related_ep with the source edition and revision. Reparse that exact EPO XML and compare B871 number and date and B861 application with the WO metadata. A request-local check covers both fresh retrieval and cache hits, including private reads. Publish the WO independently. A failed check never replaces the EP record.

Normalize Google electronic sections separately from US rules. Keep original HTML, identify source OCR or machine translation and retain diagnostics. Verify reviewed PDF hashes or check the number, kind and date from the top fifth of the cover with Poppler and Tesseract. Never recognize specification or claim text from PDF pixels. Exact matches in evidence/wo-sheets.json retain the reviewed page intervals. Other verified PDFs use the margin checks below. An unsupported layout leaves the whole verified PDF accessible.

### WO drawing margins

For unreviewed PDFs, inspect the last 12 pages and extend backwards in batches when numbering reaches the start of the window. Limit the search to 72 pages, the first two pages excluded. Use Poppler grayscale rasters and recognize only compact central margin candidates with Tesseract restricted to digits, slashes and dashes. Retry unclear readings with alternative contrast and aspect ratios. For up to two unresolved positions in an otherwise supported run, reread at double resolution. All processing stays in memory.

Require a unique sequence of 2–64 consecutive sheets with every ordinal and denominator observed in a consistent margin. Allow up to eight trailing pages for search material. Decline ambiguous runs and isolated fractions. The method checks numbering and cannot establish the semantics of every illustration. Publish the group only after every page renders, with an 80 MiB image budget. Cache the detector version and PDF digest even when no sequence qualifies. A transient failure leaves the prior revision available for another attempt. Reuse verified cached bytes on open without contacting a provider. The validation manifest is used exclusively by tests.

### Main local reader with three publication authorities

The default loopback API constructs CombinedReader. It delegates US work to the existing Reader and EP/WO work to InternationalReader with the same revision store. Each adapter validates input, constructs fixed provider URLs and enforces its own source policy. EP and WO transfers keep separate ledgers in the cache directory. The regular cache guard protects international reads and writes from concurrent eviction. The US rebuild worker skips international editions. WO drawing upgrades still use their own processor checks on open.

One private tab can change authorities. A successful open atomically replaces the previous memory cache. An online private open uses the provider directly and an offline private open seeds from an existing revision. The EP-to-WO action verifies the relationship against the active cache before swapping. Offline opens force cache-only mode for EP and WO, including retries. The existing local preview entry points retain their narrower coverage. The hosted factory wraps the validated US reader only after the existing access and fallback checks. Directly pairing a local preview with hosted access remains forbidden.

### Hosted international requests

The wrapper delegates regular US calls to the configured US reader, preserving the pilot controls. Online private US opens use only the anonymous fetch client. International clients share provider ledgers across regular and private opens. A request-scoped callback reserves one site and browser fetch before each international transport attempt, including package fallbacks and PDF requests. This reservation precedes the provider ledger check, so a provider cooldown may consume a hosted attempt. Cache hits consume the open allowance only. Context reset runs on success and failure.

Hosted limits return HTTP 429 with Retry-After. A hosted denial during WO PDF retrieval cannot publish a partial revision. A provider-only PDF cooldown retains the existing text-only behavior. Related opens use the regular or private EP revision, with publication number, date and PCT checks before use. The hosted library advertises capability without revealing cached document IDs.

## Offline validation

[Document validation](DOCUMENT_VALIDATION.md) freezes verified objects into a private run directory. Separate workers use a saved-input adapter and independent caches. The browser checks intercept requests locally. This design spends extra disk space to isolate failures and prevent validation from changing reader data or sending mail.

### Grant notices in the scan map

The optional notices field records physical page, type and evidence. Folio checks at most the last four unverified pages after the final mapped column. Only the heading band is examined for a notice, matching patent number and supporting cues. A manually reviewed exception requires the edition, exact PDF digest and page. Detector changes invalidate derived maps. Missing tools or ambiguous evidence leave the original warning in place. Keeping notice pages in unknownPages protects citation boundaries. The reader distinguishes them from unresolved pages without assigning line numbers.

### Inline chemical images

The reader joins the original US Google HTML to normalized nodes by source path without rewriting immutable text revisions. Under the existing regular and private document routes, GET chemistry/index returns source paths, tokens, dimensions and optional reviewed PDF pages. POST chemistry/{token} resolves the token against that exact edition and revision. Browser requests carry no external URL. Both routes use the existing admission and cache guards.

Require matching publication and file identity, a canonical Google image path and matching anchor, bounded dimensions, a single grayscale or monochrome PNG at the declared 300 dpi dimensions and successful decoding. Re-encode pixels without source metadata. The one-second minimum between starts and single transfer lock apply per application process. Hosted misses also consume a fetch allowance. A denial stops the reader queue and suppresses further uncached transfers for that HTML digest in the same cache for up to a day. Throttling pauses the process for an hour. These controls reset on restart. Successful derivatives use the source digest, dimensions, URL digest and validator version. Cleanup and eviction account for them with figure data. Private assets remain in the session's memory budget.

Do not infer exact coordinates from layout or size alone. On the two studied scans a single asset can span two printed pages and different structures can have nearly identical dimensions. Page links require an audited HTML and PDF digest pair. Placeholder and navigation labels contribute no DOM text to Folio.

### US no-sheet verification

Printed sheet labels take priority over density. A sparse page can be excluded as front matter or specification only with independent positive evidence. For grants, verify the edition, claim count and isolated printed no-drawings declaration on the cover or its continuation. Require sequential front-page headers followed by uninterrupted paired columns starting at 1. For A1 applications, require initial printed paragraph markers on PDF page 2, a matching publication header repeated on every body page and independently recognized consecutive page numbers starting at 1. Only header and declaration bands are read. Source figure evidence vetoes absence. Include the source, detector version and relevant fonts in cached decisions, including unresolved candidates.

### Chemical PDF excerpts

The chemistry index advertises reviewed region availability and the last source page. GET /v1/documents/{edition}/{revision}/chemistry/{token}/pdf and its private counterpart use the protected document cache. Only a catalogued asset with reviewed HTML and PDF digests can select regions. Callers cannot supply coordinates. Render the existing scan at fixed scale, reject blank or edge-touching fragments and stack fragments in reading order with white space. Serialize rendering and retain up to 16 excerpts per cache in memory. A provider denial still stops upstream requests. The local excerpt does not change text, citation offsets, clipboard omissions or review state.

### Automatic claim image suggestions

Only request localization after a primary image fails. The chemistry index marks eligible assets with locate. The protected excerpt endpoint returns a suggested page in X-Chemistry-Candidate-Page only for automatic crops. A missing or malformed page leaves the placeholder. Reviewed positions have priority. Keep the candidate indicator outside selectable text.

Work backwards from the closing five marks of a US portrait scan. Compare isolated ink groups in column order against a consecutive sequence of claim images, using source dimensions, ink density, occupied rows and the amount of prose between groups. Stop at a conflict. This heuristic measures layout and never recognizes claim text. The initial search covered four trailing pages and 24 targets. The 64 MiB PDF limit and 2560 by 3300 scan layout still apply. Cache both hits and misses by exact HTML and PDF digest inside the session. Region lookup cannot accept client coordinates.

Offline replay with both location tables disabled proposed 21 images in six of nine editions. The two repeated resist formulas and the sensor matched their independently reviewed pages. Other checks used saved images and printed formula labels. No automatic match was returned for US12286443B2, US20200369669A1 or US20260382516A1. These are development fixtures, not a general accuracy estimate. Run test_chemical_locations.py with CHEMICAL_PDF_CACHE pointing to a disposable cache copy.

### Claim images before Certificates of Correction

A grant can end with up to four contiguous certificates totaling at most 12 physical pages. Check the centered header band in memory using the existing grant notice identity rules. A 2550 by 3300 notice may follow a 2560 by 3300 scan. Keep the claim page size and terminal marks. Stop on an unknown attachment, disclaimer, conflicting identity or missing claim terminator. No document pixels, citation numbers or claim text are changed.

Automatic excerpts expose the first certificate through X-Chemistry-Correction-Page alongside the original candidate page. Display an as-issued warning and a separate certificate button. Do not infer the effect of a correction from its heading. In US11905292B2 the certificate on physical page 82 specifically changes claim 62, so the page 80 scan alone is insufficient. The link and warning add no characters to selectable text.

### Two-part chemical image suggestions

For the supported US scan geometry, measure the centered continuation line from its position, dimensions and ink distribution. A split requires one isolated source image, trailing prose agreement and two adjacent sparse blocks crossing either the left-to-right column boundary or the right-to-next-left page boundary. Reject additional continuations, implausible combined heights, missing cues or competing source images. Allow tall source images only for this check. Preserve the full column alignment and the printed continuation line. The existing renderer rejects an entire suggestion if any part is blank or clipped.

The protected PNG response includes X-Chemistry-Continuation-Page for a split. Equal first and last pages indicate two columns. Consecutive pages get a separate continuation button. Automatic matches still require verification. The former single-region offline helper omits multipart suggestions. Use scan for full results.

### Earlier chemistry suggestions

Search up to 13 portrait pages ending at the verified claim terminator, excluding the cover and up to four verified certificates (12 sheets total). Bound source work to 128 eligible targets within the last 70,000 normalized characters. The wider search can add latency on a first failed image request. The session retains the resulting map.

Keep the continuous claim suffix first. After a break or in the description, restart only with adjacent isolated diagrams of distinct dimensions in one section. Compare intervening and remaining printed prose ink with source character counts to distinguish repeated examples. Reject conflicting assignments in either direction, continued fragments and crossings with established matches. This is a layout heuristic. Matching pixels and printed page numbers in the replay do not establish chemical identity.

On the 24 saved editions, 209 suggestions across 19 documents included 115 additional claim images and six description images. The remaining five documents produced no suggestions. Keep this set for regression checks and use separate data for estimating accuracy.

### Full-width application claims

Before splitting the scan into columns, find sparse isolated bands with ink crossing the entire gutter. A short upper-right label separated by a small gap is part of the band. Keep the original pixels and the same blank-edge check as for other suggestions. Only consider a standalone claim image with surrounding text and a supported footprint. A wide image remains a barrier for the column algorithms.

Measure dense rows in each column separately to estimate remaining prose. Reject competing matches, conflicts with printed order and overlaps with existing crops. Thresholds are specific to the current scan resolution and may miss other typesetting. The five checked examples are regression fixtures. Grouped images, wide grant images and wide continuations remain outside this rule.

### Numbered Certificates of Correction

The chemistry scan walks backward from the last PDF page. A numbered certificate must start this walk on its declared last sheet. Each preceding header must match the expected index, total, grant number and kind until the main heading on sheet one. A claim terminator cannot end an unfinished sequence. Legacy unnumbered single notices still require the main heading and identity. Check only header bands. When a serif one reads as a bar, require an independent numeric reading of the printed counter.

The notice list verifies each numbered sequence against consecutive unmapped pages and links its first page once. Preserve the original scan, as-issued warning and correction link. On US12084453B2 the two suggested claim 49 diagrams are on PDF page 111. The certificate runs from pages 114 through 120 and includes a claim 48 diagram correction. Do not infer which other formulas are affected.

### Short opening fragments in grants

A short opening piece can fall below the normal minimum size for a split. For this case only, inspect the last 161 pixel columns of the isolated band at the bottom of the right column at 3300-pixel page height. Require a thin stroke with alternating slopes, allowing one pixel of scan noise within a slice. Check the next physical page for the centered continuation mark, a large sparse diagram, compatible source dimensions and trailing prose. Reuse the standard two-crop renderer with its blank-edge checks. Keep the printed break visible and never infer connectivity.

The reference case is US12780867B2 claim 1 on physical pages 117 and 118. The smaller band is 249 by 38 pixels. Other stroke shapes and longer sequences remain unsupported by this rule.

### Grouped structures in grant claims

The last two adjacent chemistry elements in one claim may represent a list across a right-to-left page break. Treat them as a pair outside single-image alignment. Compare the source dimensions with a compact stack of similar diagrams at the bottom of the right column and a continued pair in the next left column. Require a centered separator, compatible changes in vertical spacing, an unambiguous width assignment, matching trailing prose and a verified claim terminator. Keep the original pixels, including the separator, in two page-specific crops.

US11459333B2 claim 20 has three structures on PDF page 31 and two on page 32. Two suggestions represent the five structures. These remain possible matches. Other group layouts, including full-width lists, need independent evidence.

### Older grant image filenames

Only the basename matcher admits an alternate spelling of a shorter US grant number, padded on the left to eight digits. Retain the source URL verbatim, the exact edition check, the host and directory allowlist, matching link and image URLs, and all token and dimension checks. Never probe alternate URLs. Filename eligibility alone gives no evidence for a PDF location.

### Tall lists of chemical structures

A source image can contain several diagrams and a printed column can cross a source image boundary. Within the existing terminal-page scan, measure individual rows of ink separately from the ordinary single-structure matcher. Require adjacent images under one claim parent, an opening prose boundary, consistent caption use, consecutive columns and agreement with trailing prose. A bounded dynamic program checks all divisions of two to eight diagrams per source image across two to twelve images. Discard competing paths to the same endpoint. Use maximum width and summed ink-band heights to tolerate changing print spacing. Preserve the intervening whitespace within each column and assemble at most three fragments across two pages per suggestion.

These are geometric suggestions. The detector does not compare molecular identity. Wide lists, long trailing passages and unresolved grant attachments remain outside this path. No new source downloads or persistent cache formats are involved.

### Print spacing within paired claim diagrams

Run the spacing fallback only for applications without existing suggestions. Require two distinct compact two-row illustrations after a size-matched anchor in one column, consistent alignment, source adjacency and intervening prose. A repeated source size in the preceding column can have a larger gap only when both components independently agree in width, height, ink and order. Use original printed bounds for the crop. These checks do not establish chemical identity. General dimension tolerances remain unchanged.

### Linux print recognition

When a resized certificate counter loses its final number, retry at native resolution only if the first number agrees with the heading. Require the complete numeric counter to corroborate any ambiguous bars. Retain exact edition and consecutive attachment checks.

For Liberation Serif application page numbers, compare smoothed stroke placement, require separation from other digits and capital I, and check the upper flag of a one. The expected position is never an input to classification. Retain full sequence, repeated header and paragraph evidence. Version no-drawings-3 invalidates prior absence assessments.

### Adaptive full PDF retrieval and chemistry

On a cold open the anonymous US reader reserves two transfers. The observed July 2025 boundaries (grant 12369503, application 20250241218) select the first request only. Later numbers go directly to the public PDF service alongside HTML. Earlier eligible numbers try one edition-specific Google link from verified HTML, followed by a separately charged USPTO request if rejected. Existing valid PDFs remain cached. Text-only records can recover via their saved HTML without another text lookup. Private caches stay in memory. PDF and HTML hashes retain their actual provenance.

The server checks every page box and scan inventory before accepting a scaled scan. Folio offsets the printed line coordinates for clipped margins and the browser checks the PDF.js image placement before displaying those coordinates. Publication-specific evidence stays tied to reviewed bytes. For US11597701B2 all 204 decoded page images matched in order across the saved Google and USPTO copies. The two exact file hashes are approved separately. Claim links require an identical parsed claims subtree, including image IDs and URLs. No other PDF inherits these links by filename, page count or edition alone.

### Finding the first printed page of a chemical image

The reader searches only between neighboring mapped text positions in the same grant. It keeps up to 17 reduced scan previews per open PDF in memory. It separates stacked diagrams at blank horizontal bands and uses foreground contrast to shortlist offsets for normalized correlation. A second comparison checks missing and extra strokes at twice the resolution. For a group, require evidence for the fragments in printed order on one page or neighboring pages. Rank distinct starting pages and abstain when there is insufficient agreement or separation. These are suggested locations, never a confirmation of chemical identity. No image or text is sent for matching.

### Caption and order evidence for chemical images

The browser detects isolated right-aligned caption bands in the source PNG. It searches stacked diagrams in printed sequence and reports the first page. No OCR or inferred numbering is used. For a single-caption image that meets the visual minimum but lacks a clear lead, compare up to six adjacent structures on each side within the same section and mapped page window. Use decoded images or revision-scoped cache-only reads with session isolation. Keep all near-tied placements until both sides agree on a single page. Check the selected placement against a small native-resolution PDF crop using smoothed caption pixel similarity. This comparison corroborates order and never selects a page by caption alone.

The matching canvases request CPU readback before rendering. This keeps browser GPU image scaling from changing stroke masks during comparisons. The on-screen PDF renderer remains independent.

### Grant notice spans

Folio stores an optional inclusive endPage for a single notice. Only consecutive unmapped pages after the last printed column qualify. A numbered correction requires agreement across all sheets. For omitted or fused patent rows, verify the identity at another resolution and independently check the counter. Older inset counters require a separate crop. Review certificates require adjacent headers with matching patent number, J code and issue date plus a PGR trial identifier. Only headers are examined. This supports the observed two-page format, without deciding legal status. Changes to grant_notices.py already invalidate the derived map.

### Unnumbered US drawing pages

Before accepting density candidates for an identified cover without sheet labels, the layout check can establish absence, identify a single grant sheet, or leave the original candidates under review. A grant requires a matching claim count and cover declaration, numbered front matter, and consecutive column pairs. For absence, a correction suffix must be verified in full by the grant notice detector. For applications, independently read both the running header and printed counter when the page width changes to 2550 pixels, even when the digit template recognizes the counter. A legible conflicting counter always vetoes absence.

A single application diagram with no detected caption requires corroboration from the dated publication header, following paragraph labels, repeated references to figure 1, visible ink and exactly the expected cover and sheet image names. Conflicting detected labels veto this fallback. Drawing versions include source identity for unnumbered sheets. Changes to these verification rules or their notice dependencies must invalidate those versions.

### US application pagination

The drawing scan already visits the running headers and centered counters of applications without labeled sheets. The reader accepts a single interior jump of two in the printed numbers only after two header-counter readings on each side agree with the template recognition. The following counter must continue the offset through the last page. Reject repeated numbers, reversals, larger or repeated gaps, and conflicting headers. A caller that cannot retain the diagnostic gets no confirmation of absence for a discontinuous sequence.

The cached drawing analysis owns this evidence so it expires with its source and processing version. The v1 manifest exposes the evidence on the PDF, which stays readable with review status. The reader uses the existing full-page navigation path and preserves the printed numbers verbatim. Neither a jump nor continuous table entries establish whether any content was omitted.

Generic sentences and explicit citations to another US, EP or WO publication are excluded only from the drawing-reference check. Structured figures, image inventories and remaining local references still veto absence. A disambiguated duplicate claim can coexist with a verified page inventory. The independent text processor retains its numbering warning.

Version 6 also checks raised counters when font recognition abstains. On a same-size scan the publication header must match the first body page byte for byte. Require the expected number of isolated digit shapes, raised placement and two exact reads of the cropped counter. With a narrower scan, require the same decoded publication header and two exact counter readings. Do not override an explicit mismatch or infer a missing digit. Only the affected drawing analysis version changes.

## Multi-reference opening

Parse pasted text entirely in the browser. Pass only selected publication identifiers through normal reader opening, with independent verification and existing rate limits. Never resolve an application serial or shorthand into a guessed publication. Request windows synchronously in the click handler, detach the opener and stop at the first blocked popup so a retry skips earlier successes. Browser preferences determine final placement. Private child readers start separate sessions and receive the identifier through a short-lived random BroadcastChannel, keeping private numbers out of URLs and storage.

### Reviewing suspected OCR errors

The browser recognizes bounded substitutions in explicitly identified US citations with a complete number and compatible kind. It records the matched source after typography and label normalization, associates it with the proposed spelling by position and gives independent clean citations precedence. Separate checkbox state prevents bulk selection or a previous paste from authorizing a correction. No source text is sent for interpretation.

### Private batch admission

POST /v1/private reports the per-reader session ceiling in sessionLimit. Older responses default to two. Only the server knows current availability and enforces both the visitor and total limits. The dialog budgets one slot for itself. Each sibling acknowledges receipt of a validated identifier over its one-use channel after admission. This confirms transfer only. Retrieval and any document errors belong to that reader. A refusal, timeout or blocked popup leaves the selection pending. No retry runs without a user gesture. Hidden drafts live only in the original reader and are discarded on session expiry or navigation away.

### US application serials

Match slash-form input separately from grant and publication normalization. The bundled public index contains filing identifiers from the 165-document public validation sample and the two individually verified publications for 18/680,514. Generate it with build_application_index.py using reviewed public manifest paths or HTML named by exact edition. Exclude conflicting serials for the same publication. Keep private histories and raw documents out of the index.

Only the single-user local reader supplements the index with latest cached filing metadata. Private and hosted readers can use the public index and same-filing links in the open document. Require an explicit choice. A manual Google Patents link is available only in regular online mode.

### Local public filing catalog

The offline builder joins validated PatentsView mappings through 2025 with 2026 weekly records. Keep provenance, exclude withdrawn rows and unsupported kinds, and reject conflicting edition assignments before atomic replacement. The separate September 22 source lacks independent withdrawal reconciliation. A local capability selects the public catalog in both tab modes, independent of history. Hosted readers opt in with an absolute catalog path. Unconfigured hosted readers retain their prior behavior.

Build subsequent versions offline from an immutable snapshot. Check each publication stream independently for missing weeks and require a higher revision to replace a release. Reconcile the report, withdrawal list, document list and XML. Record source hashes for replay detection. Source authenticity still depends on obtaining trusted archives. Keep the updater outside the serving process. Each lookup resolves the active symlink and opens one read-only database, so old requests can finish across an atomic switch.

Local GitHub reports use a separate private repository pinned by owner, name and numeric ID. One local writer holds the existing quota lock across lookup and write. List issues directly, including closed items, to reconcile a lost creation response without relying on search indexing. A marker identifies equivalent reports across restarts. Preserve the first example and update the count. Counts measure accepted submissions, not unique people. An uncertain update retried by the reader may increment twice. Never fall back to email on a GitHub error. Before adding another writer, centralize delivery or coordinate writes across hosts.

Live validation showed delayed GitHub issue listing. Persist only the repository ID, report fingerprint, issue number and timestamp in local SQLite under the quota lock. Use direct issue reads for repeats. After uncertain creation, reconcile against all states and block another create for two minutes if the issue is still absent. Longer upstream delays remain a duplicate risk.

Hosted reports have separate fingerprints and a dedicated encrypted credential. Use the existing report limits, including per-browser limits and a manual reserve. Keep automatic reporting disabled offline and in private sessions. Preserve draft and clipboard recovery if delivery is unavailable.
