"""Offline Level 2A replay. Only pinned, local Level 1C inputs are eligible."""
import argparse
from collections import Counter
import csv
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from typing import Iterator

from patent_reader import google_html, redbook, sources
from patent_reader.cache import Cache, digest
from patent_reader.model import Document
from patent_reader.service import Reader

ROOT = Path(__file__).resolve().parent
BASE = ROOT / 'runs/odp-study'
STUDY = BASE / 'C-20261221T035635Z'
FILES = {
    BASE/'level1c-manifest.json': '5da9e0d5afbfb21cd12b30a88e533f7faa3aadc7f809be92da45a6fe23662994',
    STUDY/'events.jsonl': '6781fe0fc09f6dbc75c3207b5d21ac63a0431c8893084f43104efa6d55f4e871',
    STUDY/'results.jsonl': '0e458878fbd2bae9dc397fe0c82b7a52531ecc3cc59aff24913f6aefa0237d61',
}


def checked(path: Path, expected: str) -> bytes:
    data = path.read_bytes()
    if digest(data) != expected:
        raise ValueError(f'{path.name}: snapshot digest mismatch')
    return data


@dataclass(frozen=True)
class Sample:
    edition: str
    date: str
    html: Path
    html_digest: str
    pdf_digest: str
    xml_digest: str | None
    outcome: str

    def pdf(self) -> bytes:
        name = 'uspto.pdf' if self.html.name == 'record.html' else 'pdf'
        return checked(self.html.with_name(name), self.pdf_digest)

    def document(self) -> Document:
        if self.xml_digest:
            raw = checked(STUDY/f'{self.edition}.xml', self.xml_digest)
            return redbook.normalize(raw, self.edition, self.date)
        # Only an explicit miss may fall back. Never conceal corrupt or conflicting XML.
        if self.outcome not in ('no search response', 'missing locator'):
            raise ValueError(f'{self.edition}: unresolved XML status')
        return google_html.normalize(checked(self.html, self.html_digest), self.edition,
                                     pdf_sha256=self.pdf_digest)


def samples() -> Iterator[Sample]:
    manifest, events, results = [checked(path, sha) for path, sha in FILES.items()]
    xml = {e['label']: e['sha256'] for e in map(json.loads, events.splitlines())
           if e['stage'] == 'xml' and e.get('status') == 200}
    for row, result in zip(json.loads(manifest), map(json.loads, results.splitlines()), strict=True):
        edition = row['edition']
        if edition != result['edition'] or (result.get('xml') == 'verified') != (edition in xml):
            raise ValueError(f'{edition}: inconsistent acquisition evidence')
        yield Sample(edition, row['date'], ROOT/row['html'], row['html_digest'], row['pdf_digest'],
                     xml.get(edition), result.get('xml', result['lookup']))


def source_refs() -> dict[str, dict]:
    evidence = ROOT/'evidence'
    refs = {}
    for path in ('2026-12-12/requests.jsonl', 'xml/sources.jsonl', 'recent100/requests.jsonl'):
        for entry in map(json.loads, (evidence/path).read_text().splitlines()):
            if entry.get('name') in ('uspto.pdf', 'record.html') or entry.get('kind') in ('pdf', 'html'):
                if entry.get('sha256'):
                    refs[entry['sha256']] = entry
    for index in range(1, 5):
        for entry in json.loads((evidence/f'folio{index}/inputs.json').read_text()).values():
            for kind in ('html', 'pdf'):
                if entry.get(kind, {}).get('sha256'):
                    refs[entry[kind]['sha256']] = entry[kind]
    return refs


class ReplayReader(Reader):
    """Read immutable fixtures without triggering the regular HTML upgrade path."""

    def _text(self, record: dict, edition: str, data: bytes, check_only: bool = False,
              provisional: Document | None = None, *, shared: sources.SharedScans | None = None) -> None:
        text = record.get('text', {})
        if text.get('version', '').startswith(redbook.VERSION + ':'):
            if self.cache.read(text['sha256']) is None:
                raise OSError('Damaged XML replay')
            return
        super()._text(record, edition, data, check_only, provisional, shared=shared)


def populate(cache: Cache, sample: Sample, doc: Document, refs: dict[str, dict]) -> None:
    html = checked(sample.html, sample.html_digest)
    edition, metadata = sources.inspect_html(html, sample.edition)
    if metadata['publication_date'] != sample.date or not doc.sections or doc.edition != edition:
        raise ValueError(f'{edition}: preview identity or text mismatch')
    number = sources.number(edition)
    html_ref = refs[sample.html_digest]
    pdf_ref = refs[sample.pdf_digest]
    record = dict(edition=edition, number=number, metadata=metadata,
                  html=dict(url=html_ref.get('url', f'https://patents.google.com/patent/{edition}/en'),
                            at=html_ref['at'], sha256=cache.put(html)))
    pdf = sample.pdf()
    try:
        sources.verify_pdf(pdf, edition, sample.date)
    except sources.UnrecognizedHeader:
        record['pdf_issue'] = 'UnrecognizedHeader'
    else:
        url = 'https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/' + number[2:].zfill(7)
        record['pdf'] = dict(url=pdf_ref.get('url', url), at=pdf_ref['at'], sha256=cache.put(pdf))
    if sample.xml_digest:
        record['text'] = dict(version=doc.revision, sha256=cache.put(doc.serialize().encode()),
                              warnings=sorted({d.code for d in doc.diagnostics}))
    cache.publish(record)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serve', action='store_true', help='Preview on loopback port 18681')
    parser.add_argument('--level-2e', action='store_true', help='Use the isolated Level 2E web build')
    args = parser.parse_args()
    with TemporaryDirectory(prefix='redbook-') as tmp:
        cache = Cache(Path(tmp)) if args.serve else None
        sources_by_hash = source_refs() if cache else {}
        report = csv.writer(sys.stdout, lineterminator='\n')
        report.writerow(['edition', 'source', 'lookup', 'revision', 'claims', 'paragraph_labels',
                         'math', 'table_groups', 'warnings'])
        for sample in samples():
            doc = sample.document()
            if cache:
                populate(cache, sample, doc, sources_by_hash)
            counts = Counter(n.kind for n in doc.walk())
            warnings = Counter(w.code for w in doc.diagnostics)
            report.writerow([doc.edition, 'XML' if sample.xml_digest else 'HTML', sample.outcome,
                             doc.revision, counts['claim'], sum(bool(n.label) for n in doc.walk('paragraph')),
                             counts['math'], counts['table'], ' '.join(f'{k}={v}' for k, v in sorted(warnings.items()))])
        if cache:
            import uvicorn
            from patent_reader.api import create_app
            dist = ROOT/('runs/odp-level-2e/web' if args.level_2e else 'runs/redbook-web')
            if not (dist/'index.html').exists():
                raise SystemExit('Build the offline reader first. See NORMALIZATION.md.')
            app = create_app(ReplayReader(cache, offline=True), static_root=dist)
            # No background upgrades or maintenance of this disposable snapshot.
            uvicorn.run(app, host='127.0.0.1', port=18681, lifespan='off', access_log=False)


if __name__ == '__main__':
    main()
