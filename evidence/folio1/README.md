# Folio scan benchmark · pilot 1

Of 14 [candidate numbers](keys.txt), 13 yielded paired public HTML and PDF inputs. Both requests for US12950535 returned HTTP 404. That candidate remains in the retrieval denominator only. See [input hashes and retrieval details](inputs.json).

## Results

| Task | Correct, unqualified | Approximate | Confirmed wrong | Unavailable | Unscorable |
| --- | ---: | ---: | ---: | ---: | ---: |
| Select a phrase → printed line | 61 | 0 | 0 | 15 | 2 |
| Enter a printed line → passage | 61 | 0 | 0 | 15 | 2 |
| Enter 2:44–46 | 10 | 0 | 0 | 3 | 0 |
| Enter 2:67 through 3:1 | 10 | 0 | 0 | 3 | 0 |

Folio returned the expected result for 61/76 scorable line positions (80.3%) in each direction and 20/26 ranges (76.9%). On the 11 grants with scan maps, those figures were 61/64 (95.3%) and 20/22 (90.9%). The directions share references and the ranges reuse line targets. These are overlapping observations.

For the 11 maps, median build time was 1.941 s (maximum 4.718 s). Median cached access was 1.02 ms (maximum 1.36 ms). Each repeat returned identical bytes. These local timings cover scan mapping and cache access, excluding retrieval, HTML normalization and display. See [per-document timings and processor fingerprint](cases.json) and [individual outcomes](scores.tsv).

## Follow-up review of column 1, line 20

Both initially ambiguous results are supported. The frozen blind scores above remain unchanged. This follow-up used a wider view after scoring.

| Grant | PDF page | Start of the reviewed row |
| --- | ---: | --- |
| US9246398B2 | 42 | there has generally been used |
| US10409358B1 | 9 | Compact models are an important tool |

On both pages, counting back five physical rows from 25 and ten from 30 gives the same row. The uninterrupted run has 43–44 pixels between row tops. The 20 marker is centered at y = 1158, near the bottom of the row spanning pixels 1125 through 1158 from the top of the page. The row centers are 1141.5 and 1185.5, so the upper row is closer by 11 pixels. The marker alone was hard to read in the original crop. The measured spacing and adjacent markers support the exact match. No threshold change was warranted.

The [geometry regression](../../test_folio.py) uses these measured bands without local files and rejects a simulated one-row shift. The [snapshot review](review.mjs) checks each page, vertical box, complete line boundaries and citation in both directions after browser verification.

## Width matching follow-up

In US7149966B2 page 6, “freestyle-editing” measured 244 pixels against a 238-pixel font estimate. This prevented the interval solver from resolving the split in “word-processor” at 2:43–44. In US9246398B2 page 42, “gain k₂” measured 101 pixels against a 108-pixel estimate for the flattened source. That mismatch at 2:63 blocked the complete interval through page 43, 3:1. Both exceeded their respective limits by one pixel.

After the [bounded adjustment](../../patent_reader/folio_scan.py), the [replay](revised.tsv) recovered all three targeted rows in both directions and both ranges. On the 11 supported scans, 64/64 scorable lines and 22/22 ranges matched. Across all 13 grants, the figures are 64/76 and 22/26. The two original ambiguous references remain separate. Comparing all raw maps found 21 additional spans and no changes to the 9,647 existing spans or corresponding line records. This is a regression result on cases used for development. Keep the blind results above as the original baseline.

## Older grant replay

US6148757A and US6685887B1 share the 2320 × 3408 layout. Both yielded three independently detected body sheets, starting on pages 5 and 4 respectively. The [updated replay](legacy.tsv) restored all 12 reviewed line targets and four ranges, including the split of “manifold” across pages 4 and 5 of US6685887B1. The two grants produced 219 and 218 mapped spans respectively. Only the sampled positions were checked individually.

Across 13 grants, 76/76 scorable targets matched in each direction and 26/26 ranges passed. The two originally ambiguous rows stay outside these totals. These are development regression results. The original blind scores and intermediate width-matching scores are preserved.

## Next validation

Use fresh grants for the next blind assessment. Include later pages, claims and difficult formatting. Retain this pilot for regression testing. Zero observed errors here cannot establish general reliability.

## Method and replay

The [sampling plan](plan.md) fixed the targets before mapping. Short [reference phrases](references.psv) were read visually from printed pages. [Positions](positions.json) identify the intended occurrence in structured text using zero-based UTF-16 offsets after removing whitespace. The scorer checks phrase identity ignoring case and whitespace and stops on drift. It checks page, column and line for a selection, and requires a lookup to include each pinned phrase on its expected row. This measures interior text matches. Exact selection edges, every word between anchors, and browser interactions remain untested. The page count comes from pdfinfo. The map verifier uses the scan model's own dimensions, so it does not independently validate page dimensions.

From the repository root with Folio dependencies, Poppler and Node installed, replay the retained local snapshots offline.

```sh
.venv/bin/python benchmark_folio.py
node --test evidence/folio1/review.mjs
diff -u evidence/folio1/legacy.tsv runs/folio1/scores.tsv
node --test web/tests/*.unit.mjs
.venv/bin/python -m pytest -q test_folio.py test_folio_headers.py
```

Only if snapshots are missing, opt in to anonymous public retrieval with `.venv/bin/python fetch_folio.py`. Originals and generated maps stay under ignored `runs/folio1/`. The offline runner checks the frozen hashes and edition identity. Public responses may change. If hashes differ, retain the baseline and prepare a separately reviewed sample.
