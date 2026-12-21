# Level 2D offline comparison

**Keep HTML as the default.** XML supplied useful paragraph labels directly, preserved some mathematical spacing and identified missing chemical images precisely. In this sample, the existing HTML reader reached the same label sequences after PDF checks and returned five additional approximate table citations.

The panel contains **34 grants and 45 applications** from the frozen Level 1C study. Each of the 79 triples passed SHA-256 checks and publication identity and date checks. This panel excludes the 21 editions without XML. It measures fidelity where both sources exist. It cannot measure retrieval coverage or establish that either source is always accurate.

## Text and printed evidence

| Check | Findings |
| --- | --- |
| Abstract and description | All 79 pairs matched after removing whitespace. This comparison ignores paragraph boundaries. |
| Claims | All 1,385 blocks matched in order, label and text after removing whitespace. All 1,171 claim reference texts agreed in order. Eight grants had an extra introductory statement before the first XML claim. |
| Spacing | Collapsing runs to a single space retained five differences in three editions. See below. |
| Reviewed excerpts | Both sources matched 39 of 39 previously reviewed passages in 13 editions, including the last claim excerpts. All 13 final claim labels matched. |
| Paragraphs | XML supplied 6,652 numbered application paragraphs. Before automatic PDF checks, 19 HTML editions differed. The existing verifier resolved all 19. Both sources matched the printed number sequences for 5,859 labels in 37 editions. No complete independent reading was available for 793 labels in eight editions. Matching numbers alone cannot prove paragraph boundaries. |
| Tables | Both contained 113 table groups across 14 editions. Seven editions differed on ordered rows, blank cells or spans. Two still differed on nonempty cell grouping, US8275201B2 and US7008692B2. |
| Equations | Both contained 61 math trees in 12 editions. Two differed in tree structure, including HTML figure wrappers that the reader removes for math. Including layout attributes exposed a third difference. HTML reported 214 unsupported layout attributes across US9246398B2 and US9359325B2. XML retained explicit spacing dimensions. |
| Chemical notation | XML preserved six extra nested subscripts in US8975923B2. Superscript sequences matched. Four editions referenced 206 chemical images absent from the saved XML. HTML also contained unsupported chemistry markup. |

### Visual checks on the saved PDFs

- US20180000016A1, PDF pp. 14–15. Table 1 has a single printed title above grouped columns. The sources differ in empty offset cells and span structure. Claim 7 shows the ammonium charge next to the subscript. HTML inserts a space between them. Other spacing differences involve the lens expressions in US7019912B2 claims 1, 2 and 7 and the silicate charge in US20260385345A1 claim 26. Those four differences remain unadjudicated.
- US20260150000A1, PDF p. 16, paragraph [0054]. Both trees retain the three conditions alternating with the three actions in the printed table. This check covers order and comparison signs.
- US20260358288A1, PDF pp. 9 and 13. Formula (II) is visible in the description and claim 19. Both normalized claim texts omit the image. XML flags a missing structure. Do not rely on text alone for this claim. The other affected editions are US7960591B2, US9359325B2 and US20260367509A1.
- The [previously reviewed correction to US8672134B2](XML.md#correction-certificates) remains a reason to retain appended PDF pages regardless of text agreement.

## Printed line citations

The audit reconstructed the Folio maps separately for each source and scored selection and reverse lookup against 134 reviewed lines in 27 grants. Both directions gave the same outcome on every target. The reference sets contributed 64, 47 and 23 lines from Folio 1–3. Folio 4 had no overlapping XML cases. Two ambiguous Folio 1 references stayed excluded. This is a replay of reviewed examples, not an independent blind trial.

| Outcome | HTML | XML |
| --- | ---: | ---: |
| Correct without qualification | 114 | 114 |
| Correct with approximate qualifier | 19 | 14 |
| Unavailable | 1 | 6 |
| Returned wrong passage or coordinate | 0 | 0 |

Both withheld US11166997B2 at 26:21. XML also withheld five table targets. The [isolated spacing experiment](test_quality_audit.py) supplied one separator between adjacent row children in temporary XML copies. It recovered US7019912B2 at 6:60, US9359325B2 at 42:30, US7008692B2 at 13:15 and 14:30, and US11166997B2 at 22:10. All five remained approximate. The experiment did not change the reader.

**Next step.** Test an alignment-only representation of cell boundaries with explicit offsets back to the original text. Verify it on independent tables, browser selections and copied citations before considering integration. Keep the approximate qualifier. Separately address missing structure images before depending on either text source for chemical claims.

## Offline reproduction

Use the installed project environment with the pinned Level 1C files. From the repository root run the following commands, replacing the placeholder with the path printed by the first command.

```sh
PATENT_READER_OFFLINE=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -B quality_audit.py
.venv/bin/python -B quality_report.py "PATH_PRINTED_ABOVE"
PATENT_READER_OFFLINE=1 .venv/bin/python -m pytest -q test_quality_audit.py test_redbook.py test_redbook_replay.py test_passages.py
```

The [audit](quality_audit.py) keeps derived caches and a digest-named JSONL under the ignored runs/odp-level-2d directory. The [CSV exporter](quality_report.py) validates that file and all 79 input triples against the pinned manifest. The [citation scorer](quality_folio.mjs) reuses the reader's map verification and reviewed reference positions. Where claim introductions shift positions, translation requires exact equality of the remaining compact body and another phrase check. No reference is located by searching for a convenient occurrence.

The run's JSONL SHA-256 is `d495d7ac79095e244da6376d9177cd2b0829d2d7c0c7de6421ed3789cc3da6c3`. All checks operated on local sources. No live lookup, authentication, deployment, normal reader cache or PDF transfer setting was involved.
