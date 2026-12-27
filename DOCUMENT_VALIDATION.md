# Offline US document validation

The command-line pipeline is separate from the application and has no background schedule. Run from the repository root with the existing Python environment, Poppler, Tesseract, matching fonts, installed web dependencies and Chrome. Use an ignored directory under runs. No account or API credentials are needed.

## Run

```sh
export PATH="$PWD/.venv/bin:$PATH" OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1
python validate_documents.py runs/check-01 --source runs/m3-pair --expect 66 --jobs 3
(cd web && npm run build)
node web/validate-documents.mjs runs/check-01
python validation_report.py runs/check-01
```

Use the actual local cache path with --source. Omit --expect for panels of other sizes. Skip the build when testing the matching deployed web bundle. The Python step takes the newest revision for each US A, A1, B1 and B2 edition. It reads the index in read-only mode and copies only verified manifests and referenced objects. An invalid source inventory, bad digest during freezing, mixed unsupported editions, or a count mismatch stops initial snapshot creation. Resolve these explicitly before relying on the panel. No cache cleanup, source refresh or usage update is performed in the original cache.

The snapshot, regenerated documents, diagnostic groups, timings and screenshots are private. Keep them outside Git. Allow disk space for two copies plus maps, scratch work, and previous attempts. Use one writer per run and finish the Python step before starting browser checks. Retire an entire disposable run when its evidence is no longer needed.

## Resume or investigate

- Bound parallelism with --jobs (1 to 4). Use --limit 3 for a small first pass. Resume with `python validate_documents.py runs/check-01` without --source. Backend exit codes are 0 for a complete run with no failures, 1 for failures, and 2 for outstanding work after a limit. Review findings remain visible and do not stop the batch.
- Results are saved per edition by atomic replacement. Each job gets a fresh cache and Python process with a 180-second timeout. A saved-input adapter accepts only that edition's HTML and PDF. A Python audit hook rejects socket connections and name resolution. Workers use local processing tools. The hook is a guard against accidental requests, not an OS sandbox.
- Failed jobs remain recorded until a targeted retry or fingerprint change. Use `python validate_documents.py runs/check-01 --retry US20260363976A1`. Repeat --retry to select more editions. The runner verifies completed artifact checksums and invalidates results after backend or validator code changes. Start a new run after dependency, external tool or source changes. A new accepted reader output requires explicit review of revision differences.
- Run the browser and report commands again after a replay or browser change. Browser exit code 1 signals a failure or blocked edition. Each document receives a fresh browser context. The harness fulfills requests from the local distribution and verified replay files, blocks external requests, denies mail and supplies empty optional representative and figure recognition results. It checks rendered text, the first PDF canvas for ink, page count, first drawing when available, and mapped citation controls. Five editions also require independently reviewed excerpts and a PDF highlight. It does not test a deployed server, recognition accuracy, every rendered page or concurrent traffic.
- Open report.md and editions.csv in the run directory. Use summary.json, results/ and browser.json for details. Each report combines worker failures, existing warnings and additional citation review flags. Look for changed artifacts, input corruption and missing citations separately. Never accept a baseline solely to clear a warning.

## December 24 panel

The private 66-edition panel replayed 35 applications, 26 modern grants and five earlier grants. All 66 manifests matched. The scanner produced 29 maps containing 34,558 ranges checked for source identity, bounds and row association. Structural checks and matching hashes do not establish that each mapping is correct. No result here authorizes an automatic repair or live retrieval.

Four documents had existing artifact warnings. US11597701B2 and US20260382726A1 each had missing chemistry images and an uncertain drawing sequence. US20260386463A1 had a claim-boundary warning. US2000000A had transcription and incomplete-claim warnings.

Five documents had additional citation checks requiring review, overlapping the preceding group once. US2000000A and US5044980A lacked verified scan maps and Chrome confirmed the fallback could not verify the lines either. Visual inspection of the three unnumbered final pages found Certificates of Correction on US5509853A page 9 and US7417077B2 page 14, and a Disclaimer on US9501456B2 page 10. Preserve those pages and their warnings. The pipeline did not classify the notices automatically.

The 66 browser opens passed. The original 695 drawing references were compared, with first images decoded on 62 editions. Screenshots are available in the private run folder. For the original baseline use `PHASE_B_RUN=runs/phase-b python -m pytest -q test_validate_documents.py`. Synthetic tests can run without the private panel. The next investigation should compare the paired chemistry cases with their original printed pages and structured inputs.

## Appended notices

Run the same offline replay and browser checks, then set PHASE_B_RUN to the replay directory when running test_grant_notices.py. Check the report against the saved PDF pages.

| Edition | PDF page | Notice | Evidence |
|---|---:|---|---|
| US5509853A | 9 | Certificate of Correction | Visually verified for this scan only, degraded patent number |
| US7417077B2 | 14 | Certificate of Correction | Heading and patent number |
| US9501456B2 | 10 | Disclaimer | Heading, patent number and filing cue |

The 66-edition run retained all 29 original citation mappings and the eight review flags. US2000000A and US5044980A still have unresolved body pages. Additional page formats, missing scan maps and notices outside the trailing candidate set remain untested.

## Offline chemistry replay

Use PHASE_B_RUN for the frozen validation run and CHEMISTRY_IMAGES for the private sample directory containing log.jsonl and the PNGs. Run pytest on test_chemistry.py. The replay checks image hashes, source paths, pixel dimensions, cache hits and the recorded denial without calling Google. The synthetic tests cover invalid hosts, wrong editions, corrupt bytes, private isolation, cleanup and transfer stops.

For the browser tests use CHEMISTRY_REPLAY=1 with an offline server on an isolated copy of the saved cache populated with the validated sample. Run web/tests/chemistry.spec.ts and web/tests/tooltips.spec.ts. The grant contains 403 image occurrences, including six claim assets beginning on PDF pages 201–203. The application contains 150 occurrences with three claim assets beginning on pages 66–67. Replay the first 403 and check that later images retain their page links without another transfer. No private source files belong in Git.

For the expanded panel set NOTICE_PANEL to the replay directory containing queue.json and render. Run pytest on test_grant_notices.py. The expected set includes 20 manually checked pages across 13 grants. The browser check expands verified ranges and tests each page separately. Preserve the raw unknownPages list for citation integrity.
