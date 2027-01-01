# Implementation roadmap

Documentation review precedes engineering. Each milestone ends with reproducible evidence for the [requirements](SPEC.md). Sample sizes and thresholds below are proposed review targets. M1 repeat checks remain open while work on saved documents proceeds.

## M1 — Validate automated retrieval (R1–R3, R6)

**In progress.** [Pass one findings and remaining checks](RETRIEVAL.md). Automatic drawing extraction matched all 208 manually identified sheets on the development sample. Five records require review under the detector rules. On [50 unseen grants](RETRIEVAL.md#independent-drawing-test--50-additional-us-grants), 46 matched exactly. After [drawing fixes](RETRIEVAL.md#drawing-fixes-and-regression-results), all 74 reference sets match. Validate on new documents. The [structured text audit](RETRIEVAL.md#structured-text-audit) identified grouped cancelled claims and list-based paragraph labels. The [text fidelity review](RETRIEVAL.md#text-fidelity-review--24-records) covers sampled equations, tables, chemical notation, paragraph markers and claim boundaries. The [XML investigation](XML.md) verified two third-party samples and identified a correction certificate affecting a claim. Local Level 1C supplied 79 XML snapshots for offline replay. Live reader integration remains deferred. The [first passage comparison](RETRIEVAL.md#passage-comparison--december-12-snapshot) matched 68 of 72 excerpts. Four historical grants lack structured claims, including two with failed passage checks. Retain these gaps in the report and repeat retrieval on two distinct later days.

- [x] [Automatic No Drawings checks](test_no_drawings.py) replay US7067468B2 without its manual exception. Reject mismatched identities, counts, figure evidence, OCR disagreements, sheet candidates and gaps in printed column pairs.
- [ ] Validate additional cover layouts and unseen grants before expanding automatic absence recognition.
- Freeze a manifest of at least 24 real US documents with at least six each from recent application publications, recent grants, older grants without paragraph numbers and earlier application publications. Record date windows. Include complex markup, multi-sheet drawings, a verified drawing-free case if available and image-only PDFs. Include a historical grant and verify that its age never prevents retrieval attempts. Record unavailable artifacts separately from failed requests. Add separate malformed and ambiguous input controls.
- Manually verify expected identity, metadata, section and claim counts, drawing sheets and PDF page counts against published records. Record reference locations and flag anything that cannot be verified.
- Test the [candidate sources](ARCHITECTURE.md) independently from the intended local environment. Run three uncached passes on separate days within permitted limits. Exercise all three input forms. Record date, provider, authentication prerequisites, request outcome, elapsed time, bytes, digest, retries and fallback per artifact. Exclude secrets.
- Check actual payloads for wrong editions, error pages, truncated text, missing claims and missing sheets. Compare representative first, middle and final passages with the reference. Report first-attempt and eventual success by provider, artifact and cohort. Disable direct drawing access for a known illustrated case and verify PDF fallback against expected sheet count, order and page references. Report direct and fallback results separately.
- **Exit check** — Another run can reproduce the report from the manifest and documented setup. Every supported case resolves to the correct edition and retrieves all expected artifacts in all three passes without manual intervention or the Google drawing viewer. Invalid controls never silently resolve. Report all failures against the original manifest. If the target fails, investigate alternatives or submit explicit coverage gaps for review before proceeding. A passing sample does not establish universal reliability.

## M2 — Normalize structured documents (R5–R6)

**Offline HTML adapter implemented.** [Reproduction and limitations](NORMALIZATION.md) · [24-record report](evidence/2026-12-12/normalization.csv). XML remains experimental.

- [x] Level 2A · [Replay the 100 local study cases](NORMALIZATION.md#level-2a-offline-xml-preview). Verify the 79 XML editions and 21 HTML fallbacks, preserving exact claim blocks, labels and diagnostics. Exercise rich and plain clipboard output, the claim tree and printed Folio locations in the offline reader.
- [x] Level 2B · [Local comparison](LOCAL_API.md#level-2b-local-preview) outside M2. Verify live grant and application XML, older HTML fallback, full PDFs and warm cache reuse before evaluating performance. The historical PDF remained an unverified preview.
- [x] Level 2C · [Personal terminal benchmark](LOCAL_API.md#level-2c-paired-benchmark) outside M2. Check 36 paired editions for coverage, source changes, timings and zero cached requests.
- [x] Level 2D · [Paired offline fidelity audit](LEVEL_2D.md) on all 79 saved XML editions. Recheck paragraph labels, rich content and reviewed line references. Broader visual verification remains open.
- [x] Level 2E · [Offline reader checks](LEVEL_2E.md). Recover five approximate table references, mark chemical image omissions and verify HTML notation without live access.
- [x] [Personal fallback reader](LOCAL_API.md#automatic-google-to-odp-fallback-in-the-personal-reader). Verify Google failure handling, cached reads, anonymous private access and recovery offline. Hosted use remains outside this test.
- [x] Stage B local checks cover independent reader and admin pairing, expiry, replay rejection, revocation, sign-out, idle private cleanup and a stop during XML staging. Verify aggregate publication and interruption counts using synthetic transport.
- [x] [Personal ODP controls](LOCAL_API.md#local-odp-operator-controls). Check default-off startup, hidden credential input, aggregate limits across restarts, restricted monitoring and emergency stop against simulated failures.
- [ ] Compare missing chemistry illustrations, table layout and equation rendering to the published pages before preferring XML for general use. Keep live access outside this milestone.

- Run offline Pytest fixtures for each supported source format. Compare ordered sections, exact claim labels and text, paragraph numbers, subscripts, superscripts, equations and table spans with reviewed expectations.
- [x] Verify the [reviewed inline 4](test_inline_claim.py) in US20260386463A1, retain its source discrepancy and check separate copying and the PDF page link.
- [x] Verify recurring paragraph numbering against complete printed sequences. [Offline checks](test_paragraph_labels.py) cover two early publications, six indented labels in US20260100000A1, incomplete readings, conflicts and cache replay.
- [x] [Replay US2000000A](test_historical.py) against the reviewed drawing-first PDF. Verify all three claim boundaries, preserve both fragments of claim 2 and link its omission warning to PDF page 3.
- Demonstrate that missing text, malformed markup and conflicting identities produce explicit diagnostics. A PDF-only input produces no specification or claims.

## M3 — Local API and cache (R1–R4)

**Implemented and tested locally.** [API and cache guide](LOCAL_API.md) · [Restart results](evidence/2026-12-12/cache.csv). Two offline processes each verified 32 assets across three editions.

- Open equivalent identifiers and verify one cached revision. Open a related grant and application and verify separate records. Restart offline and reopen all cached assets with zero upstream requests.
- Simulate interrupted writes, corruption and a failed drawing request. Verify no broken revision appears complete, retries recover missing assets and processor version changes rebuild affected outputs.

- [x] Local PDF scan reuse · Verify one extraction for eligible opens, independent [label validation](test_paragraph_labels.py) and [fallback identity checks](test_odp_fallback.py).
- [x] Local progressive PDF · Exercise one-use access, failed and mismatched offers, retained viewport and private isolation in [API](test_progressive.py) and [browser](web/tests/progressive.spec.ts) checks. Validate through the staging proxy before rollout.
- [x] Local text compression · [Transport tests](test_text_encoding.py) verify content integrity, private access and incremental decoding. Compare first readable text and final readiness separately under network throttling.
- [x] Local progressive opens · [Offline API checks](test_progressive.py) and [browser checks](web/tests/progressive.spec.ts) cover early reading, final verification, private isolation, refresh safety and interrupted streams. Verify delivery through the Linux proxy before rollout.

## M4 — Working reader (R3, R5, R7–R8)

- [x] Verify [wraparound navigation](web/tests/wrap.spec.ts) for drawings and PDF pages using selected final numbers, clicks, Back, Next and arrow keys. Check shared sheets, position links and single-item controls.

- [x] Verify claim tree navigation, grouped cancellations, multiple references and conflicting links in [claim tree tests](web/tests/claimTree.spec.ts).
- [x] Check conflicting continuation links with US20260117133A1 and verify the parent opens US12530348B2.
- [x] Local serial lookup · Verify both choices for 18/680,514, unknown numbers, session isolation and office-action noise.
- [x] Expand serial coverage beyond the small public index with a verified bulk filing dataset.
- [x] Local family navigation from saved source links. Test same-filing navigation, browser history, bidirectional continuations-in-part, divisional children, private sessions and conflicting evidence.
- [x] Check the Related applications tree and collapsed source paragraphs against saved grants and publications, including unheaded opening priority statements and section boundaries. See [browser tests](web/tests/related.spec.ts).

- [x] [Random opening tests](web/tests/random.spec.ts) check the 50/40/10 grant, recent application and older application split, ordinary submission, cached-only offline choices and retry after failure. [Rebuild the test pool](build_random_editions.py) from the public retrieval snapshots with `python build_random_editions.py`. [Evidence checks](test_random_editions.py) require a matching dated edition or a dated publication record with the exact edition link. The personal Library is excluded from the distributable pool.


**Implemented and tested in Chrome.** [Reader setup and results](READER.md) · [Browser checks](web/tests/reader.spec.ts).

- In Playwright, open a cached record offline, select across paragraphs and compare rendered structure with the reviewed fixture. Verify the default 60/40 Text and Drawings split and that PDF opens from its unselected toolbar button. Check drawing order and PDF page access. [PDF viewer checks](web/tests/pages.spec.ts) cover dragging at fit and enlarged sizes, focused wheel zoom, click to advance, page controls, continuous scrolling and page retention in three-, two- and one-pane layouts. Verify one-sheet navigation, a shared sheet with distinct figure targets, lettered figures, unmapped sheets, image retry, focused wheel zoom, dragging at initial and enlarged sizes without advancing and Fit in one-, two- and three-pane layouts.
- Scroll and resize each pane independently. Verify the other panes retain their anchors. From the end of a long description, use persistent controls to reach each section, a description heading and a specified claim.
- [x] Verify [reader links](web/tests/links.spec.ts) in a fresh browser, clipboard denial, Back navigation, unavailable pages and private-tab isolation.
- Verify left and right quarter turns fit the current drawing sheet or PDF page, preserve other pages, survive navigation and keep Folio highlights aligned.
- Verify paragraph jumps by number, bracketed label and dropdown. Check that invalid entries preserve the reading position and unnumbered descriptions omit the controls.
- Switch between a grant and a publication. Verify the displayed number, its single copy action and the Google Patents link match the open edition, including leading zeros.

### Reader issue reporting (R12)
- [x] Verify [shared reporting quotas](test_bug_reports.py) including burst handling, manual capacity, restarts, interrupted attempts and rolling expiry. Check [retry notices](web/tests/footer.spec.ts).
- [x] Verify [automatic local reports](web/tests/automatic-reports.spec.ts) on appearance, home disclosure, reference confirmation, independent copying, 24-hour duplicate suppression and private and offline exclusions.
- [x] Verify voluntary reports in [browser tests](web/tests/footer.spec.ts) and [offline mail tests](test_bug_reports.py). Include admission, delivery errors, opt-in edition sharing and private-mode omission.

- Verify plain-language warnings and copy the report for the archived US20230008565A1 revision. Check the corrected revision separately for verified labels, MathML layout and removal of the resolved warnings. Check the inferred labels, three MathML element types, diagnostic totals, revision and source locations. Verify that a failed lookup omits URL parameters and the previous edition. Deny clipboard access and verify the report is selected for manual copying.

## M5 — Selection and copying (R9)

- [x] Local Copy all exports plain text from the complete bibliography and original sections. Verify grant and application numbering, claims, clipboard denial and tooltips in Chrome.

**Implemented.** [Reader controls](READER.md#select-and-copy) and [browser tests](web/tests/reuse.spec.ts) cover selection, both clipboard formats and failure handling. Tested with a private clipboard and Chrome editing surfaces. Desktop applications remain unverified.

- For numbered and unnumbered paragraphs, first, middle and last claims, all claims, description and remaining sections, verify a single click copies the entire target. Check automatic copying on mouse release and double-click. Confirm canceled drags and plain clicks leave the clipboard untouched. Compare browser selection and pasted plain text with reviewed outputs including numbering and breaks.
- Paste the same copy into plain and rich text editors. Verify equations, subscript and superscript placement and table structure in rich text. Check the warning when only plain text is available.
- Deny clipboard access and verify visible feedback and usable manual selection.

[Copy with citation tests](web/tests/citedCopy.spec.ts) cover printed grant coordinates, application paragraphs, claims, abstracts, first-inventor names, edition-specific overrides, independent options, local persistence, privacy and refusal of ambiguous selections.

## M6 — Integrate Folio and verify citations (R10–R11)

**Integrated locally, wider validation open.** Citation lookups follow an open PDF and can optionally open a hidden PDF. [Folio source, coverage and verification](FOLIO.md). Automatic header detection replaces the five-file list for supported scans. Existing PDF text layers can still be used. The [first blind pilot](evidence/folio1/README.md) established a baseline on 13 grants. Both ambiguous markers passed follow-up review. The [snapshot regression](evidence/folio1/review.mjs) now covers all three previously withheld lines and the 2320 × 3408 layout in US6148757A and US6685887B1. The [blind follow-up](evidence/folio2/README.md) covered 16 new grants. The [claim replay](evidence/folio2/README.md#claim-recovery-replay) recovered four qualified ranges and two short-sheet ranges. Preserve the original blind scores. The [older grant replay](evidence/folio2/README.md#older-grant-replay) restored three shifted paper scans. The [layout replay](evidence/folio2/README.md#layout-replay) recovered the final seven probes, with approximate coordinates for the equation and two table rows. The [third blind sample](evidence/folio3/README.md) matched 16/35 lines and 7/16 ranges. The [multi-digit replay](evidence/folio3/README.md#multi-digit-header-and-alignment-replay) recovered all eight historical lines and reached 34/35 lines and 15/16 ranges. US11166997B2 26:21 remains ambiguous. The [fourth blind sample](evidence/folio4/README.md) matched 27/44 lines and 13/20 ranges across 20 fresh grants. The [alignment replay](evidence/folio4/README.md#alignment-replay) recovered 13 claim lines, two formulas and two table rows. All 44 lines and 20 ranges matched, including eight qualified lines and two qualified ranges. Keep the blind results separate and test new layouts independently.

- [Automatic detection checks](test_folio_headers.py) cover new grant US12650000B2 from a clean snapshot replay, cached reopening, ambiguous header digits, sequence gaps, rotations, crop and scale mismatches. Verify that no column is supplied by page position alone and that unsupported PDFs can fall back to the electronic mapper.

- Review licensing, assumptions, dependencies and coordinate conventions. Plan to reuse Folio in full. Compare standalone and integrated behavior on independently annotated pages. Document any required deviations and benchmark geometry libraries on the same pages.
- Regression check for US8429346B1 page 9 — keep 2:9–10 and 2:20 high confidence, allow approximate lookup at 2:10–20, show both neighboring rows for 2:12 and preserve ≈ on copied selections. Reject discontinuous matches. Run the geometry test even without the grant cache.
- [Office-action input tests](web/tests/citationInput.unit.mjs) check equivalent single-line, single-column and cross-column formats and reject ambiguous inputs. In Chrome verify selection and PDF highlights for both examiner examples, including approximate results, repeated entry and clearing errors.
- Verify that the margin guide starts on, follows the mapped character through font and pane changes, omits unverified labels, and toggles independently of lookup and copying. See [browser checks](web/tests/folio.spec.ts).
- Test both directions on held-out examples including column breaks, page transitions, hyphenation, repeated text and rotated or scanned pages. Verify printed labels, HTML spans and PDF highlights after zoom and resize.
- Test a partially mapped document in both directions. Verify separate usage and coverage panels by mouse and keyboard. Compare the gap count with the marked passages and the sample labels with the real margin. Check amber bars and warning buttons, forward and backward gap navigation, reflow and cleanup on edition changes. Verify a visible coverage warning, working links on either side of a gap and an explicit gap marker for a range spanning it. Confirm a fully mapped document shows no partial coverage warning. Publish correct, incorrect and unavailable counts by document type. Require zero incorrect reported coordinates on the reviewed set, successful round trips for known mappable cases and explicit abstention on ambiguous fixtures. Block release of mapping for failing cases.

- [x] [Pinpoint links](web/tests/pinpoint.spec.ts) restore printed ranges in a fresh reader, respect PDF visibility and handle gaps, malformed links, clipboard denial and approximate matches. Check selection sharing and private isolation in the Folio and private suites.

## M7 — Local release review (R1–R11)

- Repeat the live retrieval matrix and run the offline and browser suites from a clean local setup. Verify loopback-only access, documented startup, cache removal and recovery.
- Verify that the selected open-source license is compatible with Folio and bundled dependencies. Publish measured coverage, limitations, dependency notices and source restrictions. Public deployment requires a separate decision and the reviews in [ARCHITECTURE.md](ARCHITECTURE.md).

## Deferred backlog

### In-document search

- [ ] Defer custom search. Keep native browser Find and its shortcuts. Revisit section filters, citation-aware results and multiple highlight colors if needed.

### International coverage
- [x] Phase B · [Offline EPO preview](LOCAL_API.md#offline-european-preview). Verify 15 editions, 12 full English records, 135 claims, 973 paragraph labels and 80 drawings. Exercise private mode, Copy All, numeral highlighting and failed input handling.
- [x] [Live local EPO retrieval](LOCAL_API.md#live-european-reader) with persistent caching, concurrent open checks, private isolation and shared request and byte limits.
- [ ] Validate German and French publications live before broadening coverage. Verify printed coordinates separately. Confirm WO kind codes and document availability before enabling family navigation.

- [x] Distinguish recognizable foreign identifiers from malformed US input. Verify CN109797436B with Google Patents search parameters and no external retrieval.
- [ ] Evaluate non-US retrieval and document formats separately before enabling international editions.

### Historical documents

The current fallback uses evidence about the file, with no publication date cutoff. [Offline regressions](test_historical.py) cover five unrecognized headers, verified and conflicting editions and invalid downloads. [Browser checks](web/tests/reader.spec.ts) cover the dated explanation and isolated preview.

- [ ] Validate historical patent numbers and publication dates across drawing-first and other cover layouts. Test unseen editions, conflicting identifiers and unreadable headers.
- [ ] Identify drawings on unnumbered and mixed-layout sheets, including first-page drawings. Check page coverage independently.
- [ ] Establish embedded claim boundaries and distinguish absent abstracts from incomplete electronic sources. Verify signatures, continuations and ambiguous numbering against the published document.
- [ ] Measure transcription gaps and provide passage-level warnings and PDF links. Preserve structured wording and never derive specification or claim text from OCR.
- [ ] Support historical citations where independently verifiable, including page navigation when printed line coordinates are unavailable.
- [ ] Test across eras before generalizing. Keep the US2000000A exception limited to reviewed artifacts.

### Reference numerals

- [x] Local reader highlights exact bold references in the description and possible drawing matches. [Chrome checks](web/tests/numerals.spec.ts) cover rotation, zoom, navigating sheets, clearing and rejecting mismatched PDFs.
- [x] Support plain component references and lists. Compare two drawing scales, withhold conflicting readings and verify US12500000B2 page 4 labels 210 and 218 and both 46 labels on US5044980A page 2.
- [ ] Evaluate recall and false positives on independently reviewed sheets, including rotated lettering and callouts touching leader lines. Evaluate additional plain text patterns and ambiguous quantities.

### Automatic figure navigation

- [x] Verify the short abstract and cover flowchart on US20260384463A1. The three-pane link to PDF page 1 and drawing page 2 must identify Fig. 1 as representative. Leave ambiguous matches unmarked.

- [x] Check representative fit on page-only links, explicit whole-sheet reloads and both directions on shared sheets and restore figure-specific links after asynchronous detection. Replayed US20250213434A1 from the saved HTML and PDF locally. [Browser tests](web/tests/drawings.spec.ts) cover cross-sheet order and a synthetic single-sheet case.

- [x] [Display a verified sheet immediately](web/tests/firstDrawing.spec.ts) and follow a later representative match without overriding zoom, rotation, pan, text jumps or explicit links.

- [x] Identify the representative drawing without duplicating it. [Cover tests](test_representative.py) check verified PDF examples, rotation, duplicate art and failure handling. [Browser tests](web/tests/drawings.spec.ts) check the badge, sheet order, shared figures and fallback. The initial 16-document development replay found 11 clear sheet matches and left five unmarked. Test additional layouts and near-duplicate drawings independently.

- [x] Recognize printed figure labels, including lettered figures, and locate each figure on its drawing sheet. Verify that selecting FIG. 4A and FIG. 4B on a shared sheet centers and fits each figure separately. Preserve manual labels and fall back to the whole sheet when the figure bounds are uncertain. [Browser checks](web/tests/drawings.spec.ts) cover synthetic 4A/4B and [local drawing checks](test_figures.py) cover US8429346B1 and sideways labels in US20230008565A1.
- [ ] Measure missed labels, wrong labels and clipped bounds on unseen sheets, including mixed orientations, handwritten labels and irregular layouts.

### Cache management and privacy

- [x] Phase 1 · [Cache accounting](DEPLOYMENT.md#cache-accounting). Verify deduplication across revisions, missing references, persistent access times and hit counts, operator isolation and mobile layout. Implemented locally.
- [x] Phase 2 · [Manual cleanup](DEPLOYMENT.md#manual-cache-cleanup) in the local administrator preview. Verify exact edition selection, preview expiry, cancellation, shared objects, stale plans, busy caches and partial filesystem failures.
- [x] Phase 3 · [Automatic cleanup](DEPLOYMENT.md#automatic-cache-cleanup) implemented locally. Verify dry runs, persistent limits, reserve pressure, daily maintenance, legacy age tracking, shared files, recent-use protection and eviction order in isolated caches.
- [x] Phase 4 · [Offline processor updates](DEPLOYMENT.md#saved-document-updates) implemented locally. Check version changes, manual retries, interruption recovery, concurrent refreshes, immutable inputs and stable usage counters. Verify a second pass publishes no duplicate revisions.
- [ ] Phase 6 · Evaluate object storage and a separate database if usage warrants it.


- [ ] Move the cache to a permanent application data directory and preserve existing documents during migration.
- [x] Remove personal Library and automatic reopening. [History regressions](web/tests/history.spec.ts) cover migration, explicit personalizations, browser navigation and private clipboard behavior. [Cache checks](test_eviction.py) cover daily access accounting and protection across midnight.
- [x] Show the disk space used by the active cache in the administrator dashboard.
- [ ] Add a button to refresh a document from its sources while retaining the last usable revision if retrieval fails.
- [x] Phase 5 · Isolate private tabs from the document cache, usage counts and Library. Check asset isolation, temporary PDF cleanup, expiry, reload and return to normal reading in test_private.py and the Chrome and HTTPS suites.

### Random testing

- [ ] Refresh the [dated application sample](evidence/random-applications.json) as new publication weeks become available. Verify exact edition and publication date anonymously, pin the HTML digest, rebuild both pools and check drawing extraction on newly published applications.
- [x] [100 recent publications](evidence/recent100/README.md) tested end to end through the local reader service and cover matcher. Repeat on an independent sample after further changes.
- [ ] Resolve the remaining list-label layouts, inline chemical structures and equation formatting. Improve recognition of unnumbered drawing sheets and cover matches without lowering identity or sequence checks.

## Cloud rollout (R13)

- [x] Stage C local checks cover the patched PDF reader, security headers, log redaction, isolated dependencies, opt-in idle retention, storage reserve and [archive recovery](deploy/rehearse.py).
- [x] Stage D local safeguards cover pilot database separation, invitation-only admission, release verification, proxy error templates and dedicated HTTPS test ports.
- [ ] Before pilot activation, verify the fresh access database and operator setup, test proxy errors and validate the installed release in isolated staging. Cloud recovery drill deferred.

- [ ] Validate Linux service and proxy templates in staging. Obtain separate authorization before production checks. Verify deployment identity, actual logs, access policy, backup age and isolated cloud recovery before inviting readers.

- [ ] After initial Lightsail setup, replace the temporary Ubuntu SSH authorization with limited deployment access. Verify the replacement and independent operator access before removing the temporary key.
- [x] Test single-use Level 6 invitations, Level 7 pause, session renewal, revocation, protected assets and browser-local libraries on loopback HTTPS.
- [x] Install release `5bdd5f3e71c8` on Ubuntu 24.04 Lightsail. Verify US20260380856A1 from saved files and fresh public retrieval through temporary loopback HTTPS. Check private admission, protected assets, single-use links and revocation.
- [x] Validate Linux font support for Folio and printed paragraph checks against reviewed scans. The Ubuntu private preview passed grant, publication and warm-cache checks with Liberation Serif. See [deployment](DEPLOYMENT.md).
- [ ] Investigate remaining differences in width matching between Liberation Serif and Times New Roman on reviewed scans. Preserve confidence and rejection checks.
- [x] Configure citedref.com and www on Lightsail with HTTPS, a dedicated service account and automatic startup. Verified external HTTPS, single-use invitations and Folio PDF highlights in Chrome.
- [ ] [Personal cloud launch](DEPLOYMENT.md) after domain selection, service setup, HTTPS, traffic controls, backup and privacy review.
- [x] Add a bookmarkable Architecture tab to the local administrator dashboard. Verify operator-only access, reload, mobile reading and switching back to Cache and Access.
- [x] Deploy the [administrator dashboard](DEPLOYMENT.md#administrator-dashboard). Verify that reader credentials cannot grant operator access, setup links expire, copying works, pause preserves recognized browsers, and revocation and operator logout take effect immediately.
- [x] Stage A local HTTPS checks cover forgetting at Level 0, retained labels on cancellation, and confirmed reset to invitation only. Offline checks cover stale resets, pagination, expiry, quota isolation and cached reads after retrieval limits.
- [x] Local hosted preview · Switch levels 0, 1, 2, 3, 6 and 7 without restart. Verify legacy pause state, single-use codes, delay, expiry, operator isolation, stale changes and returning browsers in isolated HTTPS tests.
- [ ] Add configurable traffic and processing limits, review the pilot and deploy the selector with level 6 as default. Revisit CAPTCHA, shared passwords and automatic escalation based on usage.
- [x] Bound heavy work, prioritize verified cache results, offer explicit retry, and show aggregate administrator metrics. See [offline resource checks](test_resources.py) and [browser retry checks](web/tests/resources.spec.ts).
- [ ] Run a controlled production stress test on citedref.com before widening access. During a low-traffic window, gradually increase concurrent readers opening cached editions, viewing PDFs and drawings, and looking up Folio citations. Keep upstream retrieval out of the test. Set load caps and stop thresholds in advance. Record p95 latency, error rates, CPU and memory use at each step, verify recovery and document the sustainable reader count.

## Reader appearance (R16)

- [x] Implement the Cited References name and tagline, six themes, System mode and independent PDF and drawing filters locally. Check narrow layouts, reading position, private overrides, clearing history and inverted citation overlays in [Chrome](web/tests/appearance.spec.ts) and [loopback HTTPS](web/tests/admin.mjs).

### Hosted fallback validation

- [x] Exercise simulated primary failures, privacy boundaries, operator authorization, disablement, cached reads, request limits and credential rejection in [hosted tests](test_odp_hosted.py).
- [x] On December 22, 2026 the [isolated local pilot](check_hosted_odp.py) verified live ODP fallback for US12500000B2 and US20260000001A1 during a simulated Google outage. Both used saved PDFs and reopened without additional provider requests. Six API requests and two anonymous redirects were counted. The admin disabled fallback successfully.
- [x] [Linux pilot staging and rollback](ODP-STAGING-2026-12-22.md) verified prior HTML documents and a cache-aware rollback. The older reader cannot safely reopen XML text offline.
- [x] Verify actual [systemd credential delivery](ODP-STAGING-2026-12-22.md#final-systemd-credential-rehearsal) in isolation, including rotation and missing-source recovery.
- [x] Prepare the [controlled ODP deployment plan](ODP-DEPLOYMENT.md) with volatile key delivery, verification and cache-aware rollback.
- [ ] Obtain separate approval for production checks and changes.

- [x] Implement [automatic hosted fallback](ODP-AUTOMATIC.md), persistent stop, renewable budgets and encrypted credential provisioning locally.
- [x] [Rehearse isolated systemd cold boot, credential failure, rotation and rollback](ODP-REBOOT-2026-12-22.md). Production deployment requires separate approval.

### International reader · WO

- [x] Verify direct A1 and A2 retrieval, EP bibliography and grant links, independent cached editions, private navigation, Back, source labels and partial PDF recovery in the [local preview](LOCAL_API.md).
- [x] Extract complete multi-sheet WO runs beyond the reviewed hash list. Validate page order, navigation, private reads, saved upgrades and PDF fallback against [additional scans](evidence/wo-margin-validation.json).
- [ ] Investigate independent confirmation for single sheets and test additional irregular layouts, publications with no drawings and later corrections. Assess source reliability before considering hosted access.

### Main local reader integration

- [x] Combine US, EP and WO opens, caching, private navigation, source notices, offline recovery and related EP-to-WO navigation. Check mixed-library selection, restoration of US controls, tooltip coverage and unsupported authorities.
- [ ] Validate packaging and deployment separately before enabling international retrieval on a hosted site. Include provider limits, privacy, rollback with mixed caches and the outstanding language and citation checks above.

### Combined hosted release candidate

- [x] Include and verify the international adapter files and review manifests. Exercise hosted admission, private routing, per-transfer accounting, hidden inventory and EP relationship checks locally. Smoke test the extracted archive on Linux.
- [ ] Repeat Linux staging through Caddy using the packaged hosted factory, including provider cooldowns, cached and private opens, performance and mixed-cache rollback.

## Offline validation

- [x] Replay frozen US editions, compare saved revisions, group warnings and verify browser rendering. [Phase B](DOCUMENT_VALIDATION.md) covers 66 editions.
- [x] Identify appended correction certificates and disclaimers. Open each original PDF page and preserve unresolved citation warnings.
- [x] Validate inline US chemical images, omission markers, access denial and reviewed claim PDF navigation against the paired chemistry records.
- [ ] Evaluate other sources for denied images and additional verified page associations. Investigate the two unverified body pages.
- [x] Confirm the absence of separate drawing sheets for the two reviewed chemistry PDFs without clearing the text warnings.
- [x] Generalize US no-sheet verification across grants with continued front matter and consecutively numbered A1 applications. Retain labeled sheets in the nine-edition replay.
- [x] Verify nine reviewed claim image fallbacks across three denied applications and preserve saved images on six controls. Replay test_chemical_pdf.py with CHEMICAL_PDF_CACHE pointing to a disposable nine-document cache copy. Run chemicalPdf.spec.ts with CHEMICAL_PDF_REPLAY=1 against that offline server.
- [x] Suggest isolated claim structures on supported portrait scans. Replay nine saved editions with reviewed tables disabled and check the proposed pages, failure states, provider priority and PDF navigation.
- [ ] Check more independent examples before expanding to longer continuations, consecutive source images, earlier description pages or nonstandard page layouts.
- [x] Locate isolated structures before verified Certificates of Correction. Replay the saved 24 editions with CHEMICAL_HOLDOUT, require identical existing crops and verify both new certificate links by keyboard.
- [x] Replay two-part chemical images with CHEMICAL_HOLDOUT on the saved 24 editions. Check US20220213105A1 claim 34 across PDF pages 64 and 65 and US20230024521A1 claim 22 across both columns of page 35. Run the browser replay with CHEMICAL_PDF_REPLAY and CHEMICAL_SPLITS enabled on the isolated cache.
- [x] Replay earlier claim and nearby description suggestions on 24 saved editions. Preserve 88 prior excerpts and test ambiguous anchors. Compare saved PNGs with CHEMICAL_CORRECTION_BASELINE and CHEMICAL_SPLIT_BASELINE set alongside CHEMICAL_HOLDOUT.
- [x] Test isolated full-width diagrams in US20230181743A1 claims 14 and 15 and US20260199255A1 claims 1, 18 and 27. Replay all 24 editions with CHEMICAL_EARLIER_BASELINE in addition to the earlier baselines. Enable CHEMICAL_WIDE and CHEMICAL_PDF_REPLAY to verify all five keyboard links in the offline browser.
- [x] Replay the seven-sheet US12084453B2 certificate offline, verify both page 111 suggestions and keyboard links to page 114 with CHEMICAL_MULTIPAGE and CHEMICAL_PDF_REPLAY. Reject reordered, incomplete and conflicting headers.
- [x] Check the short opening fragment of US12780867B2 claim 1, both physical page links and the original printed continuation. Run the 24-edition replay and enable CHEMICAL_SMALL with CHEMICAL_PDF_REPLAY on the isolated grant cache.
- [x] Replay grouped structures in US11459333B2 claim 20 against the 24 saved documents. Verify the printed separator and both page links on an isolated cache with CHEMICAL_GROUPS and CHEMICAL_PDF_REPLAY.
- [x] Replay older grant image filenames across both 24-document samples with CHEMICAL_HOLDOUT and CHEMICAL_FRESH. Verify fallback navigation and unresolved images with CHEMICAL_PADDED and CHEMICAL_PDF_REPLAY.
- [x] Replay both 24-document chemistry samples with CHEMICAL_HOLDOUT and CHEMICAL_FRESH. Verify 15 grouped excerpts in US11635686B2, US20050090529A1 and US20200048262A1, including keyboard navigation using CHEMICAL_STACKS and CHEMICAL_PDF_REPLAY with an isolated saved cache.
- [x] Check the expanded and compact diagram pairs on physical page 52 of US20260265235A1 with CHEMICAL_FRESH, plus CHEMICAL_SPACING and CHEMICAL_PDF_REPLAY in the isolated browser. Replay the earlier sample with CHEMICAL_HOLDOUT.
- [x] Replay the single-sheet counter in US11447479B2 and all 54 body pages of US20260265235A1 with CHEMISTRY_COMPAT. Check both cases in Linux staging with the runtime archive and private cache isolation.

### Adaptive US PDF retrieval

- [x] Integrate the earlier full-PDF selection work with the combined reader and chemistry diagnostics. Exercise authenticated routing with simulated services only. Check saved partial revisions, fallback charges, private isolation, printed coordinates, drawing sheets and reviewed claim links.
- [ ] Rehearse the combined archive, mixed-cache rollback and scaled PDF display in isolated Linux staging before deployment.

### Local chemical image viewer

- [x] Verify enlargement, pan, fit, PDF navigation, warning separation and clipboard omission markers on US11597701B2. Require the managed port 8000 reader to rebuild when the frontend or backend changes.
- [x] Check direct navigation for all 16 inline symbols in US11597701B2, independent enlargement and automatic PDF display when drawing sheets are confirmed absent.
- [x] Check direct structure clicks against the visible PDF canvas, including the two occurrences of Formula I on pages 3 and 7 with and without reviewed page metadata.
- [x] Replay all 135 cached structures in US11597701B2 after a simulated refusal on the local reader. Verify the visible PDF page and unchanged position on abstention. The December 26 replay gave 117 correct destinations, 18 abstentions and zero wrong destinations.
- [x] Separate right-captioned groups and resolve close matches using local neighbors and printed caption shapes. On US11597701B2 all 135 cached image clicks reached the audited PDF start page, including the 18 previously withheld. Check an out-of-order click and a missing-neighbor case separately.

### Grant notice acceptance

- [x] Replay the expanded 165-document sample, preserve printed coordinates, and open all 20 identified notice pages across 13 grants by keyboard. Reject incomplete pairs and conflicting page counts.

### US drawing acceptance

- [x] Replay the 34 drawing warnings offline. Keep the five actual sheets at their reviewed PDF positions, exclude all 12 unrelated pages, and retain review for the five applications pending separate pagination and source checks.
- [x] Inspect both printed page jumps from 103 to 105. Keep completeness unverified and link physical pages 104 and 105 independently of drawing status.

- [x] Verify all 165 saved documents in an offline browser, including the 131 unaffected drawing results and retained historical revisions.
- [x] Resolve the final five drawing warnings. Confirm 115 documents with drawings and 50 without sheets. Preserve both PDF numbering warnings and the duplicate claim warning.
- [x] Validate raised counters and mixed-width scans on Linux for all four affected applications. Check both sides of the printed numbering jump in the browser.

## Multiple references (R1)

- [x] Locally preview synthetic rejection text, preserve explicit editions, choose tabs or windows and recover from partial pop-up blocking. Verify private opening and shortcuts in [browser tests](web/tests/multiple.spec.ts).

- [x] Verify individual approval of OCR corrections, separator cleanup and numeric distractors in [multiple-reference stress tests](web/tests/multipleStress.spec.ts).

### Local filing lookup
- Verify exact edition and date against the held-out 2026 records, both choices for 18/680,514, corrections, missing matches, and private isolation.
- Reconcile the September 22 grant withdrawal report when available. Verify weekly replay, corrections, concurrent index swaps and rollback in both modes before hosted rollout.

Level 1 report queue acceptance — submit a synthetic diagnostic twice through loopback, check one private issue, a stable reference and a count of two. Check distinct faults, closed recurrences, connection failures, unsafe destinations and private/offline exclusions. Production configuration and historical email import remain separate.
