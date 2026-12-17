"""M1 Red Book v4 probe. No OCR or external DTD loading."""
import argparse
import hashlib
import json
import re
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import requests
from lxml import etree

from fidelity import claim_blocks
from probe import parse

MAX_RECORD = 32 * 1024**2
ODP_ENABLED = False
API = 'https://api.uspto.gov/api/v1'
CASES = {'US8672134B2': '12936568', 'US20180000016A1': '15634401',
         'US12600000B2': '18018463', 'US20260100000A1': '19349191'}


def identity(root):
    if root.tag not in ('us-patent-grant', 'us-patent-application'):
        raise ValueError('Unsupported Red Book root')
    refs = root.findall('./*/publication-reference/document-id')
    if len(refs) != 1 or refs[0].findtext('country') != 'US':
        raise ValueError('Missing or ambiguous US publication')
    ref = refs[0]
    number = ref.findtext('doc-number', '')
    kind = ref.findtext('kind', '')
    if not re.fullmatch(r'[0-9]+', number) or not re.fullmatch(r'[A-Z][0-9]', kind):
        raise ValueError('Unsupported number or kind')
    return f'US{int(number)}{kind}'


def read_record(raw):
    if len(raw) > MAX_RECORD or b'<!ENTITY' in raw:
        raise ValueError('Oversized record or inline entity declaration')
    parser = etree.XMLParser(load_dtd=False, no_network=True, resolve_entities=False)
    root = etree.fromstring(raw, parser)
    if any(isinstance(n, etree._Entity) for n in root.iter()):
        raise ValueError('Unresolved XML entity')
    return identity(root), root


def split_records(stream):
    """Weekly XML files may concatenate documents, each starting on a new line."""
    buf = bytearray()
    while line := stream.readline(MAX_RECORD+1):
        if line.lstrip().startswith(b'<?xml ') and buf.strip():
            yield bytes(buf)
            buf.clear()
        if len(buf) + len(line) > MAX_RECORD:
            raise ValueError('Record exceeds size limit')
        buf.extend(line)
    if buf.strip():
        yield bytes(buf)


def inputs(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            members = [m for m in archive.infolist() if m.filename.lower().endswith('.xml')]
            if not members or sum(m.file_size for m in members) > 4*1024**3:
                raise ValueError('Missing XML or oversized archive')
            for member in members:
                with archive.open(member) as stream:
                    yield from split_records(stream)
    else:
        with path.open('rb') as stream:
            yield from split_records(stream)


def locate(path, edition):
    for raw in inputs(path):
        actual, root = read_record(raw)
        if actual == edition:
            return raw, root
    raise ValueError('Exact edition not found')


def flat(node):
    return ' '.join(''.join(node.itertext()).split())


def comparison(root, html_bytes):
    edition = identity(root)
    doc, _ = parse(html_bytes, edition)
    claims = root.findall('claims/claim')
    xml = [(n.get('num'), flat(n)) for n in claims]
    html_claims = claim_blocks(doc)
    differences = []
    for i in range(max(len(xml), len(html_claims))):
        if i >= min(len(xml),len(html_claims)) or xml[i] != html_claims[i]:
            differences.append(i+1)
    desc = root.findall('description//p')
    google = doc.xpath('//section[@itemprop="description"]//*[@class="description-line" or @class="description-paragraph"]')
    def compact(text):
        return ''.join(text.split())

    all_description = compact(''.join(doc.xpath('//section[@itemprop="description"]//text()')))
    off_position = [i for i, (x, y) in enumerate(zip(desc, google), 1)
                    if compact(flat(x)) != compact(y.text_content())]
    xml_date = root.findtext('./*/publication-reference/document-id/date')
    html_date = doc.xpath('string(//dd/time[@itemprop="publicationDate"])').replace('-', '')
    return dict(edition=edition, dtd=root.get('dtd-version'), date=xml_date,
                date_matches=bool(xml_date and xml_date == html_date),
                xml_claims=len(xml), html_claims=len(html_claims),
                differing_claim_positions=differences,
                same_label_and_compact_text=sum(a == b and compact(x) == compact(y)
                                                for (a, x), (b, y) in zip(xml, html_claims)),
                paragraphs_different_after_compacting=off_position,
                xml_passages_found_elsewhere_in_html=[i for i in off_position
                    if compact(flat(desc[i-1])) in all_description],
                xml_paragraphs=len(desc), html_paragraphs=len(google),
                same_position_text_matches=sum(flat(x) == ' '.join(y.text_content().split())
                                               for x, y in zip(desc, google)),
                xml_tables=len(root.findall('description//table')),
                html_tables=len(doc.xpath('//section[@itemprop="description"]//table')),
                xml_term_extension=root.findtext('.//us-term-extension'))


def request(url, key, log):
    if not ODP_ENABLED:
        raise PermissionError('Live ODP access is disabled')
    target = urlsplit(url)
    if target.scheme != 'https' or target.netloc != 'api.uspto.gov' or not target.path.startswith('/api/'):
        raise ValueError('Review document host before downloading')
    event = dict(endpoint=target.path if target.path.endswith('associated-documents')
                 or target.path.startswith('/api/v1/datasets/products/') else 'document', authenticated=bool(key),
                 at=datetime.now(timezone.utc).isoformat())
    start = time.monotonic()
    try:
        with requests.get(url, headers={'X-API-KEY': key} if key else {},
                          stream=True, allow_redirects=False, timeout=(6, 20)) as response:
            event['status'] = response.status_code
            data = bytearray()
            for block in response.iter_content(65536):
                if len(data)+len(block) > MAX_RECORD or time.monotonic()-start > 60:
                    raise ValueError('Response limit')
                data.extend(block)
            event.update(size=len(data), sha256=hashlib.sha256(data).hexdigest())
            if response.status_code == 200:
                return bytes(data)
    except requests.RequestException as exc:
        event['error'] = type(exc).__name__
    finally:
        event['seconds'] = round(time.monotonic()-start, 3)
        with log.open('a') as out:
            print(json.dumps(event), file=out)


def associated(edition, key, output):
    serial = CASES[edition]
    log = output/'requests.jsonl'
    data = request(f'{API}/patent/applications/{serial}/associated-documents', key, log)
    if not data:
        return
    field = 'pgpubDocumentMetaData' if edition.endswith('A1') else 'grantDocumentMetaData'
    urls = [(item.get(field) or {}).get('documentUrl')
            for item in json.loads(data)['patentFileWrapperDataBag']
            if item.get('applicationNumberText') == serial]
    if len(urls) != 1 or not urls[0]:
        raise ValueError('No unambiguous document URL')
    raw = request(urls[0], key, log)
    if raw:
        actual, root = read_record(raw)
        if actual != edition or not root.findall('claims/claim') or root.find('description') is None:
            raise ValueError('Mismatched or incomplete XML')
        (output/f'{edition}.xml').write_bytes(raw)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--edition', choices=CASES)
    parser.add_argument('--source', type=Path)
    parser.add_argument('--html', type=Path)
    args = parser.parse_args()
    if args.source and args.edition and args.html:
        raw, root = locate(args.source, args.edition)
        print(json.dumps(comparison(root, args.html.read_bytes()), indent=2))
    else:
        parser.error('Supply --source FILE --edition ID --html FILE')
