# Cited References requirements

Cited References replaces the document viewer portion of Google Patents for practicing patent attorneys. The first release serves one person locally. Cited References will always be open source, including any future publicly hosted version. Patent search and discovery are out of scope.

## Open a known document

- **R1** Accept US patent grant numbers, US publication numbers and Google Patents document URLs. Apply no artificial date cutoff to retrieval or display. Handle common spacing, separators, US prefixes and kind codes. Show the resolved publication identity. Request clarification for ambiguity and explain invalid or unsupported inputs. Recognize common non-US publication prefixes in numbers and Google Patents links before retrieval. Explain the US-only scope and provide a Google Patents link without search terms.
- For testing, provide one-click Random opening in local and online hosted readers outside private tabs using verified US publication identifiers. Choose grants and published applications with equal probability when both are eligible. Favor the newest verified weeks for 80% of application picks when available. Use the normal Open flow and restrict offline choices to saved editions.
- **R2** Automatically retrieve structured text, bibliographic metadata, drawings and the matching published PDF. Track availability separately. Show what succeeded and allow retry of failed artifacts. Distinguish confirmed absence from retrieval failure. Never present an incomplete record as complete. When a PDF layout is unsupported, retain usable text and verified assets and explain the specific limitation with the publication date when known. A readable scan with an unrecognized header may appear only as an explicitly unverified preview beside independently identified text. Withhold conflicting or invalid files.
- On an uncached US open, overlap anonymous HTML and full USPTO PDF retrieval for recent publications. For earlier eligible publications, start a linked Google PDF after verifying the HTML and overlap retrieval with text normalization. Require a unique first-party URL, edition, publication date and supported scan geometry. Fall back to the public USPTO service if necessary. Meter each additional transfer. Reserve two retrievals atomically against both limits before either starts. Keep the remaining allowance intact on denial. Preserve private isolation and independent edition verification. A slow PDF must allow provisional text to appear.
- For new online opens with an identified, dated Google publication and usable description and claims, show provisional text while preparing the full PDF and drawings. Keep the same reader, toolbar and pane geometry during verification. Mark the text as unverified in place, disable copying and citation tools, withhold derived paragraph labels and display source warnings. Fill the drawings pane in place and preserve user pane choices. Never publish a provisional revision. Discard interrupted or mismatched streams. Preserve the reading position where the same block survives verification.
- Reduce text transfer size for gzip-capable readers. Preserve decoded bytes, private isolation and immediate access to each progressive record.
- When provisional text is available, offer the matching full PDF after independent edition verification. Keep the PDF usable while drawings and paragraph checks finish. Preserve its page and zoom on a matching final digest. Require current authorization, isolate private tabs and discard mismatched or interrupted offers.
- **R3** Retrieve drawings independently of the Google Patents drawing viewer. Preserve sheet order, labels where supplied and a link to the underlying source. When direct drawings are missing or incomplete, use drawing sheets extracted from the verified matching PDF and identify their source pages. Make available drawings viewable alongside text.
- For an unnumbered application drawing, allow a singular introduction before the sole figure description only with matching header, date, figure and specification boundary. Preserve uncertainty when evidence conflicts.
- Confirm absent drawing sheets only from a reviewed edition and PDF digest or an explicit grant cover declaration corroborated by matching structured claims and printed column pairs on every subsequent page. Retain review warnings for uncertain cases.
- **R4** Cache retrieved artifacts and processed documents locally across restarts. Reopen a complete cached record offline. Identify missing assets and retain source and revision information on refresh. After processor upgrades, reprocess saved editions in the background without downloading sources or recording reader activity. Preserve earlier revisions and prevent a failed update or concurrent rebuild from replacing a usable document. Allow administrators to rerun checks and view aggregate progress.

### Offline XML validation

For the Level 2A preview, prefer a digest-verified USPTO Red Book text record for the exact edition and publication date. Use the independently saved HTML only for documented XML misses and bibliography. Withhold conflicting inputs. Keep the original publication wording, including grouped cancellations, and flag referenced images absent from XML. Preserve the published PDF and its correction pages independently. Keep this preview isolated from ordinary caches and hosted access.

For Level 2B, allow live ODP only in the explicitly authorized personal loopback preview. Label XML and HTML fallback, reject conflicting identities and isolate credentials from private reads, public downloads and hosted operation.

For Level 2C, restrict live testing to the local terminal benchmark and frozen public sample. Isolate each route, preserve partial results, and report fallback and missing assets separately.

For Level 2D, compare saved XML and HTML against the same edition offline. Report differences in spacing, table structure and missing images independently of text agreement. Distinguish verified, approximate and unavailable citations.

For Level 2E, use cell boundaries for alignment without altering source offsets or confidence. Mark missing chemical images inline, keep notices out of quotations and flag omissions during reader copy actions. Preserve supported HTML math dimensions and nested scripts offline.

In the opt-in personal reader, try ODP automatically when Google retrieval fails or structured text is unusable. Respect edition and date conflicts, show the selected source, reuse the independent PDF and keep private reads anonymous. No credentials or authenticated retrieval in hosted operation.

Require independent, expiring and revocable reader and operator sessions for the personal fallback server. Pair each with a single-use link. Expire inactive private tabs without cache maintenance. Count interrupted and published recoveries separately. Recheck authorization before publishing any new ODP result. Keep ODP off on startup. Limit personal fallback requests before each outbound hop. Show only aggregate usage and operating state to a local operator. An emergency disable must supersede queued work and stale settings without disabling ordinary reading. Keep ODP credentials out of the browser and persistent storage.

## Read and reuse

- Flag conflicting parent serials. Require an explicit continuation statement and corroborating publication links before replacing a disputed link.
- Accept slash-form US application serials in single-reference search. Offer explicit publication choices for the filing. Preserve bare grant numbers and exclude administrative serials from batch extraction.
- In Related applications, provide on-demand navigation to explicitly linked US publications, grouped by same filing, parent, child or wider family. Keep private navigation within the current session. Never derive a publication from a serial number or infer a direct relationship from family membership.
- Offer a collapsed Related applications drawer under the bibliography for recognized opening cross-references. Preserve wording and paragraph labels and link to the original description. Show explicitly stated relationships as a tree above the separately collapsed original paragraphs. Flag partial results, avoid ambiguous links and do not infer priority entitlement.
- Show applicant, application number, filing date, application publication date and grant date under the title. Qualify applicant names sourced from filing events. Keep unavailable fields explicit. Show the first named inventor with a control to expand and collapse the remaining names in source order.

- **R5** Render the complete supplied document as selectable, single-column HTML in reading order. Preserve headings, paragraph numbers, claim numbering and boundaries, small capitals, subscripts, superscripts, equations and tables including cell relationships. Check recurring inline prefixes and inferred list numbers against printed paragraph labels when possible. Keep unresolved numbering warnings visible. Surface unsupported content explicitly. Never invent missing material.
- **R6** Obtain specification and claim text from structured electronic sources. Never generate either from PDF OCR. Keep the PDF available for visual verification even if structured text is missing.
- **R7** Start document text at the smallest available size (16 px). Open with Text and Drawings at approximately 60% and 40% of the available width, with PDF deselected. Provide resizable panes with independent text and PDF scrolling. In PDF, support continuous scrolling, click to advance, Back and Next buttons, numbered buttons, page entry, a dropdown and keyboard navigation. Support pointer-centered wheel zoom and drag panning at any zoom using the same gestures as Drawings. Fit the whole page or fit its width. Provide smaller left and right buttons beside navigation to rotate the current PDF page or drawing sheet in 90° steps. Remember each orientation while the document is open. Preserve citation overlays through rotation, zoom, pan and resizing. Display one drawing sheet at a time. Show the first verified sheet while matching the cover. Follow an identified representative figure only if the user has not interacted with the drawing or linked directly to another position. Mark it in place without adding a duplicate or reordering the sheets. Fall back to the first sheet without a badge when uncertain. Click to advance, provide large Back and Next buttons, a row of medium number buttons and a direct jump menu. Follow dropdown order for Back, Next, arrow keys and click-to-advance, including figures on a shared sheet. Restore the selected public figure from a shared link when unambiguous. A drawing page alone defaults to its verified representative region when available. Preserve explicit whole-sheet links. Adapt controls to the pane width. Fit the complete sheet within the available pane and allow zooming and click-and-drag panning at every zoom level, including the initial 100% view, without advancing on release. Fit recenters even at 100%. With the reader focused, wheel up over the drawing to zoom in and down to zoom out. Preserve the point under the cursor within the available scroll range. Link unambiguous figure references in selectable text to Drawings without changing copied wording or citation offsets. Distinguish detected labels from reviewed and personal ones. Fit individual figures on shared sheets when separable and keep the whole sheet available. Use clearly identified sheet navigation for unmapped drawings. Scrolling or resizing one must preserve the reading location in others except on explicit linked navigation.
- Wrap Drawings and PDF navigation at both ends in dropdown order. Advance from the last item to the first by clicking the image, the selected final number, Next or Right Arrow. Back and Left Arrow on the first item return to the last. Keep direct jumps bounded, single-item views stationary and dragging independent of advancing.
- In verified descriptions, let readers highlight matching bold and contextual unbolded reference numerals and inspect possible drawing matches. Keep selections, copied text and figure links intact. Never treat recognition as verified component identity.
- **R8** Keep section controls accessible while scrolling. Navigate directly to available sections including abstract, description and claims. List available description headings in source order and jump to the selected subsection. For numbered descriptions, jump by typed paragraph number or a dropdown of source labels. Keep the reading position when input is missing or ambiguous. Keep a shareable URL for the regular reader’s edition, visible panes and reading positions. Provide one-click Share with manual clipboard fallback. Exclude private tabs and access credentials. Display the formatted edition number with one small adjacent copy icon that copies the displayed value, preserving every digit and the kind code. Link to that edition on Google Patents. Omit leading zeros in the claim selector, including both ends of a range. Preserve the original claim labels and document text.
- At the top of Claims, provide a collapsed claim dependency tree with clickable numbers. Show multiple references without duplicating branches, keep canceled groups intact and flag ambiguous or conflicting dependencies. Keep controls out of copied claims and citation text.
- **R9** Copy newly selected patent text automatically on mouse release. Provide one Copy action per paragraph, per individual claim and per section, including all claims. Buttons always copy the complete target regardless of the current selection. Include source numbering and internal paragraph breaks. Write both plain text and rich text in one copy action. Preserve small capitals, mathematical formatting, equations, subscripts, superscripts and table structure in the rich version. Warn if only plain text can be copied. Exclude controls and adjacent material. Report clipboard failures and retain manual selection.

### Copy with citation

An explicit toolbar action copies selected reader text with a citation to the current edition. Use printed grant lines, numbered application paragraphs, claim numbers or Abstract. Require confirmation for approximate lines and retain ≈. Decline unsupported or ambiguous selections. Preserve ordinary copying.

Default to First inventor with curly quotation marks. Preserve source punctuation. Follow the quote with the first listed inventor’s inferred surname, a comma and the pinpoint. Use the edition number if no surname can be determined. Provide a local custom name per exact edition. Keep Standard and Compact available. Remember the format, quotation marks, kind code, rich text hyperlink, paragraph symbol and document number locally. Only quotation marks start checked. Private tabs ignore saved names and preferences, use temporary settings and omit links.

## Verify citations

- **R9 · Copy all** Provide a single plain-text copy of the edition, available front matter and all source sections after opening. Preserve source order and numbering, flag missing material and exclude reader controls, personalizations and derived diagrams. Never send the copy to a model.
- **R10** For documents without paragraph numbers, map a text selection to its printed column and line range and navigate from a printed column and line or range to highlighted HTML text. Accept one continuous office-action citation in shorthand or labeled forms, including mixed capitalization, punctuation, line-first references, dash variants and word separators. Select the matching text for keyboard copying without automatically replacing the clipboard. Reject ambiguous, reversed or disjoint requests. Support spans across columns. Jump to and highlight the cited lines in an open PDF pane. Keep a hidden PDF closed unless the reader checks **Auto-open PDF** (off by default) or chooses **Show in PDF**. Show optional left-margin column and line labels by default on mapped grants. Place them approximately beside the displayed text using mapped PDF line starts, emphasize column changes and repeat at roughly five printed lines. Exclude labels from selection and copying.
- In regular tabs, let readers share a high-confidence printed line or range after entering a citation or selecting mapped text. Recheck the full range on the destination edition, reveal the passage and follow it in a visible PDF. Never encode selected wording or private identifiers. Explain unavailable matches and retain approximate qualifications.
- Margin labels open the corresponding PDF row by click or keyboard. Keep counts of matched and approximate printed rows and unmapped reader passages inside citation help. Warn in the toolbar when printed page headers cannot be verified or citation processing fails. Gap markers and the gap count reveal the passage and dashed PDF context. Only bound an area between two high-confidence rows in one column on one page. Otherwise identify a neighboring mapped row when available. Never offer a citation for a gap.
- For grants with mapped columns, provide independent previous, next and direct column selection in Text and PDF. Reveal the first mapped row, skip unavailable columns and disable navigation beyond the first and last mapped columns. Preserve PDF zoom and the other pane’s location by default. Link columns optionally synchronizes scrolling and column commands in either direction using mapped printed rows. While linked, PDF wheel scrolling follows reading order across columns and pages. Preserve citation targets and unlink when either pane closes. Fit column sizes the mapped column to the PDF pane and follows column changes and pane resizing until manual zoom, rotation or whole-page fitting.
- **R11** Automatically identify printed header pairs on supported grant scans without per-edition configuration. Require independent evidence on each page. Leave missing, ambiguous and conflicting columns unavailable. Establish coordinates from the matching PDF's printed geometry. Never derive them from HTML wrapping. Preserve mapping through reflow. Use green for high-confidence matches. When a continuous passage is matched but the printed number is uncertain by one line, allow navigation in both directions with a gray ≈ qualifier. Preserve ≈ in copied citations. When the number falls between matched rows, show both. Mark unresolved passages unavailable and explain why. Count high-confidence lines, approximate lines and unmapped text passages separately. Show page detection and illustrated margin examples in the coverage popup. Keep usage and copy instructions in separate help beside the citation field. Mark unmapped passages with amber margin bars and accessible warning buttons. Highlight the affected text on request and provide previous and next gap controls without changing the text or clipboard. When coverage is partial, show a visible document warning and keep verified citations usable in both directions. Flag any selection or lookup that crosses a gap and identify the unmapped portion. Never present disjoint verified spans as one continuous citation. Never guess a coordinate. Audit proposed matches against measured rows and margin marks, check cached maps when opened and require both directions to agree before displaying a citation.

See [ROADMAP.md](ROADMAP.md) for acceptance checks and [ARCHITECTURE.md](ARCHITECTURE.md) for open decisions.

## Report a problem

- **R12** Explain reader warnings in plain language, identify affected content when known and say what to verify. Provide a one-click Copy bug report action for warnings and errors. Confirm successful copying with “Copied”. Keep assistant instructions out of the report. Include available edition, revision, stage, observed and expected behavior, reproducible steps, diagnostic codes and representative source locations. Exclude credentials, search parameters, unrelated records and patent prose. If clipboard access fails, select the report for manual copying.
- In the configured online local reader, automatically email the diagnostic report once when its Copy bug report button becomes visible. Disclose publication number sharing on the home screen and link to Privacy. Show a quiet reference only after email acceptance. Suppress duplicate diagnostics for the same edition and revision for 24 hours. Leave copying independent of delivery, exclude private and offline sessions and use separate limits from manual submissions.
- Share a persistent rolling 24-hour allowance and a one-second gap after each SMTP attempt between both report types per installation. Preserve manual capacity, never charge duplicates and retain drafts on rate limits.
- Offer About, Privacy and Submit a bug report in the reader footer. Send the footer form only on explicit submission. Show the same reference number in the submission confirmation, email subject and email body. Include a category and description, with an optional edition in regular mode. Never attach automatic diagnostics or identifiers to this email. Keep a copy option available when mail is unconfigured.

## Hosted access

- **R13** Keep local use independent. For the [hosted rollout](DEPLOYMENT.md), default to single-use expiring invitation links with explicit confirmation. Allow operators to switch live between open entry, acknowledgment, a displayed code, a delayed displayed code, invitation only and suspended admissions. Preserve recognized browsers. Validate each code once on the server within ten minutes and enforce the selected wait. Support paste and case-insensitive input. Permit pausing admissions, revoking pending links or recognized browsers, and forgetting a browser. Offer confirmed browser forgetting at every level, explain automatic registration at Level 0, and disclose shared cache retention and provider visibility. Preserve local data on cancellation. Protect all hosted reader resources server-side. Keep no application-managed reading history. Start blank unless a direct URL specifies an edition. Preserve browser navigation. Retire legacy history keys on regular startup and retain the development-only cache inventory. Offer confirmed deletion of all local citation names and figure labels independently of access and global preferences.

- **R14** Reserve hosted administration for separately authorized operators. Provide a concise Architecture view showing the request path, hosting, document processing, browser rendering, access and cache boundaries. Support creating and copying single-use reader links with a private label and expiration, listing and revoking pending or admitted records, pausing and resuming new admissions, and signing out. Allow confirmed bulk revocation of every reader credential and pending link with an atomic switch to invitation only. Reject stale confirmations. Paginate active records, purge expired ones and omit exact last-use times. Show service availability, recent browser counts and storage use without revealing document history or stored credentials. Report deduplicated storage by artifact type, revisions, aggregate cache hits and recent edition counts. Keep the latest UTC access day per edition separate from visitor records. Require administrator preview and confirmation for manual removal of selected editions, superseded revisions, unreferenced files or computed maps. Preserve files referenced by retained records and reject stale plans. Let operators preview and enable automatic cleanup with a cache size limit, lower target, free disk reserve and superseded revision retention period. Default to off. Prefer regenerable artifacts before least recently opened editions. Report any shortfall.

### Controlled pilot

An opt-in hosted pilot must start with a fresh, origin-bound access store. Reject legacy databases and refuse to reopen a pilot store in unrestricted mode. Allow only invitation entry and suspension. Preserve revocation and confirm the restriction through the admin interface and direct requests. Before serving a packaged release, reject missing or altered runtime files and unexpected static assets. Keep proxy error responses generic and uncached.

### Deployment readiness

Enforce a hosted reader content security policy and privacy headers, retaining stricter entry and operator policies. Keep request identifiers, credentials and provider responses out of application and proxy logs. Verify the locked PDF viewer and worker before packaging. Test isolated restoration without reviving historical access. Let operators preview and confirm an optional whole-edition idle cutoff. Preserve shared objects and untracked editions. Reject new cache files that would breach an enabled free-space reserve.

### Resource limits

Bound hosted requests, opens and external artifact retrievals globally and per browser across regular and private tabs. Return HTTP 429 with a retry delay. Keep validated cached reads available when the retrieval allowance is exhausted or expensive document work is busy. Limit processing to two active jobs and ten waiters, with explicit retry feedback after a 15-second wait or immediate rejection when full. Admit at most four private sessions. Keep aggregate host utilization, queue depth and open times visible only to administrators. Avoid individual research history.

## Private reading

- **R15** Offer a clearly marked private tab with an explicit exit. Keep one edition in memory, including its drawings, PDF and citation data. Do not update the document store, usage statistics, saved citation names or figure labels. Copy only on explicit request. Retrieve fresh public sources online. Offline, allow read-only access to an existing edition. Never fall back to a regular open if the session fails. Explain the limits of privacy and expire inactive sessions.


## Appearance

- Provide concise hover tooltips on all reader, admission and admin controls. Keep them accurate as actions change and retain accessible names independently.
- **R16** Display Cited References with the smaller tagline “a better patent reader”. Link the brand to the empty home screen. Use “Cited References” as the tab title at home and in private mode, and “CR · ” followed by the formatted edition in regular document tabs. Offer six reader themes and a live System option. Let readers choose PDF and drawing appearance separately. Preserve reading position, citation geometry, source files and copied content. Keep choices browser-local and out of shared links. Private tabs may read saved preferences without writing them.

### Hosted pilot ODP candidate

In an explicitly enabled online pilot, use Google first. Allow only the administrator to enable or immediately disable fallback. Expose aggregate status and budgets. Count every provider request, including anonymous redirects, against both budgets and hosted traffic limits. Preserve verified XML cache hits after disablement. Private tabs, offline work and non-pilot hosted instances must never make authenticated requests.

### Persistent pilot authorization

In the [automatic hosted mode](ODP-AUTOMATIC.md), persist the administrator choice and temporary provider cooldowns across worker and host restarts. Require an explicit initial conversion. Keep UTC and browser limits, discard pending fallback publications on emergency stop and protect private reads. A credential fault must leave Google usable. Require fresh operator action after credential rejection.

### PDF processing on first open

Reuse one extraction for drawings and printed paragraph checks when the same verified scan supports both. Preserve independent checks of page geometry, numbering and edition. Discard temporary pages after processing. Reuse of drawings across providers requires a fresh PDF identity and date check against the XML and the same PDF digest. Preserve the full PDF, warnings and revision semantics.

### Phase B · Offline European preview

An opt-in loopback reader accepts saved EP A1, A2 and B1 publications and corresponding Google Patents document URLs. Resolve only unambiguous saved editions. Preserve leading zeros, source language and kind. Show EPO bibliography, English structured sections, ordered drawings and the matching PDF independently. Show related WO numbers as references without opening another edition. Clearly distinguish bibliography-only records from complete documents. Restrict printed paragraph labels to corroborated editions. Disable unverified citation tools. Keep the ordinary US service and all external retrieval outside this preview.

### Live European publications · Local only

The opt-in loopback service accepts exact EP A1, A2 and B1 identifiers, including formatted numbers and Google Patents publication links. Require a kind code even when one local edition exists. Only use anonymous EPO requests. Retain publication-language XML text, drawing order, source digests and publication dates. Withhold conflicting assets and keep explicit uncertainty on partial publications. Reuse intact local editions across restarts without contacting the EPO. Coordinate concurrent misses and keep prior usable revisions on failed updates. Private opens retrieve fresh data in memory and share only transfer accounting with regular opens.

### Local WO preview

Accept WO publication years with six-digit serials, optionally followed by A1 or A2. Resolve to a single explicit edition. On eligible EP records, offer a keyboard-accessible action to open the related WO separately. Verify the EP reference against the WO publication number, publication date and PCT application before navigating. Preserve the EP revision and allow Back in regular mode. Preserve private mode throughout a private open.

Display source OCR and translation notices in the reader and Copy All. Withhold unverified PDFs. Show separately reviewed sheets or a single complete, ordered multi-sheet sequence from the verified PDF. Preserve source page links and printed fractions. If the markers are uncertain or isolated, keep the full PDF beside the text and warn that separate sheets are unverified. Keep printed citation links disabled.

### Combined local and hosted reader

R1–R4 also cover EP and WO in the combined reader. One number field, library, document workspace and private tab accept US grants and applications, EP A1/A2/B1 and WO A1/A2. Require the EP kind and resolve kindless WO input only when unambiguous. Retain US progressive opens and citation tools. Do not imply printed citation support for EP or WO. Show source and translation warnings with the corresponding document. Retain the last successful view after a failed request. Hosted access must keep the shared library hidden, enforce admission and account for every international transfer under both hosted and provider limits. Apply EP relationship checks and private isolation to all hosted opens.

## Offline validation acceptance

Rebuild saved US HTML and PDF pairs in isolation. Preserve input hashes, separate review findings from failures, and support resume and individual retry. Require rendered output and reviewed citation checks independent of cache equality. See [offline validation](DOCUMENT_VALIDATION.md).

### Appended US grant notices

Show each identified Certificate of Correction or Disclaimer with its physical PDF page. A keyboard-accessible button opens that page in full-page view even if the PDF pane was hidden. Preserve the issued text and printed coordinates. Leave uncertain pages flagged. Absence of a notice in the reader makes no claim about the patent's legal status.

### US chemical images

Enlarge every loaded structure or symbol in a keyboard-accessible viewer with zoom, pan and fit. Offer View in PDF for confirmed pages. Distinguish uncertain matches. Disclose image omissions on copy controls and in exported text. Supported references alone must not trigger a document warning or bug report. Keep unavailable images and genuine diagnostics explicit.

For supported US Google HTML, load visible structures, table images inside chemistry blocks and custom symbols through the reader server. Prioritize visible claim images. Preserve original text, printed citations and explicit omissions in copies. Keep unresolved images visible as placeholders. Reserve confirmed page links for locations reviewed against both saved inputs. An image response alone cannot clear a document warning.

When the primary image is missing, prefer independently reviewed excerpts for that exact HTML and PDF pair. For isolated structures in claims and the nearby description, allow a distinctly labeled possible match with keyboard navigation to the suggested page. Keep the warning and clipboard omissions. Never infer a match from dimensions alone. Preserve fragment order and open the first printed fragment on activation. Keep the omission marker on extraction failure.

For automatic claim suggestions followed by verified Certificates of Correction, distinguish the issued formula from the correction. Link the first certificate separately and retain all notices. Verify each numbered correction from its first sheet through its declared total, with a consistent patent number, kind code and consecutive physical pages. Unknown or incomplete attachments must not be skipped.

An automatic suggestion may combine two parts of one claim image across consecutive printed columns. Require an independently detected continuation mark, matching layout and surrounding prose. Keep both parts in printed order, show the source pages, and provide keyboard navigation to each distinct page. For unusually small opening fragments, require a continuous zigzag stroke at the foot of a grant column and a matching marked continuation on the next page. Preserve the printed separation without drawing a connection. Leave uncertain boundaries explicit.

For narrow images beyond the continuous run at the end of the claims, require a unique adjacent pair in one source section, distinct geometry, compatible prose spacing and consistent printed order. Do not pair across unsupported images or section boundaries. Preserve reviewed excerpts and leave ambiguous occurrences unresolved.

For isolated full-width US application claim diagrams, retain the complete span across the gutter and any supported detached formula label. Require unique source and printed geometry, consistent remaining prose and compatible reading order. Keep grouped full-width structures and ambiguous crops unresolved.

For adjacent grouped images at the end of US grant claims, suggest both locations only when the page break, printed grouping, distinct image widths and trailing text agree. Retain the printed continuation and conjunction. Preserve the two source positions and separate PDF links. Never infer individual molecule boundaries or insert missing text.

### Separate drawing sheets

Confirm absence for verified US scans only when the source and every physical page support it. Preserve genuine sheets, retain uncertainty when evidence conflicts, and keep inline images, transcription warnings and citation coverage independent of this decision.

For US grants, accept the exact patent number or its eight-digit, zero-padded form in a chemical image filename. Keep the publication identifier and source URL unchanged. Applications still require the full edition in the filename.

For a final list of adjacent tall chemical images in a US claim, suggest PDF excerpts only when the entire printed list has one consistent division into source images. Preserve diagram order, captions, conjunctions and continuation marks. Keep the possible-match label and links to the original pages. Leave ambiguous lists unresolved.

For paired claim diagrams in US applications, retain the spacing and labels actually printed in the PDF. Permit a height discrepancy only with independent evidence from geometry, source order and surrounding text. Keep these excerpts marked as possible matches.

A truncated reading of a correction counter must be corroborated by a complete reading before using issued-page excerpts. Confirm every numbered application body page independently before clearing a missing-drawing warning, including when Linux font templates differ from the scan.

For US chemistry, distinguish supported image references from failed loads. Keep copy omissions explicit. A remote PDF protocol failure within five seconds may trigger one separately rate-limited fresh request when no usable PDF is present. Retain structured text and verify the complete response before publication.

### Reviewed chemistry links across revisions

A reviewed claim image may link to its printed page across HTML revisions only when the entire parsed claims section matches the reviewed fingerprint, the edition matches and all reviewed IDs remain unique. Accept only specifically reviewed PDF hashes. An automatic location stays a suggestion. Cropped image regions retain their original exact input requirements.

A verified inline chemical symbol opens its printed PDF page directly. Offer enlargement separately. For reviewed description symbols also require an exact parsed description fingerprint and unique symbol ID. Never guess the page from a repeated icon.

When drawing sheets are confirmed absent, show a neutral notice above the panes and in the Drawings pane. Default to Text and PDF when available. Respect explicit pane choices and retain warnings for unverified drawings.

Click a chemical structure to visit its reviewed page or labeled candidate. Keep enlargement separate when navigation is available. For unmapped grant images, compare against a bounded set of PDF pages between mapped text runs in the same document. Label visual suggestions and distinguish surrounding text from an image match. Keep enlargement available when no reliable search window exists.

After an image transfer is denied or limited, continue checking the active revision’s cache for later visible images. Never retry upstream through a cache lookup. Require a distinct visual match even when the surrounding text is on one page. Leave the PDF position and pane selection unchanged on ambiguous or missing matches. An estimated page range is guidance for manual inspection only.

Separate stacked chemical diagrams at repeated, isolated right-margin captions even when whitespace is irregular. Preserve source sequence, including gaps in printed numbering. A close visual tie may resolve only with an unambiguous printed order between independent neighbors and supporting caption pixels. Use only the same revision and section, without fetching new upstream images for comparison. Keep the possible-match label and leave the PDF in place when evidence is insufficient.

### Multi-page grant notices

Link every verified physical page of a Certificate of Correction and both verified pages of a Post-Grant Review Certificate. Label each link with its position and PDF page. Keep unresolved pages flagged, and never edit the issued claims based on a notice.

### US drawing evidence

When sheet labels are absent, show only the verified drawing sheet if the cover, page identity and specification boundary establish a single sheet. An application can also use matching figure descriptions and an independently corroborated image inventory. Exclude proven front matter, specification pages and corrections from the gallery. Confirm absence only after accounting for the entire document. Preserve uncertainty when printed numbers skip or source evidence conflicts.

### Application page numbering

Distinguish missing drawing evidence from a printed page jump. When every physical page is accounted for and a single skipped number is independently confirmed, report the jump alongside links to both physical PDF pages. Show the printed number on each link. Keep completeness unverified. Preserve all original claim numbers and independent text warnings, including duplicate claims. Never infer missing wording or renumber pages.

For older raised numerals and mixed-width application scans, verify the running header and printed counter independently. Preserve a verified numbering gap across a later change in page width. Keep uncertain, contradictory or incomplete sequences under review.

## Opening several references (R1)

Keep Enter in the current reader. Shift + Enter and the arrow open a separate window. Command or Control + Enter requests a tab. The plus opens a blank focused reader. Open multiple previews US, EP and WO publication candidates from pasted prose, removes duplicates, preserves different kinds, and lets users include or exclude individual rows before opening. Require a kind for EP. Leave ambiguous bare numbers in prose unchecked.

When Open multiple starts from a blank reader, use that reader for the first selected reference and launch only the remainder separately. Preserve readers already showing or loading a document.

In Open multiple, distinguish formatting cleanup from suspected OCR substitutions. Display the source and proposed identifier together. Leave every proposed change unchecked, exclude it from bulk selection and reset approvals after edits. Exclude exhibit numbers and technical quantities from inferred US references.

Private batches count the current reader against the session limit. Confirm each new session and identifier transfer before marking its row opened. Keep refused, blocked and excess selections in memory for retry. Allow resuming the list in the same reader until discarded or the private session ends.

### US public filing catalog

Resolve explicit slash-form filing numbers locally using a read-only public catalog when installed. Show separate dated choices, including corrections. Preserve leading zeros and distinguish missing matches from outages. Never query reading history in private mode.

Hosted lookup requires an explicitly configured catalog, admission and existing request limits. Validate weekly updates before activation and retain the previous version. If a rollback removes the endpoint, offer a reload and explain private session loss. Never silently replace a failed indexed lookup with partial results.

A configured online local reader sends manual reports and standard diagnostics to the private GitHub issue queue. Disclose this destination, retain copy fallback and return a stable reference. Repeated reports increment one issue and a recurrence reopens it. Preserve private and offline reporting restrictions.

Hosted activation routes both report types to the private issue tracker instead of routine SMTP. Keep local tests separate from production incidents. A missing or invalid credential disables delivery without disabling access to the reader.
