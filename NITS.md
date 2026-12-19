# Google Patents viewer issues

These are reported workflow problems. Keep numbers stable, append new entries and record resolution evidence when verified. Requirement IDs refer to [SPEC.md](SPEC.md).

1. **Selecting and copying sections is cumbersome.** Copy mouse selections automatically. Give each paragraph, claim and section a single Copy button for the whole target. Implemented in M5. [Browser checks](web/tests/reuse.spec.ts) cover boundaries, numbering and rich formatting (R9).
2. **Section navigation is hard to reach while reading.** Keep section buttons visible at any scroll depth and jump directly to the chosen heading (R8). Numbered descriptions support paragraph entry and a dropdown. The Description menu lists source headings and the Claims menu lists claim labels. See [navigation checks](web/tests/reader.spec.ts).
3. **Recent publications frequently lack accessible drawings in the viewer.** Fetch drawing assets independently, fall back to verified PDF sheets, verify sheet coverage against the publication and distinguish unavailable assets from documents with no drawings (R2–R3). Rotate individual sheets and PDF pages using the buttons beside Back and Next (R7). [Drawing viewer checks](web/tests/drawings.spec.ts) cover direct figure navigation and fitting a single sheet within the pane (R7).
4. **Printed citations cannot be followed both ways.** Let readers select text to see its printed column and lines or paste an examiner’s citation to select the passage and verify it in the PDF. Keep PDF auto-opening optional and off by default. Warn when coverage is partial and mark gaps in the requested range (R10–R11). [Folio](FOLIO.md) now links grant text and PDF lines in both directions where mapping succeeds. Folio discovers numbered columns automatically on supported scans when first opened. Gray ≈ labels keep matched passages navigable when printed numbering drifts by a line. Amber bars mark unresolved passages. The [PDF controls](web/tests/pages.spec.ts) support dragging and zooming around a highlighted passage, direct page jumps and whole-page fitting. The optional margin guide repeats the column and line beside mapped text for quick review of examiner citations.

## Cited References feedback

**Sharing a reading location (R8).** Copy an edition and visible reading positions with [Share](READER.md#share-a-reader-view). Keep access independent of the link.

**Hosted browser controls (R13).** At Level 0 hide both browser management buttons. Verify retained local data and restricted-mode controls in the [hosted checks](web/tests/admin.mjs).

5. **Cryptic warnings make it difficult to verify a passage or report a bug.** Explain the impact, identify the affected numbers or formatting and include a one-click report for Codex (R12). Tested against US20230008565A1 and a failed lookup with a different document still visible.

6. **Shared drawing sheets make a specific figure hard to find.** Link unambiguous figure references to the drawing, fit separable figures individually and keep a whole-sheet view for verification (R7).

7. **The cover drawing appears twice in the drawing sequence.** Start on the matching figure in its original position, mark it as representative and retain the published sheet order (R7).

8. **Reading comfort varies with lighting and source material.** Offer appearance presets and separate PDF and drawing filters. Keep Original available for visual verification (R16). See [browser checks](web/tests/appearance.spec.ts).

9. **Back and Next were both disabled on a single sheet with two figures.** Follow the figure dropdown and include the selected figure in shared links (R7). Verified locally on US20250213434A1, PDF page 2.

10. **Two edition copy buttons took up toolbar space.** Show the formatted number with a single small icon that copies the displayed value. [Clipboard tests](web/tests/reuse.spec.ts) cover grants, applications and manual fallback (R8).

11. **A page link highlighted the representative figure but showed the whole sheet.** Fit the matched region on arrival, with a separate whole-sheet link. Verified on US20250213434A1 (R7).

12. **Claim 4 appears inside claim 3 in US20260386463A1.** Provide separate selection and copying for the reviewed pair and explain the inline boundary with a link to PDF page 29 (R5, R9, R12).

13. **US7417077B2 selection failed at 4:32.** Verified the missing rows on page 7 and tested 4:3 through 5:1 in both directions (R10–R11).

14. **Related filings are buried in the description.** Show recognized relationships as a tree above the collapsible original wording and provide a jump to the original passage. [Regression coverage](web/tests/related.spec.ts).

15. **Claim relationships require jumping back and forth.** Show a collapsible dependency tree above the claim text with direct links to each source claim. [Regression coverage](web/tests/claimTree.spec.ts).
