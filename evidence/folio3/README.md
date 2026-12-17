# Third blind sample · late columns and repeated wording

The frozen [processor](processor.txt) matched **16 of 35 lines** in both directions and **7 of 16 two-line lookups**. No returned result pointed to a different pinned passage. Nineteen lines were unavailable. Only one returned line carried ≈, the first example in the optical density table at US7008692B2 14:30.

| Target | Unqualified match | Approximate match | Unavailable | Total |
| --- | ---: | ---: | ---: | ---: |
| Description | 6 | 0 | 4 | 10 |
| Claims | 9 | 0 | 13 | 22 |
| Table rows | 0 | 1 | 2 | 3 |
| All single lines | 15 | 1 | 19 | 35 |
| Two-line lookups | 7 | 0 | 9 | 16 |

## What failed

All eight grants passed identity checks. Seven produced maps. The two older 2320 × 3408 scans account for eight missed lines and four missed ranges. Header discovery accepted columns 1–8 only. The fallback for displaced headers reads single digits only. US4873700A has a partial map that excludes the sampled pages 63–64. US5626108A produced no scan map and its sampled pages 26 and 28 both fall outside the detected sheets. Extending header detection would allow these pages to reach later checks. Matching their content still needs testing.

Among the remaining eleven withheld lines, three failed the grid check, three had row-count conflicts and five were unresolved. Both passages involving italic species names in US11166997B2 were unavailable. US9037969B2 and US11845527B1 returned every sampled passage. See [individual scores](scores.tsv), [diagnostics](diagnostics.tsv) and [per-grant outcomes](cases.json).

## Multi-digit header and alignment replay

The [development replay](replay.tsv) matched 34/35 individual lines in both directions, including 14 approximate matches. Lookup found 15/16 ranges, five approximate. All eight grants produced maps. The original blind scores above remain the baseline. On the first two benchmark sets the prior mapped spans and associated line records stayed identical. These comparisons do not verify every new span outside the sampled passages.

The [position regressions](replay.mjs) check the four formerly missing pairs on the older grants. US4873700A 50:45–46 matches directly. US4873700A 51:5–6 and US5626108A 23:24–25 and 28:14–15 remain approximate. All three table lookups target complete rows and carry ≈. Final claims benefit from the printed terminal ornament as an additional boundary. The numbered list containing italic species names also required handling a detached period.

The [one remaining gap](replay-diagnostics.tsv) is US11166997B2, PDF page 18. In column 26 the printed 20 is at y = 1158. The measured pitch is about 41.57 pixels. Claim 3 starts on a row centered at y = 1220.5, about 21 pixels from either projected line 21 or 22. The earlier reference uses physical row order. The grid conflicts with that count. The reader retains ≈ for 26:20 and withholds 26:21 and 26:20–21.

## Interpretation and replay

The [plan](plan.md), [candidates](keys.txt), [public input hashes](inputs.json), [printed references](references.psv) and [occurrence pins](positions.json) precede scoring. A single reviewer visually checked the printed pages and used surrounding claims and table order to distinguish repeated passages. Pins count whitespace-stripped UTF-16 units. For example, US10050054B2 42:25 targets the second device level in claim 9. The same phrase occurs in claim 2. There was no separately scorable numbered formula in the reviewed material.

Selection and lookup test the same phrases, and ranges reuse the adjacent pairs. The scorer checks page, column, line and phrase inclusion. It does not test exact selection boundaries or PDF.js fallback. The sample deliberately targets difficult passages. Do not extrapolate these results to all grants or compare directly with a tuned replay.

Run offline from the repository root with retained inputs and local scan dependencies. The benchmark checks source hashes and verifies that cached maps equal cold maps. Preserve these blind results when developing fixes.

```sh
.venv/bin/python benchmark_folio.py --sample folio3
diff -u evidence/folio3/replay.tsv runs/folio3/scores.tsv
diff -u evidence/folio3/replay-diagnostics.tsv runs/folio3/diagnostics.tsv
.venv/bin/python -m pytest -q test_folio_benchmark.py test_older_scans.py test_folio_layout.py
node --test evidence/folio3/replay.mjs
```

For missing snapshots, opt in to anonymous retrieval with `.venv/bin/python fetch_folio.py --sample folio3`. Keep raw documents and computed maps under ignored runs/folio3.
