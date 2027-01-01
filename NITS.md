# Google Patents viewer issues

These are reported workflow problems. Keep numbers stable, append new entries and record resolution evidence when verified. Requirement IDs refer to [SPEC.md](SPEC.md).

1. **Selecting and copying sections is cumbersome.** Copy mouse selections automatically. Give each paragraph, claim and section a single Copy button for the whole target. Implemented in M5. [Browser checks](web/tests/reuse.spec.ts) cover boundaries, numbering and rich formatting (R9).
2. **Section navigation is hard to reach while reading.** Keep section buttons visible at any scroll depth and jump directly to the chosen heading (R8). Numbered descriptions support paragraph entry and a dropdown. The Description menu lists source headings and the Claims menu lists claim labels. See [navigation checks](web/tests/reader.spec.ts).
3. **Recent publications frequently lack accessible drawings in the viewer.** Fetch drawing assets independently, fall back to verified PDF sheets, verify sheet coverage against the publication and distinguish unavailable assets from documents with no drawings (R2–R3). Rotate individual sheets and PDF pages using the buttons beside Back and Next (R7). [Drawing viewer checks](web/tests/drawings.spec.ts) cover direct figure navigation and fitting a single sheet within the pane (R7).
4. **Printed citations cannot be followed both ways.** Let readers select text to see its printed column and lines or paste an examiner’s citation to select the passage and verify it in the PDF. Keep PDF auto-opening optional and off by default. Warn when coverage is partial and mark gaps in the requested range (R10–R11). [Folio](FOLIO.md) now links grant text and PDF lines in both directions where mapping succeeds. Folio discovers numbered columns automatically on supported scans when first opened. Gray ≈ labels keep matched passages navigable when printed numbering drifts by a line. Amber bars mark unresolved passages. The [PDF controls](web/tests/pages.spec.ts) support dragging and zooming around a highlighted passage, direct page jumps and whole-page fitting. The optional margin guide repeats the column and line beside mapped text for quick review of examiner citations.

## Cited References feedback

**Sharing a reading location (R8).** Copy an edition and visible reading positions with [Share](READER.md#share-a-reader-view). Keep access independent of the link.

**Hosted browser controls (R13).** Keep Forget this browser available at every level. Explain automatic registration at Level 0 and preserve personalizations on cancellation. Verify the effects in the [hosted checks](web/tests/admin.mjs).

5. **Cryptic warnings make it difficult to verify a passage or report a bug.** Explain the impact, identify the affected numbers or formatting and include a one-click diagnostic report (R12). Tested against US20230008565A1 and a failed lookup with a different document still visible.

6. **Shared drawing sheets make a specific figure hard to find.** Link unambiguous figure references to the drawing, fit separable figures individually and keep a whole-sheet view for verification (R7).

7. **The cover drawing appears twice in the drawing sequence.** Show the first verified sheet during cover matching. If the pane is untouched and no drawing link takes precedence, move to the matching figure in its original position, mark it as representative and retain the published sheet order (R7).

8. **Reading comfort varies with lighting and source material.** Offer appearance presets and separate PDF and drawing filters. Keep Original available for visual verification (R16). See [browser checks](web/tests/appearance.spec.ts).

9. **Back and Next were both disabled on a single sheet with two figures.** Follow the figure dropdown and include the selected figure in shared links (R7). Verified locally on US20250213434A1, PDF page 2.

10. **Two edition copy buttons took up toolbar space.** Show the formatted number with a single small icon that copies the displayed value. [Clipboard tests](web/tests/reuse.spec.ts) cover grants, applications and manual fallback (R8).

11. **A page link highlighted the representative figure but showed the whole sheet.** Fit the matched region on arrival, with a separate whole-sheet link. Verified on US20250213434A1 (R7).

12. **Claim 4 appears inside claim 3 in US20260386463A1.** Provide separate selection and copying for the reviewed pair and explain the inline boundary with a link to PDF page 29 (R5, R9, R12).

13. **US7417077B2 selection failed at 4:32.** Verified the missing rows on page 7 and tested 4:3 through 5:1 in both directions (R10–R11).

14. **Related filings are buried in the description.** Show recognized relationships as a tree above the collapsible original wording and provide a jump to the original passage. [Regression coverage](web/tests/related.spec.ts).

15. **Claim relationships require jumping back and forth.** Show a collapsible dependency tree above the claim text with direct links to each source claim. [Regression coverage](web/tests/claimTree.spec.ts).

16. **Sharing a passage requires separate navigation instructions.** Use Share citation to reopen high-confidence printed lines in the same edition. [Regression coverage](web/tests/pinpoint.spec.ts).

17. **US7067468B2 reported an unverified drawing sequence.** The cover says “26 Claims, No Drawings”. [Full PDF review](RETRIEVAL.md#us7067468b2-drawing-review--2026-12-19) confirms absence for the exact saved PDF. Other artifacts still require independent evidence.

18. **Other grants with explicit “No Drawings” declarations can trigger unnecessary review.** [Automatic recognition](patent_reader/no_drawings.py) requires corroboration from both artifacts and retains the warning if any check fails.

19. **US20260384463A1 missed the representative flowchart.** Allow a large cover separator beginning just above the usual search window. Visually checked Fig. 1, Fig. 2 and Fig. 3 on PDF pages 2–4 respectively. [Matcher tests](test_representative.py) and [drawing navigation tests](web/tests/drawings.spec.ts).

20. **Drawing and PDF navigation stopped at the ends.** Wrap in both directions and let the selected last number or a click on the last figure or page return to the first. [Browser regressions](web/tests/wrap.spec.ts).

21. **Cited selections can end at the start of the next paragraph.** Exclude an empty endpoint from the cited range and reject selections spanning unnumbered headings. [Clipboard regressions](web/tests/citedCopy.spec.ts).

22. **Editing a citation name can move focus away from the selected passage.** Restore the article selection after closing the menu or pressing Enter. Check that clearing an override restores the automatic name and keeps the pinpoint. [Citation regressions](web/tests/citedCopy.spec.ts).

23. **Home should not reopen a previous patent.** Use explicit fixture links in reader tests. Check migration, normal navigation and private clipboard isolation in [history tests](web/tests/history.spec.ts). Wait for the representative drawing before comparing theme-change URLs.

24. **An initial scan alignment can outlast the ordinary five-second browser assertion.** Allow the reviewed approximate sample to rebuild its map while still checking the qualifier and consent. [Citation tests](web/tests/citedCopy.spec.ts).

25. **XML paragraph identifiers and printed labels differ.** Keep grant paragraph numbers out of the printed citation path. Retain numbered application list items such as [0081] in US20260100000A1 and skip zero placeholders. Check [offline copy and pinpoint behavior](web/tests/redbook.offline.ts).

26. **Some chemical structures are separate TIFF files.** The XML preview identifies missing images and warns before reuse. Verify formulas against the published PDF. Do not treat the surrounding text as a complete representation. Check CALS spans where an empty offset cell precedes a title spanning the same column.

27. **A fast cached open can hide HTML fallback.** Check the source on both passes in the [local comparison](LOCAL_API.md#level-2b-local-preview). Refresh explicitly to retry XML after a cached miss.

28. **Full PDF bytes may change between requests.** In Level 2B all three PDFs differed only in CreationDate. Keep full digest checks for verification. Treat unrecognized scans as previews even when a prior download looks similar.

29. **Cell boundaries affect Folio word matching.** Five approximate references disappeared when adjacent XML cells ran together. Preserve original offsets and confidence when testing separators. See the [Level 2D experiment](LEVEL_2D.md#printed-line-citations).

30. **A chemical image can be the only representation of a claim limitation.** US20260358288A1 claim 19 refers to Formula (II) on PDF page 13. Keep the [inline and copy warning tests](web/tests/redbook.offline.ts) alongside the independent PDF checks.

31. **Google can return a block page with HTTP 200.** Test normalized description and claims before accepting the result. Reject an explicit edition conflict. Preserve any verified PDF when both text sources fail. See [automatic fallback tests](test_odp_fallback.py).

32. **A single ODP lookup can consume four requests.** Charge the XML redirect and recheck authorization after every pacing delay. Keep the [in-flight stop regressions](test_odp_controls.py) for both the first request and the final redirect.

33. **A verified response can still be awaiting PDF processing when the operator stops ODP.** Keep it in memory until the final authorization check. Test disable followed by immediate re-enable, key unload, limit edits and expiry with [synthetic controls](test_odp_controls.py).

34. **A stale local PDF bundle can survive a lockfile change.** Verify the packaged worker against installed bytes and the viewer against the lock. Exercise PDF rendering under the hosted content policy. [Packaging](test_package.py) and [HTTPS checks](web/tests/invitations.mjs).

35. **An empty access logger can still print a warning to stderr.** Drop access events before handler selection. Test the actual service logging configuration with synthetic requests and exception details in [readiness checks](test_readiness.py).

- **A successful loopback connection can belong to an older test server.** Verify the fresh per-run TLS certificate before issuing any disposable links and check each link against the exact test origin.
- **A correct archive digest does not detect files left from an earlier deployment.** Extract into an empty release directory and verify the packaged manifest before serving requests.
- **Caddy can wrap a request size error as an upstream failure.** Check declared and streamed bodies at the exact byte boundary and compare them with a stopped upstream. Never include the internal error text in a response.
- **Random was hidden in hosted reading.** Enable the public sample in ordinary online tabs and keep the shared cache private. See [browser tests](web/tests/random.spec.ts).

- **The personal fallback previously bypassed hosted accounting.** The local pilot now charges anonymous fetches and each ODP hop through the hosted browser and server quotas. Verify with [synthetic transport tests](test_odp_hosted.py).

- **Restart and cooldown must respect the emergency stop.** Keep the [automatic policy tests](test_odp_automatic.py) and HTTPS dashboard checks. Never reset the budget or rerun initialization to resume fallback.

- **First open waits for drawing extraction.** The local drawing performance experiment batches running headers and skips unnecessary density calculations. See [regressions](test_drawings.py). Production time to readable text still needs measurement.

- **A verified PDF can precede the final document.** Recheck admission and private session on retrieval. A single-use offer expires at completion. Keep the viewer mounted across a matching final digest, retry missed offers from the final asset and discard an interrupted or conflicting stream. Check that the proxy delivers the intermediate record promptly.
- **A successful HTTP status can precede a failed open.** Require a terminal same-edition manifest and treat a truncated stream as retryable. Provisional text must not expose final citation or sharing actions. Check proxy buffering and time to first readable text in staging.

- **Opening some applications extracts the same PDF twice.** Share temporary pages with [printed paragraph checks](test_paragraph_labels.py) and reuse eligible drawings during [XML fallback](test_odp_fallback.py). Compare final readiness separately from time to first readable text.
- **Private opens waited for text before requesting the PDF.** Overlap both anonymous requests on a cold open. Check that text can arrive while the PDF is pending, each fetch uses its own allowance, and the shared cache stays empty. See [private tests](test_private.py).

- **A rejected open could download a PDF with the last available retrieval.** Reserve both retrievals together. Verify immediate HTTP 429 with Retry-After, zero upstream calls, and continued cached access in [hosted tests](test_odp_hosted.py).

- **Opening a new document used to replace a full-width preview with a split reader.** Keep one workspace, show verification beside the document number and fill the drawings pane in place. Compare the article, toolbar and pane positions before and after verification on desktop and mobile in the [progressive opening tests](web/tests/progressive.spec.ts).

- **Equation bars displayed Mathematica labels.** US12647040B2, PDF page 13, column 11, shows three pairs of bars around I with subscript pk in equations (1) and (2). Check the [normalization regression](test_normalization.py) and inspect both equation numbers. Unrecognized annotations must still raise a warning.

- **The footer category selector can cover the whole dialog.** The global picker style makes selects transparent and absolutely positioned. Keep the report selector visible in normal flow and exercise Cancel, category selection and Send in [footer tests](web/tests/footer.spec.ts).

- **Automatic diagnostic emails need visible disclosure without interrupting reading.** Link the home notice to Privacy, show the reference after acceptance and avoid sending the same issue repeatedly. See [browser checks](web/tests/automatic-reports.spec.ts) and [mail checks](test_bug_reports.py).

- **Automatic mail can crowd out reader feedback.** Preserve the final manual allowance and the draft after a rate limit. The [footer tests](web/tests/footer.spec.ts) check the suggested retry delay.

- **Reference numbers can resemble figure labels and ordinary numbers.** Keep figure links independent. Check 200 on US12500000B2 page 4, including rotation, and retain the possible-match qualifier. Never infer absence from a missed detection.

- **Whole-document copying can duplicate excerpts or drop collapsed inventors.** Build the header from available metadata and copy each original section once. Keep claim preambles and exclude reader controls, generated trees and highlight markup.

- **A filing serial is not a publication number.** Check the US12500000B2 parent and same-filing links separately. Keep unsupported and conflicting targets unlinked and never derive relationships from citations.

- **Plain callouts and small labels can disappear.** Check unbolded 44 and 46 in US5044980A, lettered 3a in US5279576A and both 210 and 218 in US12500000B2. Keep distinct locations separate and avoid treating figure captions and measurements as component references.

- **EP drawing numbers can look like page numbers.** Show standalone drawing order separately and open the whole PDF without guessing a page. In EP0066899B1, check five claims, continuation of claim 1, and the absence of invented paragraph labels. For EP3820579A1 retain the original edition and show the related WO number as unavailable offline.

- **An EP package can contain only a bibliographic record.** Check EP3820579A1 without inferring a missing PDF is a different WO edition. Keep EP3668146B1's equation warning visible. Private EP requests must not populate the saved library or bypass a cooldown.

- **An EP bibliography can leave readers without the application text.** The WO preview opens a separate publication after checking the EP reference. Try EP3820579A1, open WO2020012442 and use Back. [Browser regression](web/tests/wo.live.ts) also checks that OCR and machine translation warnings survive Copy All.

- **Some WO publications open with no drawing pane.** In the local WO drawing preview, WO2023108697A1 now opens with four sheets. [Browser checks](web/tests/wo.live.ts) cover source-page identity, wraparound, reload and full PDF fallback for a single uncorroborated label.

- **Switching from US to EP or WO required another local reader.** The main loopback reader accepts all three. [Browser tests](web/tests/combined.spec.ts) switch editions in one workspace, follow an EP bibliography to WO in private mode and verify that US controls return.

- **A verified release could omit WO and EP dependencies.** The archive builder and startup verifier now require the international adapters and both reviewed data files. [Package tests](test_package.py) check tampering and omissions. [Hosted tests](test_hosted_international.py) cover access, link validation and shared budgets.

- **The line counts and amber bars did not explain which words needed checking.** The reader distinguishes printed rows from unmapped passages. Numbered labels show the PDF row. Amber markers show the reader passage with dashed PDF context. Checked against US9542677B1, PDF pages 8 and 9.

- **Comparing printed columns required repeated zooming and navigation.** Link columns pairs Text and PDF scrolling and column selections. The linked PDF wheel follows mapped lines in reading order. Fit column follows the selected column. Independent navigation remains the default. [Browser checks](web/tests/folio.spec.ts) cover both directions.
- **US20260363976A1 flagged its sole drawing for review.** Paragraph [0013] introduces the figure and [0014] identifies Fig. 1. [Offline replay](test_unnumbered.py) verifies PDF page 2 without assigning a printed sheet number or changing the source inputs.

- **A repeatable warning can survive a cache rebuild.** [Offline validation](DOCUMENT_VALIDATION.md) reports review findings independently of revision equality and groups repeated problems by diagnostic.
- **Unnumbered notices looked like missing patent columns.** Named buttons now open the original correction certificate or disclaimer. Unresolved body pages still warn separately.
- **A missing custom chemical character could leave a silent blank.** Show an image or explicit placeholder, identify omissions in copied text, and link the nine reviewed claim positions to the printed pages. Keep the original warning when image availability is uncertain.
- **Embedded formulas prompted a drawing sequence warning on two chemistry records.** The reviewed US11597701B2 and US20260382726A1 PDFs contain no separate drawing sheets. Only those exact editions and scans get this decision. Inline image availability remains independent.
- **Front matter and formula pages were mistaken for drawings.** The reader now checks printed page sequences before reporting missing sheets. The [nine-edition replay](RETRIEVAL.md#us-documents-without-separate-drawing-sheets) includes two controls with real drawing sheets.
- **Denied image requests left claim formulas unavailable.** Reviewed PDF excerpts cover US20260382516A1 claim 1, US20260367509A1 claims 1 and 6, and US20260358288A1 claim 19 for the saved revisions. Unreviewed structures retain the warning.
- **Repeated chemical structures can point to an earlier occurrence.** Candidate matching checks trailing prose and printed order from the end of the claims. The sensor example points to page 13 even though earlier pages repeat the structure. Suggestions remain labeled for verification.
- **Certificates of Correction blocked claim image detection.** Verify each trailing certificate against the grant before locating the claim terminator. Keep automatic suggestions labeled as issued with a direct link to the correction. Unverified attachments still block detection.
- **A split structure could block earlier claim images.** The reader now follows a supported printed continuation to the adjacent column, preserves both fragments in order and links the source pages. Groups of consecutive images with unclear boundaries still show omissions.
- **A gap near the end of the claims hid earlier structures.** Resume on distinct neighboring structures with consistent surrounding prose and printed order. Isolated earlier formulas, ambiguous repeats and distant description pages can still lack a suggestion.
- **Column splitting cut through wide chemical diagrams.** Detect isolated full-width application claim structures before splitting the page. Keep the printed labels and the possible-match warning. Repeated groups that span pages still need separate boundary checks.
- **Long certificates blocked chemical image suggestions.** Verify consecutive numbered headers before opening the original diagrams. Preserve omissions on unreadable or inconsistent sequences and on attachments over the 12-page limit.
- **Small first fragments could disappear at a page break.** Preserve a short zigzag chain with a verified next-page continuation. Reject broken strokes, isolated rules and incompatible pages. The result remains a possible match.
- **Adjacent chemical images blocked the final compound list.** Match the two grant groups together when the printed continuation, widths and text identify both source positions. Retain uncertainty for ambiguous groupings.
- **Older patents lost chemical images with leading zeros.** US9000161B2 and US8309718B2 use eight-digit grant numbers in image filenames. Keep ambiguous PDF locations unresolved even when source filenames pass validation.
- **Several structures can share a single source image.** Preserve the full printed group and its labels when a unique division agrees with source dimensions. Leave ambiguous divisions and unsupported full-width lists unresolved.
- **Variable whitespace hid paired claim diagrams.** Check rows separately and retain the PDF spacing when independent anchors agree. Reject uncorroborated changes in size or order.
- **Linux missed correction and page numbers.** Require a complete second reading when a resized counter loses its last number. Distinguish serif ones from capital I using stroke position and the upper flag. Keep warnings for unresolved pages.

### US11597701B2 · chemistry and interrupted downloads

The reader classified supported image links, custom symbols and CDX/MOL metadata as unsupported. Recognize only validated references, keep unknown markup and missing images explicit, and distinguish an interrupted PDF transfer from a failed text conversion. [Offline regression](test_chemistry.py) · [Reader messages](web/tests/chemistryWarnings.spec.ts).

### PDF recovery for US11597701B2

Opening the saved text-only edition should retry the PDF using its verified Google link. Keep the chemistry copy disclosure and six reviewed claim links on pages 201–203 when the claims match the reviewed content. [Regression tests](test_google_retrieval.py) also reject altered claims, duplicate IDs and unknown scans.

### Chemical image inspection and local freshness

Click or press Enter on a loaded structure or symbol to inspect it. Escape returns to the text. Only show confirmed PDF links for verified pages. Preserve labeled candidate links. Keep routine image exclusions near copying. Use the watched local launcher for port 8000.

### Inline symbols and absent drawing sheets

A linked symbol opens its printed page. Use its magnifier to enlarge it. Show “This document has no drawing sheets.” above the panes and in Drawings, with Text and PDF open by default.

### Chemical structure clicks

Use the image to navigate and the magnifier to enlarge. Restrict visual search to the surrounding printed passage so repeated formulas in different sections remain distinct.

### Chemical links after a denial

One refused image must not hide later cached images. A failed visual search leaves the PDF where it was. Keep the search range visible and retain the magnifier for manual comparison.

### Closely related chemical structures

Use adjacent printed diagrams and caption shapes to distinguish near-identical images. Navigation should also work when the first click is in the middle of a group. Missing evidence should leave the current PDF page unchanged.

### Appended notices

Check each page link with the PDF pane hidden. Keep the PDF page number distinct from the sheet position. Additional post-grant layouts and review proceedings need independent verification.

### Sparse pages mistaken for drawings

US12364702B2 has two graphs on PDF page 3. Pages 2 and 4 are front matter and specification. The gallery should show only page 3. Check that unnumbered single-sheet applications still open page 2, verified absence displays the no-sheets explanation, and unresolved page sequences keep the warning.

### Application pagination warnings

US20110178063A1 and US20240208972A1 jump from printed page 103 to 105. The links should open physical PDF pages 104 and 105 even with the PDF hidden. US20200192223A1 must retain both printed claims numbered 8 and the claim warning without a drawing warning.

### Linux application counters

US20050107420A1 and US20050228031A1 use raised digits that the Linux template can reject. In US20240208972A1 and US20240228493A1 narrow pages have different header pixels. Check that all four retain the no-sheets notice and that US20240208972A1 links PDF pages 104 and 105.

### Repeatedly duplicating a reader to compare references

Use the arrow for one reference, plus for a blank reader or Open multiple for pasted rejection text. Check that only selected numbers open, earlier windows are skipped after a blocked launch and the original document remains visible. See [browser checks](web/tests/multiple.spec.ts).

### Office-action numbers in Open multiple

Keep both publications across a comma with no space. Preserve the cited number beside a page locator or author initial. Exclude unsupported foreign patent labels, technical quantities and customer numbers. The [stress tests](web/tests/multipleStress.spec.ts) exercise all seven original reports in the dialog and check 3,600 synthetic rejection combinations in the parser.

### Extra blank tab after opening a batch

Reuse an empty reader for the first selection. Verified with the two-reference Seshan and Trang example on port 8000. [Browser tests](web/tests/multiple.spec.ts) cover tabs, windows and private mode.

### Search field shifted when hovering over reference actions

Keep button padding independent of hover. The toolbar regression checks every search action with empty and filled inputs at three viewport widths.

### Malformed citations and numeric distractions

Cases 6–8 now yield six unchecked OCR suggestions, six separator-only matches and no references from the administrative and measurement sample. On port 8000, approving only Seshan and Trang opened exactly those two cached documents.

### Private batch exceeded the session limit

Count confirmed handoffs instead of created windows. Keep excess selections and manual OCR approvals in the original reader for retry. The browser regression covers refusal, dismissal, resuming and retrying without resending the first reference.

### Large reader text responses slow opening on limited connections

Local gzip reduced 165 saved text payloads from 329.3 MB to 21.0 MB with identical decoded bytes. Verify progressive delivery through the hosting proxy before rollout.

### Wrong parent on US20260117133A1 (CR-DF689B3A2D04)

The parent table listed 18/650,514. Paragraph [0001] identifies 18/680,514. The family and priority links agree on US12530348B2. Verify the conflict warning and navigation in the saved-pair browser regression.

### Opening a US filing by serial

Entering 18/680,514 offers the application publication and grant separately. The serial test covers both choices and a missing match. Open multiple continues to ignore administrative serials in pasted correspondence.

### Filing coverage
The local public catalog covers supported editions through December 2026. Absence does not establish that a filing is unpublished. The September 22 grant choices disclose the missing withdrawal check.

After rollback, an open lookup tab offers Reload reader. A private reload starts a fresh session. An unavailable catalog must show an error without suggesting the filing is absent.

Repeated diagnostic emails require manual forwarding. A configured local reader now routes submissions directly to a private issue queue. Keep the copy option for delivery failures.
