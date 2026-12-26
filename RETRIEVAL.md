# M1 retrieval notebook

This is a standalone experiment. No reader, API, persistent application cache or Folio code is involved.

## December 12, 2026 — Pass 1 of 3

[Summary](evidence/2026-12-12/summary.csv) · [Per-document observations](evidence/2026-12-12/observations.csv) · [Request log](evidence/2026-12-12/requests.jsonl)

| Sample window | HTML IDs | Claim counts agree | USPTO PDFs | Google PDF links downloaded | Direct assets decoded / listed |
| --- | ---: | ---: | ---: | ---: | ---: |
| Grants 1836–1991 | 6/6 | 2/6 | 6/6 | 6/6 | 14/14 |
| Applications 2001–2005 | 6/6 | 6/6 | 6/6 | 6/6 | 50/50 |
| Grants Dec 2025–Sep 2026 | 6/6 | 6/6 | 6/6 | 0/6 | 0/83 |
| Applications Jan–Aug 2026 | 6/6 | 6/6 | 6/6 | 0/6 | 0/79 |

**PDFs.** Prefer the USPTO public download endpoint for further testing. All 24 PDFs opened but none yielded non-whitespace text in Poppler. Google exposed PDF links in the tested markup for only the 12 older records. All 12 agreed with USPTO page counts. Preserve these alternate PDFs separately for later geometry experiments.

**Drawings.** All 162 recent asset URLs returned HTTP 403. This is an access failure, not evidence of missing drawings. Prioritize automatic sheet identification in independently retrieved PDFs. On subsequent runs stop after the first denied asset per record and report the remainder as untested.

**Text.** All 24 Google HTML pages contained descriptions. The four earliest grants lacked separately marked claims. Use HTML as a candidate with explicit quality flags. In a separate preliminary access check the [USPTO product endpoint](https://api.uspto.gov/api/v1/datasets/products/PTGRXML) returned HTTP 401 without credentials. The portal landing page returned HTML, which does not establish XML availability. Official structured data remains unvalidated.

**Limits.** The sample deliberately uses round numbers and early annual publications. It cannot estimate population-wide reliability. Reviewed cover IDs and dates for the six recent grants and both application cohorts. Complete manual section, claim, passage and sheet comparisons across the manifest remain outstanding. Run two further passes on distinct later dates, compare changes, and resolve historical text gaps before accepting M1.

## Repeat a pass

Use Python 3.12, an isolated environment and Poppler's pdfinfo, pdftotext and pdftoppm on PATH. The first pass used requests 2.32.3, lxml 5.3.1 and Pillow 11.1.0. Use maintained patched versions on future runs. Unit tests and inspection are offline. The probe makes live public requests without credentials. Review provider limits before running.

```sh
python3 -m pip install -r requirements-probe.txt
python3 -m unittest
python3 probe.py
python3 inspect_run.py runs/20261212T193126Z
```

Replace the last path with the directory printed by the probe. Each run creates a new local snapshot of [the input list](manifest.csv), requests uncached responses and retains raw files outside Git. A remote cache may still respond. No retries in pass one, so first and final request outcomes coincide. A missing Google PDF link results in no request. HTML discovery and Google image availability are dependent. USPTO PDFs are requested independently by numeric ID, with no guarantee of kind code until the cover is checked.

**Evidence definitions.** Request logs contain UTC time, URL, elapsed seconds, byte count and SHA-256 for completed responses, including errors. The observations CSV reports PDF page counts and diagnostic text-layer byte counts, HTML section lengths after whitespace normalization, the first listed inventor, distinct numbered claims versus displayed count, and distinct decodable images. Poppler text is discarded after measuring the layer. No OCR is performed. A blank issue field means only that basic automated checks passed. Counts cannot establish fidelity, correct edition, sheet identity or absence of omitted material.

## Manual controls and fallback

Inspect the PDF cover and sheet sequence before rendering. Use the SHA-256 of the reviewed file and an ordered list of one-based PDF pages. For example, for the original 2001 application snapshot use

```sh
python3 sheets.py runs/20261212T193126Z/US20010000002A1/uspto.pdf e71520245738af4930dbd4f46e7df01c208736d82d682a38ececc75a61bd2d2d 2 3 4 5 6 7 8 9 10 11
```

The renderer reads only the local PDF. It rejects changed bytes and writes PNGs plus a page index under a new runs/sheets directory. Use a fresh output directory for each extraction. Recheck identity and page boundaries on new downloads before accepting changed digests.

- **US1A** — USPTO PDF page 1 shows a drawing, pages 2–4 contain text. Google listed three images. Its description contains obvious transcription defects and lacks separate claim markup. Avoid treating recovered historical HTML as authoritative.
- **US20010000001A1** — Cover confirms Clark et al., March 15, 2001. Visual review of all six PDF pages found no separate drawing sheets. Zero image links alone would be insufficient evidence.
- **US20010000002A1** — Cover confirms Ruf et al., March 15, 2001. Of 23 PDF pages, pages 2–11 are ten consecutive drawing sheets. Compared rendered output to the PDF in order with direct images disabled.
- **US12600000B2** — Cover confirms Tsuruta, April 14, 2026. The 15-page PDF has two front pages and eight sheets on pages 3–10. All nine listed image requests returned 403. Independently rendered and checked eight sheets in sequence. Compared HTML to the technical field on page 11, guide rail discussion on page 13 and end of claim 6 on page 15. Wording in those samples aligned, but HTML text extraction separated the suffix in reference numeral 28a. Preserve inline markup and review spacing before copying.

The two fallback examples use manually verified page ranges. They establish feasibility of extraction, not automatic identification of sheet boundaries.

## Automatic drawing extraction — December 12 snapshot

Reviewed all 442 PDF pages as contact sheets before tuning the detector. The [manual ranges](evidence/2026-12-12/reference.csv) are one-based and inclusive. Blank bounds mean no separate drawing pages. The [comparison](evidence/2026-12-12/drawings.csv) matches all 208 drawing pages across 24 documents in order, with zero extra pages. This is a development score on the same records used for tuning. Test unseen documents before relying on it.

- **19 documents, 204 sheets** had a complete printed sequence. Sheet labels come from OCR of narrow header crops only. The detector recognizes both modern and historical label order and checks numbering, totals and page continuity. No specification or claim text is produced. An OCR match alone cannot establish edition or legal accuracy.
- **Four historical grants** (US1A, US1000000A, US2000000A and US4000000A) yielded one candidate each. No printed number was assigned. **US20010000001A1** yielded zero candidates. All five retain warnings despite matching visual review. Without labels the detector estimates cover presence and looks for sparse pages before dense text. Sparse front matter or dense drawings can mislead it. Review the whole PDF when flagged, including pages outside the candidate list.
- **Scope** is local, trusted USPTO scans with one full-page bilevel image per portrait page. The tool preserves sideways figures in their original orientation. Mixed rotations, transformed scans, multiple layers, vector PDFs and landscape page layouts require separate review. It does not deskew, rotate or reconstruct pages. Unsupported inputs can produce a .error file. Only use completed indexes.

### Repeat offline

Use the Python setup above plus Poppler pdfimages and Tesseract with English data. Tested with Poppler 26.01.0 and Tesseract 5.5.2. Choose a fresh output directory.

```sh
OMP_THREAD_LIMIT=1 python3 drawings.py runs/20261212T193126Z runs/recheck
python3 check_drawings.py evidence/2026-12-12 runs/recheck
python3 -m unittest
```

The detector reads local USPTO PDFs only. The checker separately verifies PDF digests against the original request log, PNG hashes, page counts, order and ranges. It requires the exact snapshot. Each document folder contains original-resolution PNGs and an index with source digest, one-based PDF page, pixel dimensions, printed [sheet, total] when recognized, file digest and warnings. The extractor compares decoded PNG pixels to the embedded scan. The older sheets.py command remains available for manually selected page rendering.

## Independent drawing test — 50 additional US grants

On December 12, 2026, the frozen detector matched every drawing page in order for **46 of 50 grants (92%)**. The 34 documents with complete recognized sheet sequences all matched. Of 16 flagged for review, 12 matched and four differed. Keep warnings visible and provide access to the entire PDF even when a partial sequence exists.

| Page outcome | Count |
| --- | ---: |
| Correctly extracted drawing sheets | 229 |
| Missed drawing sheets | 2 |
| Incorrectly extracted cover pages | 2 |
| Correctly excluded other pages | 346 |

Precision and recall both measured 229/231 (99.1%). The equal total counts conceal the errors. Three records had no separate sheets. All returned zero candidates and a warning. Counts measure page selection against visual review, not transcription accuracy for printed numbers.

### Discrepancies confirmed by inspecting the source pages again

| Grant | Reference PDF pages | Extracted pages | Observation |
| --- | --- | --- | --- |
| US334744 | 1–2 | 2 | Only the second of two sheet labels was recognized |
| US1965530 | 1–2 | 2 | Only the second of two sheet labels was recognized |
| US3739959 | 2–3 | 1–3 | The layout fallback included an illustrated cover |
| US4941077 | 2 | 1–2 | The layout fallback included an illustrated cover |

### Method and limits

Before acquisition, recorded [SHA-256 values](evidence/holdout50/frozen.sha256) for the detector and [sample](evidence/holdout50/keys.txt). Used Python random.Random(20261212) to select one integer uniformly from each successive block of 255,000 grant numbers starting at 1 through 12,750,000. No development records or replacements. This tests grants only. Applications, unusual PDF structures and later grant numbers need separate evidence.

The initial sandboxed requests failed to connect. All 50 public USPTO PDF downloads succeeded with network permission. The [attempt log](evidence/holdout50/attempts.jsonl) includes both runs. The [snapshot log](evidence/holdout50/requests.jsonl) contains successful downloads only.

Ran extraction in parallel with visual review. Reviewed contact sheets of all 579 pages independently of the detector output. Recorded [one-based page ranges](evidence/holdout50/reference.csv) and hashed them before scoring. Excluded cover illustrations and corrections. This was a single visual review, with larger views for disagreements. Checked PDF and PNG hashes, page counts and ordering. The detector was unchanged throughout. See [document scores](evidence/holdout50/drawings.csv) and [page predictions](evidence/holdout50/predictions.jsonl).

### Repeat

Use the offline setup above. On a fresh checkout, python3 fetch_holdout.py requests the fixed sample from the USPTO. Previously acquired files are reused. Check source hashes before comparing any new download to this snapshot.

```sh
sed 's|  detect.py|  evidence/holdout50/baseline/detect.py|;s|  drawings.py|  evidence/holdout50/baseline/drawings.py|' evidence/holdout50/frozen.sha256 | shasum -a 256 -c -
shasum -a 256 -c evidence/holdout50/manual.sha256
OMP_THREAD_LIMIT=1 python3 evidence/holdout50/baseline/drawings.py runs/holdout50 runs/holdout50/recheck
python3 check_drawings.py evidence/holdout50 runs/holdout50/recheck
```

The checker writes comparison.csv and exits 1 for page discrepancies. Four mismatches are expected on this frozen version. Future changes can use these cases for regression tests. Use a new independent sample for the next accuracy estimate.

## Drawing fixes and regression results

Reproduced each of the four failures with the original detector before editing it. Archived that code under [baseline](evidence/holdout50/baseline/) with hashes matching the original freeze. The working detector now checks a wider historical header region and recognizes a printed United States Patent masthead on sparse unbarcoded covers when no ordinary sheet sequence was found.

When recognized labels agree on the expected start and total, the detector also returns sparse candidate pages before or between those labels. It does not assign missing numbers. US334744 and US1965530 now include PDF page 1 with a null printed label and an incomplete-sequence warning. US3739959 and US4941077 exclude page 1 and retain their review warnings. A label conflict, dense page, unrecognized cover or missing trailing sheet still requires checking the source.

| Regression set | Exact page sets in order | Sheets | Review flags |
| --- | ---: | ---: | ---: |
| [Original documents](evidence/2026-12-12/retest.csv) | 24/24 | 208 | 5 |
| [Former holdout](evidence/holdout50/retest.csv) | 50/50 | 231 | 16 |

Only the four identified results changed. These are regression results. The earlier 46/50 remains the independent score for the original algorithm. Test the revised version on new documents before estimating its reliability.

## Structured text audit

The [audit](evidence/2026-12-12/text-audit.csv) verifies the saved HTML digest and publication ID, then checks claim counts, numbering, visible claim starts, paragraph labels and formatting elements. Empty review fields indicate no structural alarm. The checks cannot prove fidelity, catch every truncation or verify full claim wording.

- All 24 HTML documents had descriptions. The four earliest grants lacked separate claim sections. The other 20 had as many numbered claim blocks as declared. US20050000001A1 illustrates why the block count alone is insufficient. PDF page 16 shows cancelled claims 8–10 grouped together, then 11, and ends with 22. Preserve the grouped range and its status in a single block.
- Twelve applications used paragraph markers. In two documents, relying on para-num alone skips seven printed labels. Visual checks confirmed US20260050000A1 page 28 [0003] and US20260100000A1 pages 20 [0081, 0083], 21 [0088, 0089, 0096] and 23 [0110]. Their HTML uses numbered list items. The audit reports these as candidates and ignores zero-valued wrappers. Preserve original labels and provenance before rendering or copying.
- The audit counts MathML, subscripts, superscripts and tables without flattening them into prose. Manual equation and table fidelity checks remain open. No PDF text was generated by OCR.
- On December 12, anonymous GET requests to the USPTO product URLs ending in [PTGRXML](https://api.uspto.gov/api/v1/datasets/products/PTGRXML) and [APPXML](https://api.uspto.gov/api/v1/datasets/products/APPXML) both returned HTTP 401. No credentials were supplied. These responses establish neither product validity nor XML coverage. Authenticated comparison remains pending.

### Reproduce with the original snapshots

Use new output folders. The test suite skips local fixture checks when the corresponding snapshot is absent.

```sh
python3 -m unittest
python3 drawings.py runs/20261212T193126Z runs/dev-retest
python3 check_drawings.py evidence/2026-12-12 runs/dev-retest
python3 drawings.py runs/holdout50 runs/grants-retest
python3 check_drawings.py evidence/holdout50 runs/grants-retest
python3 text_audit.py runs/20261212T193126Z evidence/2026-12-12
```

## Text fidelity review — 24 records

[Per-document results](evidence/2026-12-12/fidelity.csv) · [Audit code](fidelity.py) · [Regression tests](test_fidelity.py)

Checked both HTML and PDF digests against the original download log. The checks below use the HTML as the electronic source. Page numbers are one-based positions in the corresponding local USPTO PDFs. Visual inspection used rendered pages, with no OCR of patent text. The local records are indexed by the key in [observations.csv](evidence/2026-12-12/observations.csv).

### Automated coverage

- All 975 explicit paragraph markers had a following element with the matching number. Seven additional numbered list items previously confirmed against the PDFs remain flagged separately. Do not promote arbitrary list items to paragraphs.
- Across 20 records, 392 numbered claim blocks had ordered labels and matching visible starts, including one grouped range. No claim-text element fell outside a numbered block. These checks cannot detect every omission within a block. The four earliest grants still have no structured claims.
- The two 2001 records contain 150 apparent inline paragraph prefixes alongside marker attributes. Sixteen begin directly before FIG. or FIGS. without a space. These are review signals. Do not remove genuine numbered content automatically.

### Visual references and implications

| Publication and PDF pages | Observations |
| --- | --- |
| All 12 applications, first description page after the front matter and sheets | Each prints [0001]. Ten HTML records use that exact first marker. US20010000001A1 p2 and US20010000002A1 p12 use [1] with a separate leading 1. in the body. Keep original attributes distinct from verified display labels. |
| US20010000002A1 pp13–14, 16 | The exponent in g/m² is superscripted. In [0055] the PDF separates the label and FIG. 1 while HTML runs the prefix and figure reference together. |
| US20010000001A1 pp4, 6 | Paragraph [0029] preserves subscript placement in C₃H₇Br, CH₃CH₂CH₂Br and CH₃NO₂. Checked claims 1–2, 8–9 and the last claim for boundaries. |
| US20020000001A1 pp10–11 | One printed reference list spans two pages. HTML has a caption table and a data table. The 25 numbered entries preserve three-column order across the break from 33 to 34. The final data row has one entry, followed by a blank cell spanning three columns. Preserve sparse rows. |
| US20260100000A1 pp20–21, 23 | Compared 14 MathML elements including fractions, exponents, a matrix product and the separate word “where”. Preserve the symbols as published, including the differing denominators in the two inverse tangent expressions. Element counts are not equation counts. |
| US20260150000A1 pp14, 16 | One numbered expression and three conditional expressions appear as MathML. The conditions alternate with their actions in a single-column table. Preserve inequality signs and row order. |
| US20050000001A1 p16 and US12600000B2 p15 | Verified the end of claim 7, grouped cancellation 8–10 and start of 11 in the application, plus the boundary between grant claims 5 and 6. Never manufacture separate bodies for the cancelled range. |

The mathematical signatures in the tests are diagnostic shorthand. They ignore whitespace, some grouping elements and invisible multiplication marks. Preserve the original MathML. No browser rendering, clipboard fidelity or full-document word-for-word comparison is established here. The tests that use the snapshot skip if it is absent. The synthetic controls still run.

### Repeat offline

```sh
python3 fidelity.py runs/20261212T193126Z evidence/2026-12-12
python3 -m unittest test_fidelity
```

## USPTO XML follow-up

See [XML feasibility](XML.md) for the six live access tests, sample comparison and correction certificates.

## Passage comparison — December 12 snapshot

Checked three short passages for each of the 24 records against visual readings of the [USPTO PDFs](evidence/2026-12-12/requests.jsonl). The [reference excerpts](evidence/2026-12-12/passages.csv) use one-based PDF page numbers. [Results by edition](evidence/2026-12-12/passage-results.csv) separate text presence from availability of a structured last claim.

| Group | Early | Middle | Final | Printed last label matched structured claim |
| --- | ---: | ---: | ---: | ---: |
| Historical grants | 5/6 | 5/6 | 4/6 | 2/6 |
| Earlier applications | 6/6 | 6/6 | 6/6 | 6/6 |
| Recent grants | 6/6 | 6/6 | 6/6 | 6/6 |
| Recent applications | 6/6 | 6/6 | 6/6 | 6/6 |

**68 of 72 excerpts matched.** Twenty-two documents matched all three. Twenty had separate claim blocks and all twenty matched the printed last claim number. These are short, targeted checks. A match does not validate every word, prove alignment at a particular printed line or establish an exact count of claims.

### Reviewed exceptions

- **US1A** — All three excerpts failed. The description has extensive transcription errors, including the inventor's surname at the end of page 4. The PDF identifies John Ruggles. The HTML bibliographic inventor agrees, but the transcribed signature does not.
- **US1000000A** — Page 3 shows the printed claim continuing through the load-bearing function of the tire strips. HTML breaks off mid-word and joins witness text. Both earlier excerpts matched. Flag the claim as incomplete.
- **US2000000A and US3000000A** — All six excerpts appeared in the descriptions. Neither has separately marked HTML claims. Printed claims 3 and 21 respectively cannot be selected reliably by HTML claim number. In US3000000A the printed reference following OTHER REFERENCES on page 10 is also absent from the end of the HTML description.
- **US12550000B2** — The final claim ends on page 35. Page 36 contains a certificate of correction addressing foreign priority data on the title page. Retain the complete PDF and link the certificate separately. The excerpt check says nothing about whether the correction is reflected in HTML metadata.

Also visually checked grant numbers and issue dates against the historical records on PDF pages 2, 2, 2, 5, 1 and 1 in manifest order. All six agreed with the snapshot. This does not verify every bibliographic field.

### Method and repeatability

Read early and middle passages from the body and a late passage from the final claim or closing text. For short documents two selections can share a page. No PDF OCR was used. [passages.py](passages.py) verifies input hashes and edition IDs through the fidelity audit, collapses whitespace, and looks for ordered, case-sensitive excerpts. The last excerpt must occur within the last numbered claim when present. Without claim markup, the probe searches the remaining description and reports missing structure separately. Repeated phrases are possible. The check never creates a citation or inserts PDF words into the HTML.

```sh
python3 passages.py runs/20261212T193126Z evidence/2026-12-12
python3 -m unittest test_passages
```

Keep all four historical records in the sample. Continue to expose verified PDF pages, mark unverified text and missing claim boundaries, and evaluate alternate structured sources. Do not apply an age cutoff. Repeat the comparison on the two later retrieval days after checking the corresponding input logs and reviewing any changed editions.

## Older grant cover identification

The local reader accepts a trailing period after a complete cover identifier, as observed on US5679388A. Where the cover lacks a kind code, the fallback requires a verified structured grant edition ending in A, a matching labeled patent number and an independently matching printed issue date. A bare request number alone cannot establish the edition. Unresolved or contradictory identifiers remain unavailable. Only the cover identifier region is used for this check. See the [offline API and conflict tests](test_older_scans.py).

For US5279576A the first cover reading returned `US0052795764,` and `Jan, 18, 1994`. Visual inspection confirmed the final A and January 18 issue date. When a lone identifier ends in an extra 4 after the expected grant digits, the reader checks the labeled number and date against the structured record, then reads the cover band again at higher resolution. The second reading must explicitly show the complete expected identifier including A. A conflicting number or date still blocks the PDF and drawings.

## Recent publication stress test — December 13, 2026

[100 applications from November 12 through December 3](evidence/recent100/README.md). All 100 PDFs verified after cover recognition improvements. The reader returned 1,067 sheet images across 99 records. 82 records opened without warnings, up from 67 on the same files. [Details and unresolved warnings](evidence/recent100/results.csv).

## Single unnumbered drawing page — US20250213434A1

The original PDF (SHA-256 `cd4a780fbe6e4b81918453f3c7df137775f318138757d85ac37c34e0fbe81e0b`) has 32 pages. Visual review confirmed that page 2 contains both photographs and no printed sheet number. The density detector counted 50 occupied rows, exceeding its cutoff of 40. Page 3 begins the specification. The structured drawing descriptions at paragraphs 0042 and 0043 correspond to FIG. 1 and FIG. 2.

For an A1 publication with a detected cover and no sheet labels, accept page 2 only when its application header matches the edition and date, page 3 starts with printed paragraph labels 0001 and 0002, and recognized figure labels match the full ordered list of individual figure descriptions. Keep the printed sheet number null. Preserve the existing warning and candidates if corroboration fails. [Regression tests](test_unnumbered.py) include synthetic conflicts and an offline replay with both original inputs pinned by digest.

### Second saved capture of US20250213434A1

The local API started before the single-page verifier was installed. Reported revision `bcb43d2ed4a6e1053ffe1fc169202d4e5d6b9ded3821219b79fc8869847e35d5` used the older paragraph-boundary processor, had no normalized text diagnostics and returned no sheets. The HTML and PDF hashes differed from the first capture. All 32 extracted page scans matched the previously reviewed scans byte for byte. Offline replay and the restarted local service produced `60c6b7c4c42ebe90966256d82eb6ecaf6c0a31bcf253871bc4220d0e53ed47f8`. Only the drawing record changed. [The snapshot regression](test_unnumbered.py) checks the original warning, both labels on page 2, absent printed sheet number, preserved source and text records, and repeat processing without retrieval. The pinned inputs remain outside Git.

## US7067468B2 drawing review · 2026-12-19

Saved revision `0b79e63591f4c513431e62340d62229695c9c9a6a1841112d0eed99a4903197b` returned no sheet candidates and an unverified sequence warning. The HTML identifies US7067468B2 and the normalized diagnostics are empty. Verified SHA-256 digests against the saved manifest before replay.

- Google Patents HTML — `792dd64195fe0c3e8d438989b31d2efa92d2f4e3ee0b4d77efd7b5f406effead`
- USPTO PDF — `40a4583aedb8ff3fc2ec930ba3f481224bdbae8c953d3b1ff2f1162b03fc7693`

Visually checked all five PDF pages. The cover identifies US 7,067,468 B2, June 27, 2006 and explicitly states “26 Claims, No Drawings”. Pages 2–5 contain printed columns 1–8, including tables and claims. There are no separate drawing sheets. Only this edition and PDF digest qualify for the reviewed absence in [service.py](patent_reader/service.py). The detector still reports uncertainty for unverified empty sequences. [Offline tests](test_api.py) check both identity constraints and replay the archived revision when available.

### Automatic declaration check

The [offline regression](test_no_drawings.py) disables the manual exception for US7067468B2. On the 2560 × 3300 bilevel cover the isolated right-column line reads “26 Claims, No Drawings” in both segmentation modes. The 26 numbered HTML claims agree. The following four scans have printed pairs 1–2, 3–4, 5–6 and 7–8. The automatic result is `confirmed_absent`. A conflicting figure reference or an unreadable pair restores review in synthetic variants.

Scope is limited to B1/B2 grants with the supported scan geometry, a detected cover and a matching structured edition. Unsupported layouts, extra front matter, uncertain printed headers and incomplete evidence continue to require review. One positive replay does not establish general accuracy.

## Chemistry publications without separate drawing sheets

The reviewed PDF for US11597701B2 declares “24 Claims, No Drawings” on the cover. PDF page 2 continues the references. Pages 3–204 account for consecutive column pairs 1–404. The reviewed US20260382726A1 PDF has a cover and 66 consecutive numbered body pages, verified from the page headers on PDF pages 2–67. Neither file contains a separate drawing sheet. Chemical images are interleaved with text, including the claims.

The reviewed no-sheet decision requires both edition and exact PDF digest in service.NO_SHEETS. A different scan is evaluated independently. The saved revision replay in test_api.py checks that the earlier warning remains in the previous revision and that the HTML, text diagnostics, metadata and PDF stay intact.

## US documents without separate drawing sheets

The nine-edition chemistry replay uses saved HTML and PDF inputs. Set NO_SHEETS_CACHE to the local cache directory and run `python -m pytest -q test_no_drawings.py`. The test copies inputs to temporary caches, disables reviewed PDF exceptions and forces fresh drawing extraction. It checks a second cached open, prior revision retention and preservation of the other artifacts.

| Edition | Printed evidence | Expected separate sheets |
|---|---|---:|
| US11878977B2 | 5 Claims, No Drawings on the cover, front matter through page 3 | 0 |
| US10899736B2 | 43 Claims, No Drawings on the cover, front matter through page 18 | 0 |
| US12286443B2 | 20 Claims, No Drawings on the second front page | 0 |
| US20190233392A1 | Body pages 1–28 immediately after the cover | 0 |
| US20200369669A1 | Body pages 1–96, with grouped canceled claims in the electronic record | 0 |
| US20240300963A1 | Body pages 1–64 immediately after the cover | 0 |
| US20260367509A1 | Body pages 1–79, with drawing used as a lithography operation | 0 |
| US20260382516A1 | Printed sheet labels and figure references | 12 |
| US20260358288A1 | Printed sheet labels and figure references | 3 |

This evidence covers the tested US portrait scan layout. Missing or conflicting page evidence, figure references and ambiguous digits leave absence unconfirmed. The detector does not determine whether a publication's inline chemical images are available.

### Offline adaptive retrieval and chemistry replay

The US11597701B2 report used HTML SHA-256 fa69bc71e9c6f2d0b6e522ab1bed9d238c7ca7534e09ace25a09e17a8ed7d660. Its claims and those of the original reviewed HTML both serialize to the same fingerprint in the [review table](patent_reader/chemistry.py). The saved Google scan passed the cover, issue date and geometry checks. The browser replay verified six ordered page links (201, 201, 202, 202, 203, 203), click navigation, 387 structure omissions and 16 symbol omissions in copied text.

The 263-page source-selection replay dispatched 215 public PDF requests concurrently with HTML, selected 47 Google candidates and used the public PDF after HTML once. Separately, the 48 saved Google files yielded 34 approved scans, 13 public-first routes and one rejected mixed-width application (US20250213434A1) with a verified public fallback. In US8672134B2 both scans have individual one-page correction certificates on pages 20 and 21. Their original headings were visually checked against the edition and counters. Across 98 additional chemistry HTML/PDF records the catalog recognized 20,090 references. US6603008B1 has unitless image dimensions and remains unverified. Catalog checks do not establish image availability.

For reproducible fixture tests set GOOGLE_PDF_FIXTURES to the directory of paired .html, .google and .uspto files, CHEMISTRY_REPORT to the saved report HTML and CHEMICAL_PDF_CACHE to a disposable copy of the nine-edition image cache. Run test_google_retrieval.py, test_google_geometry.py, test_chemical_pdf.py and test_chemical_locations.py with pytest. Keep these files outside Git. These results measure offline behavior only.
