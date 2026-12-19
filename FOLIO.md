# Folio citation integration

The local reader uses **Folio · Patent Reader**, ChatGPT Sites version 4, source commit `fbaefdfc014eb0202475412a1687c0cd60c93e2f`. The hosted project and its audience are unchanged. The original checkout and independent reference documents stay under ignored `runs/folio-source/.sites-checkout`. The reader needs no Sites connection at runtime.

## Reading and verification

Select text in a grant description or claim. The citation bar shows its printed range. The ordinary selection copy still contains only the selected text. **Copy citation** copies the reference separately. **Show in PDF** opens the matching published pages. Enter a reference such as `1:20`, `1:19-20`, `2:67-3:1` or `col. 1, ll. 19–20` and press Return to highlight the corresponding passage and PDF lines. These examples work in US12500000B2. Lookup follows the citation in an open PDF pane. To open a hidden pane on lookup, check **Auto-open PDF** (off by default).

The [citation input parser](web/src/folio/citationInput.mjs) accepts one continuous reference, including compact forms, parenthetical references, line-first wording and ranges joined by dashes, “to”, “through” or “thru”. It consumes the entire field so a list of citations cannot silently become a longer range. A successful lookup sets a native selection in the text pane for keyboard copying. The PDF marks and canonical citation remain visible. Programmatic selection does not trigger mouse copying. Invalid references clear the previous lookup and leave no new highlights.

The **Margin labels** checkbox in the citation bar controls a separate, nonselectable guide beside the description and claims. It starts on. Each label repeats the printed column and line, with a tinted background at the first available line of each column. The guide takes the first mapped line in each group (1–4, 5–9, 10–14 and so on). It skips empty groups and suppresses overlaps. For example, if 45 is unavailable and 46 is mapped, the guide displays 46. A DOM range anchors the label at that line’s first mapped character. Resizing or changing font size moves the labels without changing the underlying coordinates.

Amber bars and circled warnings mark contiguous spans of non-whitespace source content outside the mapped lines. They follow the first and last characters on reflow. A selected gap uses a temporary highlight and leaves the source DOM and clipboard untouched. Description and claims have separate boundaries. Gap counts refer to passages in the HTML and cannot be equated with unresolved PDF slots. For example, a blank area on a printed page has no passage to mark. Hiding margin labels also hides these bars. Using the coverage popover to navigate restores them.

**Partial coverage** means some lines could not be established. The reader withholds a citation for a selection crossing a gap. Reverse lookup reports the first known unresolved line where possible. Try a narrower range and compare the highlighted passage with the printed PDF before using the reference. A mapped line is an algorithmic match. Only the samples described below have been checked manually.

## What was reused

- [Citation syntax and lookup](web/src/folio/citations.mjs), [PDF text-layer alignment](web/src/folio/mapping.mjs) and [the worker](web/src/folio/align.mjs) are adapted from Folio. The [reader adapter](web/src/folio/reader.ts) indexes literal UTF-16 text runs, omitting copy controls and decorative labels. It uses the existing PDF.js instance and applies page-relative overlays. The percentages are derived from PDF geometry. HTML wrapping does not determine a citation.
- [Scan alignment](patent_reader/folio_scan.py) adapts Folio's build-scan-map.py. Folio's prepared map was for US11620879B2 alone. Neither its headers nor its offsets transfer to a different file. The local adapter detects printed header pairs, measures the five-line ticks, matches unique word-width sequences in both directions and solves bounded intervals including discretionary breaks. Only complete, ordered, unambiguous rows are eligible. Unresolved or colliding rows remain gaps. There is no OCR of specification or claim text.
- The five original reference PDFs use unrotated 2560 × 3300 point pages containing matching bilevel images. We use existing Poppler pdfimages extraction, keeping original pixels and PDF units. Folio's original PyMuPDF page conversion to letter-size coordinates would misplace the overlays here. These pages have 67 printed slots per column. Those manual readings now serve as regression references. The software reads both header numbers on every candidate page.
- The 37-pixel width model uses installed Times New Roman on macOS and Liberation Serif on Ubuntu. The [font selector](patent_reader/folio_fonts.py) keeps regular, bold and italic faces in one directory. Ubuntu's fonts-liberation 2.1.5-3 package identifies the fonts as SIL OFL 1.1. No font is redistributed. The scan path also needs NumPy, SciPy, Pillow and Poppler. See [deployment](DEPLOYMENT.md) for installation and overrides. An independent geometry library comparison remains open.
- The reader retains its own normalized text, clipboard, PDF viewer, cache and anonymous retrieval. Folio's standalone server, import modal, ODP-related provider code and bundled PDF.js distribution would duplicate or conflict with these. No credentials, hosted data or private fixtures are packaged. The Folio checkout has no top-level reuse license. Confirm the rights and open-source notices before public distribution.

## Automatic scan detection

When a grant opens, [header detection](patent_reader/folio_headers.py) examines the edition-verified PDF already in the local cache. It checks page boxes, rotation, image count, bit depth, native dimensions and resolution with Poppler. Supported pages have one unrotated, 72 dpi bilevel image measuring 2560 × 3300 or 2320 × 3408 with matching media and crop boxes. Page-numbered extraction preserves PDF positions across skipped pages. A single scan map must have uniform dimensions across detected body sheets. No publication-date filter applies.

Two narrow header windows at y = 282–342 are compared with locally rendered digit templates. Their centers are x = 775 and 1748 on the wider layout and 698 and 1671 on the narrower layout. The gutter and column windows move by the same 77 pixels. The audit and overlays use the actual native page height. The detector checks ink height, centering, spacing and separation of the best digit match from alternatives, including a capital I. A pair must be odd then even, consecutive and consistent with the other pairs. Duplicate or conflicting sequences disable scan mapping. Without the first pair, at least two consecutive readable pairs are required. The origin is used to check consistency and identify gaps. Missing headers are never filled in. A page must also pass the independent gutter grid and text alignment checks to yield citations.

On 2320 × 3408 scans three clear pixel rows can separate two lines. Within anchored intervals the width solver also considers joined ff glyphs and double-resolution measurements for long alphabetic words. These alternatives affect measurement only. All offsets still refer to unchanged structured text. See the [older grant replay](evidence/folio1/README.md).

### Shifted paper scans

For 2320 × 3408 scans that fail fixed-position detection, inspect the header area for one isolated group of one or two digits on each side. Require consecutive odd/even readings, plausible separation and tilt, and agreement on the document origin across consecutive sheets. For touching digits, require a narrow ink bridge near the midpoint and two independent template matches. Reject leading zeros, partial groups and ambiguous glyphs. Missing headers stay missing. A mixed set of fixed and shifted readings is rejected.

Use the two observed heading centers to level a temporary measurement copy. Remove small isolated specks there and measure gutter marks in the resulting frame. Require a consecutive sequence beginning at 5 and a pitch of 40.5–42.6 pixels. Compressed pitch from 40.0 up to 40.5 pixels requires all 13 consecutive gutter marks and a maximum fit error of five pixels. A full-width listing may precede a run of at least six consecutive marks ending at 65 after a clear gap. On these partial grids and stretched sheets, measure from the nearest observed marker. Preserve the original fit on previously supported grids. A short final sheet needs at least two marks, a preceding calibrated column and no substantial body ink far below the last mark. Convert line box centers back to native PDF coordinates after auditing. The displayed PDF and structured text are unchanged.

The narrower observed header spacings use empirical width factors of 1.05 or 1.06. Structured claim text may have a clause immediately following a colon without intervening whitespace. Split tokens there for measuring widths while preserving literal character offsets. Allow one approximate row after a printed marker only when three preceding rows are mapped, physical spacing and offsets are continuous and the new row is within 0.55 of a slot. Qualify mapped rows more than 0.38 of a slot from the fitted grid. These checks have limited [historical regression coverage](evidence/folio2/README.md#older-grant-replay).

## Local map contract

The existing revision-specific PDF URL with the final segment replaced by `folio` returns a JSON map for a supported scan. The browser verifies each line against the detected page and column pair in `headers`. Skipped pages at or after the calculated body origin appear in `unknownPages`, which may include unnumbered attachments. HTTP 204 directs the client to try the existing PDF text layer in a worker. Unsupported image-only layouts remain unavailable. Rotated pages are excluded from electronic mapping. The browser checks the scan edition, PDF hash and SHA-256 of the actual rendered source runs. A failed check disables lookup. Each range is half-open in UTF-16 code units. Coordinates, page numbers and columns are one-based. Rectangles use the lower left PDF origin. The scan cache stores a content-addressed map with an SQLite pointer keyed by edition, detector, alignment, verifier, package, Poppler and font fingerprints, PDF and normalized text hashes. An empty cached result reuses the electronic fallback decision. Processing exceptions are not cached. Electronic maps live for the open document.

## Runtime verification

On scan map generation, [local calibration](patent_reader/folio_verify.py) can recover a borderline row when two observed margin marks five lines apart bracket exactly five regular row steps. The nearest row must be unambiguous at both ends. The original word-width and complete-text checks still apply. These thresholds are empirical and specific to the reviewed scan layout.

After alignment, a separate pass compares the proposed boxes to actual ink bands, checks nearby margin marks and walks the row centers independently, including rows with no text match. A skipped or repeated number in a sequence of regular steps breaks the run. The conflict persists until a close margin mark or a distinct layout break. A failed exact match remains eligible for approximate navigation only inside a run bounded by two high-confidence rows at most ten slots apart. Every physical row must have a complete, ordered text match with no missing substantive characters. Row spacing must stay within 20% of the fitted spacing and each center within 0.60 line of its proposed slot. At most one intervening slot may lack a physical row. That slot receives a between-rows flag with no rectangle or source offsets. A query ending or starting there expands to the neighboring rows before the round-trip check. The ≈ symbol follows approximate results onto the clipboard. The one-line tolerance is an estimate, not a measured error guarantee. Other rejected rows remain unresolved.

Within a complete interval bounded by independent anchors, a hyphenated alphabetic compound measuring at least 200 pixels may differ from the font estimate by six pixels. A merged pair ending in a single letter and digit such as “gain k2” may differ by seven pixels to accommodate smaller printed subscripts. Both allowances add one pixel. All feasible complete plans must still agree on each accepted region’s source boundaries. Anchor, line-break and geometry checks are unchanged.

When an earlier count conflict persists, two later printed markers can independently support approximate navigation. Require the same six physical rows between consecutive five-line markers, matching ink boxes, complete text offsets and no intervening substantive characters. Retain ≈ for recovered rows. The original conflict and any intervening gaps remain visible.

The final detected sheet may have only one to four markers. Require consecutive marks starting at 5 within two pixels of the preceding calibrated sheet’s grid and a short body ending near the final marker. Both column headers are still required. With only a single marker, restrict each column to a continuous run of three to five matched rows starting at line 1. Each center must be within a quarter of a line of the independently calibrated grid. See the [claim replay](evidence/folio2/README.md#claim-recovery-replay).

### Local checks near a printed marker

Three consecutive physical rows with matching boxes, continuous source offsets and a distinct nearest row at an observed marker can support approximate navigation. On displaced scans require the marker in the middle. On standard scans require a unique one-sided run of three off-grid matches. Reject unresolved ties, omitted text, and gaps in the measured rows. A single qualifying marker cannot supply coordinates for the rest of the column.

### Repeated claims and special layouts

Inside a gap bounded by matched text, compare overlapping 14-word sequences within the remaining claim text. Require distinctive widths, unique agreement in both directions and increasing offsets. On compact scans allow a consistent three-pixel difference in measured widths. A partly matched claim row can recover its leading words only when a unique partition reaches the aligned suffix. For a word split across one physical step with a skipped grid slot, keep source character offsets and audit each row independently.

For a continued numeric table, require a unique seven-row sequence of at least 26 measured regions between ordered prose anchors. A row must be distinctly closest to an observed numeral. When two table rows round to the same prose slot, recheck the selected box and adjacent physical rows at the table pitch before retaining ≈. See the [fourth replay](evidence/folio4/README.md#alignment-replay).

After the last unique match in the claims, continue within that column for up to 64 words only if at least 14 consecutive widths agree within three pixels. Stop at the first mismatch. A final row of five small star-shaped regions also permits solving the remaining interval from a prior aligned claim to the end of the structured claims. Require a complete width partition. Preserve literal offsets for list numbers with a detached period and for italic words printed against a preceding word. When the structured source marks italics, the bounded matcher can also measure those words using locally installed Times New Roman Italic. The optional font and layout code participate in cache invalidation.

[Layout matching](patent_reader/folio_layout.py) uses smaller type measurements and requires surrounding aligned text. For a ruled table, compare every word width across at least five rows and require a unique full body match. Only a distinctly nearest row at an observed gutter number can qualify. For one or two labeled equations, check each expression and label width and both surrounding gutter marks. A pair must have consecutive labels. A short following prose gap is allowed only for a pair with one complete width partition to the next anchor. For a table with wrapped cells, the first row can also qualify at a rule if the first six rows uniquely match at least 30 measured word regions between aligned text, with an observed gutter number. These matches retain ≈ in both directions. The coordinate refers to the whole row or numbered formula. Unmatched rows remain gaps. See the [layout replay](evidence/folio2/README.md#layout-replay).


For tightly spaced words, a region spanning 400 pixels or more triggers a second segmentation at a five-pixel gap threshold. This still requires the usual word-width and text alignment checks. Changing the verifier invalidates the derived map. Cached scans reuse this result. For electronic PDFs, the worker checks measured baselines before allowing a skipped slot to count as blank.

Each time a map opens, including cache hits, the browser checks the correspondence between line records, page rectangles and ordered text spans. It removes inconsistent matches. Entering a citation must reproduce the same citation from the returned text. A selection must also fall inside the reverse lookup for its citation. These checks catch inconsistencies. A systematic shift that agrees with all the evidence can still pass.

**US8429346B1, PDF page 9, column 2.** The closest rows to the printed 5 and 10 are five steps apart. The closest rows to 10 and 15 are only four steps apart. The local fit recovers 9–10. Although the next interval from 15 to 20 looks consistent by itself, the audit rejects the shifted run. The reader retains 11–19 for approximate navigation and resumes high confidence at 20. A lookup for 2:12 includes the matched rows on either side. Entering 2:10–20 highlights ten physical rows and displays ≈. The regression includes measured pixel bounds that run without a private cache, plus cached text and browser checks in both directions.

## Local validation on December 13, 2026

| Grant | PDF pages reviewed for column headers | High confidence | Approximate rows | Between rows | Unresolved slots |
|---|---:|---:|---:|---:|---:|
| US12500000B2 | 14–26 | 1,612 | 24 | 3 | 94 |
| US12600000B2 | 11–15 | 521 | 16 | 2 | 123 |
| US8326735B2 | 8–15 | 790 | 40 | 5 | 228 |
| US8429346B1 | 9–19 | 1,124 | 32 | 4 | 306 |
| US8734792B2 | 28–58 | 1,267 | 24 | 3 | 2,846 |

The reader counts approximate physical rows separately. Between-row positions do not add to the line count. Unresolved slots include non-prose, blank areas and pages without a calibrated grid. Confirmed internal blanks are counted separately by the mapper. These counts do not measure accuracy.

[Python checks](test_folio.py) compare ten printed excerpts (two per grant) with mapped text and boxes. Ten matched, zero disagreed and zero were unavailable in that sample. The sample was selected from mapped lines and cannot estimate performance on unseen documents. [Browser checks](web/tests/folio.spec.ts) exercise both directions, cross-page lookup, gap rejection, text fingerprint mismatch, zoom, resizing, copy and Folio's electronic swing grant. The original Folio mapping, grants and scan suites passed 55 tests. The standalone electronic reference at US6368227B1 col. 2, l. 5 also matched through Patent Reader. The adapter does not expose the standalone fixtures as user library entries.

### Additional local checks on December 13, 2026

Four grants outside the original five were replayed from saved structured HTML and PDF inputs in a separate offline library. The following spot checks were read from the PDF and exercised in Chrome in both directions.

| Grant | Detected PDF pages | High-confidence rows | Checked citation | PDF page |
|---|---:|---:|---:|---:|
| US12550000B2 | 21–35 | 1,707 | 1:15 | 21 |
| US12650000B2 | 7–15 | 1,098 | 1:20 | 7 |
| US12700000B2 | 18–35 | 2,189 | 1:20 | 18 |
| US12750000B2 | 22–39 | 1,643 | 1:20 | 22 |

The certificate of correction on page 36 of US12550000B2 was excluded. A separate header-only run over the 50 drawing validation PDFs detected 208 candidate pairs in 24 grants. The remaining 26 used a different image width. The two skipped trailing pages in the 24 grants were visually confirmed correction certificates. That run tested header discovery only, without independently validating every pair or mapping those PDFs to structured text. The sample informed digit spacing calibration and does not establish accuracy on future grants.

Run the following from the project root with the local cache and dependencies installed.

```sh
.venv/bin/python -m pytest -q test_folio.py test_folio_headers.py
node --test web/tests/*.unit.mjs
(cd web && npm run build && npm test -- tests/folio.spec.ts)
```

The [first blind passage benchmark](evidence/folio1/README.md) records the frozen references, replay steps and separate scores for selection and lookup. Keep these cases for regression testing. Use fresh documents for subsequent accuracy estimates.

The [blind follow-up on later columns and claims](evidence/folio2/README.md) records all 16 candidates, including identity failures. Claim coverage was lower than description coverage. The [third blind sample](evidence/folio3/README.md) exposed missing late columns on two older scans. The [multi-digit replay](evidence/folio3/README.md#multi-digit-header-and-alignment-replay) covers the two historical layouts. The [fourth blind sample](evidence/folio4/README.md) tested 20 fresh grants. The scan matcher returned 27/40 claim lines and withheld both equations and both table rows. The measured results apply only to the sampled passages.

Remaining M6 work includes wider held-out scan validation, additional layouts, independent header accuracy measurements, portability and third-party license review. Follow [the roadmap](ROADMAP.md) before making a broader accuracy claim.

## Linux font verification

Liberation Serif has different serif shapes from the printed headings. Direct pixel comparison rejected real pairs. For this family, compare normalized digit masks after Gaussian smoothing at 1.3 pixels using mean squared error. Require error at most 0.12 and separation from the runner-up of at least 0.035 for clean headers and paragraph digits, or 0.018 for shifted paper scans with two stroke weights. Keep the capital I control, both header readings, page sequence checks and complete paragraph sequence checks. Font files contribute to the scan processor identity. The bold face also keys paragraph and drawing checks. No document prose comes from glyph matching.

Offline replay with the Ubuntu faces on macOS, using the four frozen benchmark samples and the production JavaScript scorers, produced maps for 57 grants. One retrieval failure had no input pair. Of 316 scorable line and range lookups, 258 matched with high confidence, 49 matched approximately and 9 were unavailable. No returned scorable lookup was wrong. Two originally ambiguous references are excluded. Selection matched 217 of 222 scorable lines, with five unavailable. These results measure reviewed targets only.

The Mac font replay returned 314 of 316. Extra unavailable targets with Liberation Serif were 3:21 and 3:20–21 in each of US4548249A and US5159751A, plus 21:6, 21:7 and 21:6–7 in US11166997B2. Both profiles withheld 26:21 and 26:20–21 in US11166997B2. Keep these gaps explicit.

To repeat, set `PATENT_READER_FONT_DIR` to the installed Liberation Serif directory, then run `python -m pytest -q` and `python benchmark_folio.py --sample folio1` through `folio4` with frozen snapshots present. Compare scores in separate run directories since replay replaces the previous local results. The native Ubuntu checks covered US8429346B1 (including 2:10–20 and cached reopening), US4548249A, US20170265100A1 and US20260380856A1.

### US7417077B2 · column 4 line 3 through column 5 line 1

On revision `e81cef35dcaff7ae781bbd2c98c8367c9d2f57be6e63a5c8e495c5f516dc9363` the width matcher left rows 32, 49, 58 and 59 in column 4 without complete source spans. The blank after the heading could not be confirmed without row 58. Visual review of PDF page 7 against the gutter marks established the four spans, including the split within “substitute”. Page 8 starts with the continuation of “Additionally”.

The [scan adapter](patent_reader/folio_scan.py) requires the exact edition, decoded page pixels, body digest, measured row rectangles and reliable grid before using these reviewed offsets. Conflicting assignments still block the match. The ordinary overlap and margin audits run afterward. Line 57 passes the existing blank check and remains unavailable as an endpoint. [Browser regression](web/tests/folio.spec.ts) checks the full range, reverse lookup and 62 highlighted rows across both pages.
