# Level 2E offline reader results

**Keep HTML as the default.** The reader can use explicit table boundaries, nested subscripts and equation spacing from the saved documents without an ODP request. Missing chemical structures still require the published PDF.

## Citation checks

The [Level 2D panel](LEVEL_2D.md) was replayed with the same 79 XML, HTML and PDF triples. Only five results changed on its 134 reviewed line targets across 27 grants. Each changed from unavailable to approximate for XML. HTML results stayed unchanged. Selection and reverse lookup agreed on every target.

| Outcome | Previous XML | Current XML | Current HTML |
| --- | ---: | ---: | ---: |
| Correct without qualification | 114 | 114 | 114 |
| Correct with approximate qualifier | 14 | 19 | 19 |
| Unavailable | 6 | 1 | 1 |
| Returned wrong passage or coordinate | 0 | 0 | 0 |

The five recovered targets are US7019912B2 at 6:60, US9359325B2 at 42:30, US7008692B2 at 13:15 and 14:30, and US11166997B2 at 22:10. US11166997B2 at 26:21 remains unavailable in both sources. No confidence threshold was relaxed.

Three additional rows were checked visually in US12311137B2 on PDF pages 14, 15 and 16, at 11:20, 13:30 and 15:45. All three matched approximately in both directions and both sources. These post-development checks were selected from mapped rows. They are separate from the 134 targets and do not measure blind coverage.

The [matcher](patent_reader/folio_layout.py) splits words within each explicit cell for width comparisons only. It retains original row offsets and leaves the document, claim boundaries and clipboard text intact. Unexpected row contents fall back to literal word splitting. The existing Folio processor fingerprint includes this module.

## Chemical images

Both sources reference the same ordered TIFF filenames in the four affected publications. The saved XML and HTML lack the corresponding image bytes. The HTML contains external references. No external image was requested and no formula was inferred from adjacent text.

| Edition | Missing images | Claims containing omissions |
| --- | ---: | --- |
| US7960591B2 | 1 | None |
| US9359325B2 | 72 | 1 |
| US20260358288A1 | 9 | 19 |
| US20260367509A1 | 124 | 1 and 6 |

The document warning and accessible inline markers identify the omissions. Reader copy actions spanning a marker report the omission. Marker labels stay out of the copied passage and Folio text. Native selections outside the reader copy workflow may lack a separate notification. Refer to the PDF before reusing affected material. Recovering images from published pages remains open.

## HTML improvements and limits

- All 2,054 subscript blocks now agree in order and compact content, including six nested subscripts in US8975923B2.
- The HTML adapter retained 107 MathML spacing elements with 214 validated dimensions in US9246398B2 and US9359325B2. Unknown or invalid dimensions still produce diagnostics. Two editions retain math tree differences involving figure wrappers.
- All 1,385 claim blocks still agree when whitespace is removed. The previous five spacing differences, including the ammonium charge in US20180000016A1 claim 7, remain. Printed paragraph checks and the 39 reviewed passage results stayed unchanged. Cell measurement does not resolve every difference in visual table layout.
- The saved HTML-only Chrome check used US20260358288A1, US9246398B2 and US8975923B2. It confirmed the markers, claim copy warning, equation dimensions and nested scripts with external browser requests blocked.

## Reproduction

Use the pinned study and installed tools on this branch. The audit writes derived files to the ignored runs/odp-level-2e directory. Its JSONL digest for this run was `ed6e031b36724cedc643dc25a5e0df11d0e823705a33103f9c11f128178dc2ba`. Use the path printed by the audit for the CSV export.

```sh
export PATENT_READER_OFFLINE=1 OPENBLAS_NUM_THREADS=1
.venv/bin/python -B quality_audit.py
.venv/bin/python -B quality_report.py "PATH_PRINTED_ABOVE"
.venv/bin/python -B -m pytest -q test_quality_audit.py test_normalization.py test_redbook.py test_redbook_replay.py test_folio*.py test_package.py test_odp_local.py test_odp_benchmark.py
(cd web && node_modules/.bin/tsc --noEmit && node_modules/.bin/vite build --outDir ../runs/odp-level-2e/web)
(cd web && LEVEL_2E=1 node_modules/.bin/playwright test -c redbook.config.ts --output="$(mktemp -d)")
```

The browser suite uses a disposable local reader and test clipboard. No deployment, production cache operation or credential is involved.
