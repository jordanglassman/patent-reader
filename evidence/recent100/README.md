# 100 recent US application publications

December 13, 2026, US Eastern time. [Per-publication results](results.csv) · [Frozen order](manifest.txt) · [Request hashes and UTC timestamps](requests.jsonl).

| Check | Initial | After fixes |
|---|---:|---:|
| All four artifacts ready | 67 | 82 |
| Reader verified the PDF | 99 | 100 |
| Text without warnings | 70 | 86 |
| Complete printed drawing sequence | 94 | 95 |
| Core metadata present | 100 | 100 |

## Scope

Using Python 3.12 and seed 20261213, sample 250 numbers without replacement from range(355000, 392001), format as US2026 plus seven digits and A1, and skip the 52 entries in the existing latestApplications.json. Take the first 100 dated November or December records with matching structured IDs. Google Patents returned HTTP 404 for two further candidates, US20260357360A1 and US20260370152A1. This does not establish whether they exist. Include each confirmed publication before requesting its PDF. No PDF failures were replaced. The dates were November 12 (35), November 19 (16), November 26 (21) and December 3 (28). The sample tests recent records available through Google Patents. It cannot establish coverage for unindexed publications or later weeks.

Used anonymous public Google Patents HTML and the public USPTO PDF service with an isolated cache. No ODP, credentials or personal Library data. The original reader and updated reader processed the same inputs. After tuning, these are regression results on the same set. A fresh sample is needed to measure generalization. This run does not replace the multi-day M1 checks.

## Checks and remaining issues

- All 300 abstract, description and claims sections matched the HTML word for word after splitting on whitespace and restoring stored source label runs. This checks preservation of electronic text. It cannot detect source transcription errors, missing images or incorrect visual formatting. No specification or claim text came from PDF OCR.
- All application numbers appeared in the upper-left cover metadata. Filing dates matched automatically on 97 covers. Visual checks resolved three OCR readings of “Dec.” as “Dee.” The printed PCT filing dates were December 21, 2023 for US20260380603A1, December 6, 2023 for US20260372314A1 and December 1, 2023 for US20260361013A1. The CSV preserves the automated checks. Dublin Core metadata from the same HTML agreed on title, inventors and publication and filing dates. A filing party or applicant was available for 94 records. Applicant identity was not independently verified.
- Every extracted PNG decoded. For 95 records, 1,063 sheets had consecutive PDF positions and printed labels from 1 through the stated total. Four more had visually confirmed unnumbered drawings on page 2 (US20260362844A1, US20260360142A1, US20260384550A1 and US20260383169A1). Keep the sequence warnings. US20260367509A1 begins its description on page 2 with inline chemistry. The revised detector no longer presents this as a separate drawing, and does not assert confirmed absence.
- 81 cover matches pointed to extracted pages. Thumbnail comparisons of cover art and returned regions showed no obvious wrong match. This is a visual spot check, not a full-resolution figure-number audit. The other 19 records had no automatic match, including the record with no extracted sheets.
- 14 text warnings remain. Five involve inline chemistry images, five involve unverified list labels, three involve equations and one is a repeated visible claim 15 in US20260381910A1. Preserve both claim blocks. The five drawing warnings overlap one text warning, leaving 18 records requiring review.
- Higher resolution recovered US20260390248A1 only after an exact identifier read. Paragraph verification now checks additional indentation and bottom rows, and can recognize a trailing list when the complete printed sequence agrees. The updated reader supports unstyled MathML padding and dotted grouped claim ranges such as the cancellation in US20260390268A1. Unsupported equation attributes remain flagged.

## Offline reproduction

From the repository root with the original ignored snapshots in runs/recent100/{edition}/html and pdf, run `OMP_THREAD_LIMIT=1 .venv/bin/python audit_recent.py`. The script reuses its separate per-record cache, checks input hashes and writes runs/recent100/replay.csv. Use a fresh snapshot directory containing just those original input files to reprocess from scratch. The initial columns in results.csv record the original reader's behavior. Only hashes, identifiers and audit outcomes are included in the evidence directory.
