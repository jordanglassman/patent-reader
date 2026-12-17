"""Offline Folio benchmark over frozen public inputs. Never fetch from here."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import argparse
import json
import re
import subprocess

from patent_reader.cache import Cache, digest
from patent_reader.folio import body_text, processor, scan_map
from patent_reader.google_html import normalize
from patent_reader.sources import inspect_html, verify_pdf

EVIDENCE = Path('evidence/folio1')
ROOT = Path('runs/folio1')


def prepare(key: str, inputs: dict, cache: Cache, root: Path = ROOT) -> dict:
    folder = root/key
    data = {}
    for kind in ('pdf', 'html'):
        data[kind] = (folder/kind).read_bytes()
        if digest(data[kind]) != inputs[kind]['sha256']:
            raise ValueError(f'{kind} digest mismatch')
    edition, metadata = inspect_html(data['html'], key)
    try:
        verified = verify_pdf(data['pdf'], edition, metadata.get('publication_date'))
    except ValueError as exc:
        if str(exc) == 'Unverified PDF edition':
            return dict(edition=edition, status='identity_unverified')
        raise
    if verified != edition:
        raise ValueError('PDF identity mismatch')
    pdf = cache.put(data['pdf'])
    tree = normalize(data['html'], edition, pdf_sha256=pdf).serialize()
    record = dict(edition=edition, pdf=dict(sha256=pdf), text=dict(sha256=cache.put(tree.encode())))
    start = perf_counter()
    raw = scan_map(cache, record)
    finish = perf_counter()
    warm = scan_map(cache, record)
    end = perf_counter()
    if raw != warm:
        raise ValueError('Cache replay differs')
    mapping = json.loads(raw) if raw else None
    text = body_text(json.loads(tree))
    if mapping and (mapping['id'] != edition or mapping['pdfSha256'] != pdf or
                    mapping['textSha256'] != digest(text.encode())):
        raise ValueError('Map identity mismatch')
    (folder/'case.json').write_text(json.dumps(dict(text=text, mapping=mapping)))
    info = subprocess.check_output(['pdfinfo', str(folder/'pdf')]).decode()
    pages = int(re.search(r'^Pages:\s+(\d+)', info, re.M)[1])
    return dict(edition=edition, pages=pages, status='mapped' if mapping else 'no_scan_map',
                cold_s=round(finish-start, 3), warm_ms=round((end-finish)*1000, 2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sample', choices=('folio1', 'folio2', 'folio3', 'folio4'), default='folio1')
    sample = parser.parse_args().sample
    evidence, root = Path('evidence')/sample, Path('runs')/sample
    inputs = json.loads((evidence/'inputs.json').read_text())
    cases = {}
    with TemporaryDirectory() as tmp:
        cache = Cache(Path(tmp))
        for key in (evidence/'keys.txt').read_text().splitlines():
            if any('sha256' not in inputs[key][k] for k in ('pdf','html')):
                cases[key] = dict(status='retrieval_failed')
                continue
            try:
                cases[key] = prepare(key, inputs[key], cache, root)
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                cases[key] = dict(status='processing_failed', error=str(exc))
            print(key, cases[key], flush=True)
    (root/'cases.json').write_text(json.dumps(dict(processor=processor(), cases=cases), indent=2))
    scorer = ['score_folio.mjs'] if sample == 'folio1' else ['score_holdout.mjs', sample]
    subprocess.run(['node', *scorer], check=True)


if __name__ == '__main__':
    main()
