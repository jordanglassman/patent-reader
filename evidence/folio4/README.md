# Fourth blind sample · claim ranges, equations and tables

The [frozen processor](processor.txt) matched **27 of 44 individual lines** in both directions and **13 of 20 two-line lookups**. All returned results were unqualified and included the expected occurrence on the correct printed page, column and line. No incorrect return was observed. All 20 editions passed identity checks and 19 produced a scan map.

| Target | Correct | Approximate | Incorrect | Unavailable | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Claim lines | 27 | 0 | 0 | 13 | 40 |
| Numbered formulas | 0 | 0 | 0 | 2 | 2 |
| Table rows | 0 | 0 | 0 | 2 | 2 |
| All individual lines | 27 | 0 | 0 | 17 | 44 |
| Two-line claim ranges | 13 | 0 | 0 | 7 | 20 |

The 18 randomly drawn grants supplied 25/36 matching claim lines and 12/18 matching ranges. The two targeted zoom lens grants supplied 2/4 matching claim lines and 1/2 matching ranges. Each individual phrase was scored twice, once for selection and once for lookup. Ranges reuse the same claim phrases. Do not sum these as independent observations.

## Findings

- US4539951A produced no map. Discovery accepted all seven header pairs on PDF pages 11–17. No page passed grid calibration. The last page has all 13 gutter marks and a fitted pitch of 40.32 pixels, below the 40.5 minimum. This prevented alignment of 13:5–6. Test tighter spacing under independent geometry checks before changing the bounds.
- US7026569B2 returned 15:4 but withheld 15:5 and the combined range. Eight of nine measured regions on line 5 were assigned text. US8066081B2 12:20 had eleven of twelve assigned. Inspect these partial word matches and line breaks alongside the unmatched claim pairs in US5180368A, US7804652B2, US9446170B2 and US12016958B2.
- Both lens grants had two measured ink regions at the targeted equation, with no assigned text. The two tables were also withheld. At US6522476B2 10:35 two distinct physical rows rounded to the same line number. The printed 35 is closest to the STOP row. The other table probe is US7804652B2 10:10. These four cases need separate layout tests.
- See the [individual results](scores.tsv), [withheld line diagnostics](diagnostics.tsv) and [per-grant outcomes and timings](cases.json). Coverage here concerns the scan matcher. The benchmark does not exercise the PDF.js fallback, exact selection endpoints, or copy formatting.

Two independent cold runs produced identical scores, diagnostics and per-grant statuses. Warm reads matched cold results byte for byte.

## Alignment replay

After development on these cases, the [updated scores](replay.tsv) show all 44 individual lines returned the intended occurrence in both directions. All 20 ranges also matched. The original blind results remain above. These replay counts measure regression coverage on known examples.

| Target | Unqualified | Approximate | Unavailable or incorrect |
| --- | ---: | ---: | ---: |
| Claim lines | 36 | 4 | 0 |
| Numbered formulas | 0 | 2 | 0 |
| Table rows | 0 | 2 | 0 |
| Two-line claim ranges | 18 | 2 | 0 |

US4539951A 13:5–6 and US12016958B2 24:10–11 retain ≈. The first has compressed print on a full sheet. The second has a continuing word across a break where the fitted line grid skips a slot. Both depend on local agreement with a gutter mark. Both zoom lens grants retain ≈ on the formula and table targets. At US6522476B2 10:35 the highlighted row reads “STOP INFINITY 0.700”. The neighboring row is farther from the printed 35.

The [offline replay tests](replay.mjs) check the original occurrence pins, direction, page, qualifiers, and complete formula and table selections. All previous scores on samples 1–3 stayed unchanged. Across the four retained sets, all 47,212 previous text spans kept their offsets and coordinates. Eleven existing lines now carry ≈ at a local grid conflict. The matcher added 1,183 spans. Only the sampled targets were checked individually.

## Method and replay

The [plan](plan.md) and [20 keys](keys.txt) were frozen before anonymous retrieval. No replacements were made. One reviewer visually inspected the printed pages before scoring and recorded [phrases](references.psv) and [structured text positions](positions.json) in whitespace-stripped UTF-16 units. Repeated phrases were distinguished using adjacent wording, claim numbers and table entries. For example, the STOP row follows surface 8 with radius 43.222. The structured source uses a straight apostrophe for the printed apostrophe in US12016958B2. Formula positions are nearest printed grid slots, with typography flattened for matching. No body OCR was used.

This small sample emphasizes late claims and includes two deliberately selected grants. It does not establish general accuracy. Preserve this baseline when using the passages to develop fixes.

Run from the repository root with local scan dependencies and the retained inputs. The benchmark verifies the [input hashes](inputs.json) and compares cold maps with their cached bytes. Only for missing snapshots, opt into public retrieval with `.venv/bin/python fetch_folio.py --sample folio4`. Keep raw artifacts under ignored runs/folio4.

```sh
.venv/bin/python benchmark_folio.py --sample folio4
diff -u evidence/folio4/replay.tsv runs/folio4/scores.tsv
test "$(wc -l < runs/folio4/diagnostics.tsv)" -eq 1
.venv/bin/python -m pytest -q test_folio_benchmark.py test_folio_alignment.py
node --test web/tests/*.unit.mjs evidence/folio4/replay.mjs
```
