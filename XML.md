# USPTO XML feasibility — December 12, 2026

**Level 2A update, December 20, 2026.** The later local Level 1C study resolved 83 of 100 identifiers and saved 79 matching XML records. The direct locator was `fileLocationURI`. The [offline preview](NORMALIZATION.md#level-2a-offline-xml-preview) uses only the saved files and does not enable authenticated access. The following notes record the earlier investigation.

**Original decision for M1.** Keep structured HTML available. ODP access is disabled. Only local XML files may be compared. Neither route has delivered a live XML record here. Retain the matching PDF and its appended pages even if XML is available.

## Access evidence

- The USPTO [registration page](https://data.uspto.gov/support/universal-registration) and the live [grant portal](https://data.uspto.gov/bulkdata/datasets/ptgrxml) require a USPTO.gov account and MFA for portal access. No USPTO API key was configured in the environment. Four anonymous associated-document calls and two bulk product requests returned HTTP 401. See [request log](evidence/xml/anonymous.jsonl). No login, registration or account changes were made.
- The [bulk API catalog](https://catalog.data.gov/dataset/open-data-portal-odp-bulk-datasets-api-search-product-data-and-download) describes product listings and downloads. The weekly [grant collection](https://catalog.data.gov/dataset/patent-grant-full-text-1976-present) begins in 1976 and [published application collection](https://catalog.data.gov/dataset/patent-application-full-text-2001-present) in 2001. Both exclude drawings. Collection dates do not establish uniform XML availability. See [format changes](https://www.uspto.gov/learning-and-resources/xml-resources). Five linked schema and viewer downloads returned 12,258-byte HTML shells in this environment.
- The [associated documents schema](https://learn.microsoft.com/en-us/connectors/uspatenttrademarkoff/#pgpubfilemetadata) describes distinct grant and publication URLs. The disabled live prototype used the application serial from the matching HTML record, selects the appropriate metadata branch, and checks the returned XML publication number and kind. Whether that endpoint returns usable XML for each edition remains open. An unsupported host, redirect, PDF or HTML response requires review.

## Offline evidence

The pinned [Docling test collection](https://github.com/docling-project/docling/tree/8020a63ab69d73335a8f2d50ff5a58f24eca3fb4/tests/data/uspto/sources) provided two independently hosted Red Book v4.4 examples. These are third-party copies without independent verification of their original XML bytes. Retrieved matching Google HTML and official USPTO PDFs separately. Checked the cover titles, publication numbers, dates and kind codes visually. See [source URLs and hashes](evidence/xml/sources.jsonl) and [comparison results](evidence/xml/comparison.json).

| Edition | Claim blocks matching labels and text | Description paragraphs matching at the same position |
| --- | ---: | ---: |
| [US20180000016A1](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/20180000016) | 10/11 | 130/138 |
| [US8672134B2](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/8672134) | 43/43 | 88/95 |

Text comparisons collapse whitespace runs and trim ends. Removing all whitespace as a secondary diagnostic reconciled claim 7 in the application. Google inserted a space between the subscript 4 and superscript plus in the ammonium ion on PDF page 15. The application XML has one description table where Google has four. Six grant paragraphs still differed after removing whitespace. Their complete compact text was present in the broader HTML description, including list content outside the immediate paragraph. Never discard whitespace or flatten tables for display on the strength of these comparisons.

### Correction certificates

For US8672134B2, the XML and HTML match the original PDF claim 1 on page 18, column 13, line 12. The sentence contains “slidably mounted in the,”. The May 27, 2014 certificate on page 20 supplies “slidably mounted in the housing”. Page 21 separately corrects the cover notice from 476 to 529 days. The XML has 476. These observations describe the records only.

Proposed reader behavior for review: retain the original text and display a prominent, separately sourced link to each correction. Keep original citations stable. Do not silently rewrite claims or infer legal effect. Check appended pages independently of drawing detection. Automated certificate detection has not been implemented.

## Reproduce

Use the probe environment in [RETRIEVAL.md](RETRIEVAL.md). The [XML probe](xml_probe.py) accepts local files only.

For offline comparisons, the input can be raw v4 XML or a local ZIP with XML members. Use the exact edition from the four probe cases. The local samples and downloaded PDFs are excluded from Git. The sample test skips without the files. The URLs and SHA-256 hashes above identify the tested snapshot.

```sh
python3 xml_probe.py --source runs/xml/ipg08672134.xml --edition US8672134B2 --html runs/xml/US8672134B2/record.html
python3 xml_probe.py --source runs/xml/ipa20180000016.xml --edition US20180000016A1 --html runs/xml/US20180000016A1/record.html
```

The reader for archives streams members without unpacking to disk and expects separate XML declarations at line starts. It rejects unsupported roots, oversized records, malformed XML and unresolved entities. It stops on the first exact match. The archive path has synthetic tests only. This does not validate legacy formats, schema conformance, duplicate revisions or a production weekly archive.
