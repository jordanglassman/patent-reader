# Blind follow-up · later columns and claims

The unchanged [scan processor](processor.txt) returned the expected passage for **36 of 67 sampled lines** in both directions. All 36 were unqualified. No returned passage was confirmed wrong. The other 31 targets include eight blocked before mapping by PDF identity verification. Both cold replays produced identical [scores](scores.tsv) and [diagnostics](diagnostics.tsv). Cached results matched cold results byte for byte.

| Probe | Matched | Unavailable after identity check | Identity unverified | Total |
| --- | ---: | ---: | ---: | ---: |
| Description lines | 22 | 4 | 4 | 30 |
| Claim lines | 14 | 16 | 4 | 34 |
| Equation | 0 | 1 | 0 | 1 |
| Table cells | 0 | 2 | 0 | 2 |
| All individual lines | 36 | 23 | 8 | 67 |
| Two-line lookups | 18 | 10 | 4 | 32 |

All 16 candidates returned both [public inputs](inputs.json). Of 14 automatically verified grants, 13 produced a scan map. On those 13 grants, description probes matched 22/24 and claim probes matched 14/24. The three complex probes were withheld. Each two-line query reuses the individually tested phrases. Each direction checks the same sample.

## Original findings

1. Four claim ranges failed the physical row-count audit. Inspect US8086509B2 34:15–16, US10927914B2 10:15–16, US11290754B2 22:30–31 and US10156944B2 12:20–21 against the nearest printed markers. Preserve uncertainty when row spacing does not establish the number.
2. Short final sheets in US6037895A 23:1–2 and US7625077B2 16:5–6 lack the five observed gutter marks required for the current grid. Check whether independent local evidence can support a shorter run.
3. US7019912B2 has unresolved claim text at 10:10–11, equation (2) at 2:28 and a numeric cell at 6:60. US9359325B2 has unresolved description text at 41:20–21 and a table cell at 42:30. The map does not give a more precise cause. Table probes refer to the row nearest the printed marker. Typeset rows can have different spacing from the gutter.
4. Automatic PDF identity verification withheld US4548249A and US5679388A. The printed front-page numbers agree visually with the requested numbers. No manual override was applied. US5159751A passed identity verification but produced no scan map. Inspect its header placement before extending layout support.

## Claim recovery replay

The [updated scores](claims.tsv) retain the original references and occurrence pins. Claim lines improved from 14/34 to 26/34 in both directions, including eight qualified matches. Across all types 48/67 lines and 24/32 ranges matched, including four qualified ranges. All six targeted ranges passed the [claim regressions](claims.mjs) for selection, lookup, qualification, page and vertical position.

- US6037895A 23:1–2 and US7625077B2 16:5–6 passed the short-sheet checks without qualification.
- US8086509B2 34:15–16, US10927914B2 10:15–16, US11290754B2 22:30–31 and US10156944B2 12:20–21 retain ≈ because earlier row counts conflict with the grid.

All 21,960 previous spans and corresponding line records across both benchmark sets stayed identical. The new run added 82 unqualified and 494 approximate spans. Only sampled targets were reviewed individually. This replay uses development cases. See [remaining gaps](claims-diagnostics.tsv).

## Older grant replay

The [historical regression](older.mjs) checks US4548249A, US5159751A and US5679388A. The first cover had a labeled number and date, the second grant had displaced column headers, and the third identifier was followed by a period. All three papers required per-page geometry. All twelve sampled lines and six two-line ranges matched in both directions where applicable. The reader retains ≈ at US4548249A 6:6, US5159751A 3:20–21 and US5679388A 7:6.

The [updated scores](older.tsv) show 60/67 individual lines matched, including 12 qualified results. Claim coverage is 32/34 and description coverage is 28/30. Of 32 range probes, 30 matched including seven qualified ranges. All 16 grants yielded maps. These figures reflect development on this sample. Only the original table above represents blind scoring. The [seven remaining gaps](older-diagnostics.tsv) are in US7019912B2 and US9359325B2.

## Layout replay

The [layout scores](layout.tsv) cover all 67 sampled lines in both directions, including 15 approximate results. All 32 ranges matched, including seven approximate results. This is a development replay using the original occurrence pins. The blind measurements above remain unchanged.

The [full-row tests](layout.mjs) check printed page, vertical position, selected content and round-trip citation for the seven previously withheld lines. US7019912B2 10:10–11 continues after the last distinctive claim wording. US9359325B2 41:20–21 includes an italic journal title. Both ranges now match without qualification. US7019912B2 2:28 (equation) and 6:60 (table), and US9359325B2 42:30 (table) retain ≈. The printed spacing differs from ordinary prose. Lookup selects the formula with its label or the whole table row.

Both benchmark sets retained every previous span and associated line record. Only sampled passages were checked individually. Fresh cases are needed to estimate precision on unfamiliar layouts.

## Scope and replay

See the [plan](plan.md), [candidate list](keys.txt), [visual reference phrases](references.psv), [occurrence offsets](positions.json) and [per-grant results](cases.json). A single reviewer read printed passages before scoring and disambiguated repeated wording using nearby text and claim numbers. Pins count whitespace-stripped UTF-16 units. The shared scorer checks whether the selected phrase maps to the expected page, column and line, and whether lookup includes that same occurrence. The equation probe checks the structured expression, with subscripts flattened. This measures phrase placement only. It does not validate entire selection boundaries, mathematical rendering, browser interactions or the electronic PDF fallback.

The sample deliberately emphasizes later columns and claims. Only one displayed equation and two table cells were examined. These numbers cannot establish general accuracy. After using these cases for development, draw new cases for another blind estimate.

From the repository root, run offline with the retained snapshots and local scan dependencies.

```sh
.venv/bin/python benchmark_folio.py --sample folio2
diff -u evidence/folio2/layout.tsv runs/folio2/scores.tsv
test "$(wc -l < runs/folio2/diagnostics.tsv)" -eq 1
.venv/bin/python -m pytest -q test_folio_benchmark.py test_folio.py test_folio_headers.py test_api.py test_older_scans.py test_folio_layout.py
node --test web/tests/*.unit.mjs evidence/folio2/claims.mjs evidence/folio2/older.mjs evidence/folio2/layout.mjs
```

For missing snapshots only, opt in to anonymous retrieval with `.venv/bin/python fetch_folio.py --sample folio2`. Changed input hashes fail replay. Keep original documents and maps under ignored runs/folio2.
