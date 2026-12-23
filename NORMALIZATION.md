# Offline document normalization

The regular M2 adapter accepts structured Google Patents HTML and an exact resolved US edition. The [snapshot report](evidence/2026-12-12/normalization.csv) covers the December 12 retrieval pass. This step has no network or account dependency. [XML](XML.md) remains experimental. PDF input alone yields a diagnostic and no sections.

## Reproduce locally

Use Python 3.12 and install the development requirements in a virtual environment. With the original private snapshot present, run from the repository root.

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m patent_reader.normalize runs/20261212T193126Z evidence/2026-12-12 runs/normalized > runs/normalized.csv
diff -u evidence/2026-12-12/normalization-v3.csv runs/normalized.csv
```

The tests include synthetic controls. Snapshot tests skip when the local snapshot directory is absent. A fresh retrieval needs its own matching evidence directory. The batch command reads resolved rows in observations.csv and checks each available HTML file against requests.jsonl. It stops on a digest mismatch or unresolved record. A missing file yields a diagnostic. Use a separate output directory for each run. Only the summary belongs in version control.

## Reading the model

[Document and Node](patent_reader/model.py) serialize to schema 1 JSON. The revision combines the adapter version and HTML SHA-256. A missing source has no digest and cannot be used as a verified revision. Scope node IDs to edition, revision and schema. Source paths refer to the parsed tree. Retain original bytes for audit.

- Traverse sections and children in order. Text nodes preserve Unicode and whitespace. Treat all values as untrusted data. Render recognized node types only. The content helper concatenates text for auditing and loses layout, including fractions and table boundaries.
- Use the claim label for lookup. Claim text already includes visible numbering. Keep grouped cancellations together. The source for US20050000001A1 has 20 blocks and ends at claim 22.
- Paragraph labels come from explicit markers or reviewed list patterns. Grant paragraph IDs do not establish printed numbering. Keep the source spelling. Show a label once. Preserve repeated inline prefixes and exact hidden copies as attributes for audit. Check warnings before relying on ambiguous numbering.
- Diagnostics identify a section, source location or edition. Conflicting identities yield no sections. Missing or duplicated sections leave other unambiguous sections available. HTML recovery catches some malformed inputs. A clean parse alone cannot establish completeness or legal accuracy.

## Evidence and limits

All 64 available section bodies across 24 records matched the saved HTML after restoring separated labels and folding whitespace. All 392 claim blocks matched by raw label and whitespace-normalized text. Checks cover 982 labeled paragraphs, 18 math trees, three tables, headings and inline scripts. Seven list-based labels and 150 inline prefixes retain review warnings. The adapter separated 162 hidden label copies.

These comparisons measure transcription from HTML. The independent [PDF passage review](RETRIEVAL.md#passage-comparison--december-12-snapshot) still has four failures out of 72 checks. US1A, US1000000A, US2000000A and US3000000A lack separate abstract and claims sections. Preserve the supplied description and consult the published PDF. Never infer claim boundaries from prose. Correction certificates are not applied automatically. Repeat retrieval on two later dates remains part of M1.

## Underline support

The google-html-2 adapter preserves inline underlines. The four underlined initials in US8734792B2 previously produced unsupported element warnings. Opening an older cached revision rebuilds the text from stored HTML. The [version 2 report](evidence/2026-12-12/normalization-v2.csv) preserves the original 24-record counts and warnings with updated processor identifiers.

## Radar publication regression

The [version 3 comparison](evidence/2026-12-12/normalization-v3.csv) keeps the original 24-record counts and warnings. US20230008565A1 is a separate local regression. Its archived revision b41c5b4e5fda48713bd9c17a76af125378ced2f2aa8c8b11857c525cb71cbfef had 92 mstyle, eight malignmark and seven maligngroup diagnostics, plus two inferred label warnings.

Visual review of PDF page 75 (printed page 20, right column) confirmed [0294] and [0295] between [0293] and [0296]. [Review evidence](patent_reader/reviewed_labels.py) binds printed labels to edition, both artifact digests, source list IDs and page. A missing or different PDF or changed HTML restores the provisional status. Source text still comes exclusively from HTML. The HTML-only batch command cannot apply PDF-specific reviews.

The renderer interprets leading group markers in table cells, empty subscript bases, display styling and explicit fences. It unwraps figure links inside equations without changing the stored source tree. Unrecognized alignment contexts and unsupported styling retain a review diagnostic. All 121 equation text sequences were checked against the archived HTML. Visual spot checks included Expression 15 (PDF page 65) and F5 (page 78). This is not a complete mathematical or typographic verification of every printed formula.

## Multi-page list regression

For US20230176187A1 the archived revision fa3546397d1fd93f51785910be67d37bdecfea04b42546731495c7be502dbbf1 reported 16 list labels. Visual checks against the exact PDF confirmed the following locations.

| PDF page | Printed page | Right column |
| --- | --- | --- |
| 19 | 4 | [0053] through [0058] |
| 21 | 6 | [0079] through [0085] and [0087] through [0089] |

Both [0079] and [0080] repeat the same definition in print. Preserve both. Paragraph [0086] has its own explicit marker. The five unnumbered source list items among [0087] through [0089] carry equations and trailing prose. Retain them in their verified paragraphs, with the original text runs and source locations. Each reviewed label records its own PDF page. The text revision includes a digest of the review so that changes to labels, page references or continuation assignments invalidate the derived text.

### US20010000001A1 paragraph prefixes

The archived revision `119c01851d5a984e5657fe54528b38cb17231bbf646ec31f9b377aa7fe5d6415` reported 37 inline prefixes. Each HTML paragraph carries a marker such as `[1]` and begins with a matching prefix such as `1. `. Visual inspection of every paragraph start found a single four-digit bracketed number in print.

| PDF page | Printed paragraph starts |
| --- | --- |
| 2 | [0001]–[0009] |
| 3 | [0010]–[0022] |
| 4 | [0023]–[0030] |
| 5 | [0031]–[0037] |

[Reviewed labels](patent_reader/reviewed_labels.py) bind the correction to the edition, both artifact digests and each source element ID. Display and copy the printed label once. Keep the original marker in `source_label`, the literal prefix in `inline_prefix` and the printed evidence location in `pdf_page`. Other source pairs retain the diagnostic pending review. The [regression](test_normalization.py) compares paragraph children and checks the warning returns for changed inputs.

### Automatic checks for inline prefixes and list labels

The reader now runs a [printed-label check](patent_reader/paragraph_labels.py) on unresolved US A1/A9 paragraph warnings after structured HTML normalization. Exact manual reviews still take precedence. A standalone HTML replay has no PDF evidence and keeps its warnings.

The checker compares bracket and digit shapes only in the column margins and measured list indents of supported unrotated, single-image publication scans. The supported native sizes are 2320 × 3408, 2550 × 3300 and 2560 × 3300. It uses Poppler and the same local bold digit templates (Times New Roman or Liberation Serif) as the grant header reader. No prose, formula or claim comes from this comparison.

Require the entire ordered sequence of printed four-digit labels to agree with the structured paragraph numbers. Require at least three labels. An inline prefix must repeat consistently throughout the numbered paragraphs. An inferred list label must already fill a gap between explicit markers. Keep provisional diagnostics for missing or conflicting evidence, ambiguous list continuations or unsupported layouts. Retain source labels, prefixes, PDF page numbers and unrelated warnings. Cache the comparison by HTML, PDF and bold font digests and verifier version. Failed tool runs remain retryable.

The [offline tests](test_paragraph_labels.py) replay 37 and 113 inline prefixes without manual evidence. For US20260100000A1 the original cache revision `457603c37b8168e966556b353fcc52f55ea69409a8371cd2b229c810a0e4d4bb` contained six provisional labels. All 157 printed labels matched. Visual review confirmed [0081] and [0083] on PDF page 20, [0088], [0089] and [0096] on page 21, and [0110] on page 23. These page references are test evidence only.

### US2000000A drawing-first grant

The saved revision `f225b1f2f274e6c48bb0dab30cd797f6a90ad8c9c6c63740c8073a3acbf43f5f` had the published HTML but no accepted PDF. The [retrieval log](evidence/2026-12-12/requests.jsonl) records the three-page USPTO scan. Visual review confirmed the drawing on page 1, the same patent number and April 30, 1935 date on pages 1 and 2, the three-claim count on page 2 and all claim boundaries on page 3. There is no separate abstract.

The original snapshot and the reported HTML have different digests but identical description text. Each puts the preamble, three claims and signature in the description. [Review evidence](patent_reader/historical.py) binds the section split to the edition, reviewed HTML and PDF digests and expected source structure. Keep the preamble and signature outside the numbered claim blocks. Claim 2 spans two source paragraphs and omits material present in the right column of PDF page 3. Preserve both fragments and warn that the electronic claim is incomplete. Other transcription errors remain, including in the front matter. Do not reconstruct prose from the scan.

The [regression tests](test_historical.py) check recovery of the original cached revision, the exact source runs, retained warnings and negative controls. The HTML-only M2 snapshot report remains unchanged.

## Recent application regression sample

[Version 4 checks](evidence/recent100/README.md) cover dotted claim ranges and MathML padding. Preserve unconfirmed trailing lists as ordinary items. The second printed-label verifier supports deeper indentation and lower rows, and only promotes terminal items when every printed paragraph agrees. Missing, duplicated or out-of-order readings cannot clear existing diagnostics.

### Small capitals in US8293508B2

The saved revision `a675e6332e5fcd97b1739b99ed949a5c1e6e325be5845aa26a5a296923b2fbc7` had eleven unsupported inline elements in the two book references in source block `p-0031`. Visual review of PDF page 13, column 7 confirms full-size initials and smaller capitals. The HTML already supplies uppercase letters inside `smallcaps`. Preserve all characters, spaces, child nodes and source paths in `small_caps` nodes. For uppercase runs the reader uses 75% type to approximate the printed proportions. Mixed-case runs use the browser's small-caps variant. Rich copies include inline styling while plain copies retain the literal source. The `smallcaps-1` cache suffix triggers local reprocessing for affected inputs only. No re-download is required.

## Reviewed inline claim marker in US20260386463A1

Reported revision `37dd0afc50e6e10f0849c6435127fa478d47be1a039cee31c6e4932ee14a826d` has 19 HTML claim blocks. The third contains a bold 4 followed by a dependent-claim opening referencing claim 1. The next block starts with 5. Visual inspection of PDF page 29 (printed page 19, left column) confirms that the bold 4 occurs on the same line as the end of the preceding passage. There is no separate paragraph break before it.

For this exact HTML and PDF pair, the reader separates the passage for navigation and copying. It retains the original count and heading in the model and flags the inferred boundary for review. No punctuation or text is added. A different capture requires review. [Offline tests](test_inline_claim.py) verify unchanged literal runs, the source warning and the behavior with mismatched evidence. [Browser tests](web/tests/reuse.spec.ts) check the PDF link and individual copies.

## Level 2A offline XML preview

The [replay command](redbook_replay.py) expects the original local Level 1C manifest in `runs/odp-study`, results and events in `C-20261221T035635Z`, and the corresponding saved XML, HTML and PDF files. None of those private inputs belong in Git. The CLI validates the pinned manifest and acquisition logs. A missing or changed expected XML file stops replay. Only the 17 failed number lookups and four missing locators select saved HTML. Text can remain partial and the existing HTML warnings still apply.

From the repository root with existing development dependencies installed, run the following offline commands.

```sh
.venv/bin/python redbook_replay.py
(cd web && node_modules/.bin/tsc --noEmit && node_modules/.bin/vite build --outDir ../runs/redbook-web)
.venv/bin/python redbook_replay.py --serve
```

The first command prints a CSV audit. The last checks PDF cover identities and starts a separate reader at [127.0.0.1:18681](http://127.0.0.1:18681/#US12500000B2?cite=1:20). Allow time for the cover checks. Use the regular Cache selector to try US20180000016A1 for chemical notation, US20260100000A1 for numbered list items and equations, and US20050000001A1 for grouped claims. The XML source notice appears under the title. Stop with Control-C before running the browser tests, which start their own replay server.

```sh
.venv/bin/python -m pytest -q test_redbook.py test_redbook_replay.py
(cd web && node_modules/.bin/playwright test -c redbook.config.ts)
```

### Findings and limits

All 79 XML editions retained all three section bodies when ignoring whitespace for the comparison. The 1,385 claim blocks retained literal XML text and original labels. The model includes 6,652 numbered application paragraphs, 61 math trees, 113 column groups from 53 source tables, and 1,171 explicit claim references. Grant paragraph numbers remain source attributes only. Four editions reference 206 unavailable chemistry images. Preserve the warnings for US7960591B2, US9359325B2, US20260358288A1 and US20260367509A1. The presence of a text node does not establish that the rendered expression is complete.

The [snapshot regressions](test_redbook_replay.py) rebuild Folio maps from XML and independently checked PDFs. All 64 scorable page, column and line targets from 11 overlapping [Folio 1 references](evidence/folio1/references.psv) contained the reviewed phrase ignoring whitespace. Two ambiguous positions remain excluded. Four additional lines in US12500000B2 and US12600000B2 matched the expected excerpts. This limited replay does not establish complete printed coverage. The [browser tests](web/tests/redbook.offline.ts) inspect real reader output and clipboard payloads in a test clipboard. They do not read or modify the system clipboard.

### Annotated MathML bars

For Google HTML with semantics markup, the math-bars-1 text revision reprocesses the saved HTML offline. In a MathML row bounded by paired literal ❘ operators with matching Mathematica LeftBracketingBar and RightBracketingBar annotations, keep the operator nodes and their original source paths. The alternate labels remain in the archived HTML. Unknown attributes, additional content and unmatched annotations retain unsupported-element diagnostics. Reviewed against US12647040B2, PDF page 13, column 11, SHA-256 5e4367fe162547f6a0834a86584c18f8adba094060be34a03ae0fabeee6841f7.
