# Google Patents viewer issues

These are reported workflow problems. Keep numbers stable, append new entries and record resolution evidence when verified. Requirement IDs refer to [SPEC.md](SPEC.md).

1. **Selecting and copying sections is cumbersome.** Copy mouse selections automatically. Give each paragraph, claim and section a single Copy button for the whole target. Implemented in M5. [Browser checks](web/tests/reuse.spec.ts) cover boundaries, numbering and rich formatting (R9).
2. **Section navigation is hard to reach while reading.** Keep section buttons visible at any scroll depth and jump directly to the chosen heading (R8). The Description menu lists source headings and the Claims menu lists claim labels. See [navigation checks](web/tests/reader.spec.ts).
3. **Recent publications frequently lack accessible drawings in the viewer.** Fetch drawing assets independently, fall back to verified PDF sheets, verify sheet coverage against the publication and distinguish unavailable assets from documents with no drawings (R2–R3). [Drawing viewer checks](web/tests/drawings.spec.ts) cover direct figure navigation and fitting a single sheet within the pane (R7).
4. **Printed citations cannot be followed both ways.** Let readers select text to see its printed column and lines or paste an examiner’s citation to select the passage and verify it in the PDF. Warn when coverage is partial and mark gaps in the requested range (R10–R11). [Folio](FOLIO.md) now links grant text and PDF lines in both directions where mapping succeeds. Folio discovers numbered columns automatically on supported scans when first opened. Gray ≈ labels keep matched passages navigable when printed numbering drifts by a line. Amber bars mark unresolved passages. The [PDF controls](web/tests/pages.spec.ts) support dragging and zooming around a highlighted passage, direct page jumps and whole-page fitting. The optional margin guide repeats the column and line beside mapped text for quick review of examiner citations.

## Patent Reader feedback

5. **Cryptic warnings make it difficult to verify a passage or report a bug.** Explain the impact, identify the affected numbers or formatting and include a one-click report for Codex (R12). Tested against US20230008565A1 and a failed lookup with a different document still visible.

6. **Shared drawing sheets make a specific figure hard to find.** Link unambiguous figure references to the drawing, fit separable figures individually and keep a whole-sheet view for verification (R7).

7. **The cover drawing appears twice in the drawing sequence.** Start on the matching figure in its original position, mark it as representative and retain the published sheet order (R7).
