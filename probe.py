"""Opt-in live acquisition. Preserve raw responses for independent offline inspection."""
import csv
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from lxml import html


def normalize(value):
    url = re.fullmatch(r'https://patents\.google\.com/patent/([A-Za-z0-9]+)(?:/en)?/?', value)
    value = (url[1] if url else value).upper().strip()
    value = re.sub(r'^US\s*', '', value)
    if re.fullmatch(r'\d{1,2}(,\d{3})+(?:A|B[12])?', value):
        value = value.replace(',', '')
    value = re.sub(r'^(\d{4})/(\d{7})', r'\1\2', value)
    if not re.fullmatch(r'[1-9]\d{0,7}(?:A|B[12])?|[12]\d{10}(?:A[19])?', value):
        raise ValueError('unsupported or ambiguous identifier')
    return 'US' + value


def anonymous(request):
    """Explicit auth handler prevents Requests from importing .netrc credentials."""
    request.headers.pop('Authorization', None)
    return request


def fetch(folder, name, url):
    if not re.fullmatch(r'https://(?:patents.google.com|patentimages.storage.googleapis.com|image-ppubs.uspto.gov)/[\w./-]+', url):
        raise ValueError('unexpected host or path')
    event = dict(name=name, url=url, at=datetime.now(timezone.utc).isoformat())
    start = time.monotonic()
    try:
        with requests.get(url, auth=anonymous, stream=True, timeout=(6, 20), allow_redirects=False,
                          headers={'Cache-Control': 'no-cache'}) as response:
            event['status'] = response.status_code
            if response.status_code in (401, 403, 429):
                return response.status_code
            data = bytearray()
            for block in response.iter_content(65536):
                data.extend(block)
                if len(data) > 64000000 or time.monotonic() - start > 60:
                    raise ValueError('limit exceeded')
            event.update(size=len(data), sha256=hashlib.sha256(data).hexdigest())
            if response.status_code == 200:
                (folder / name).write_bytes(data)
                return bytes(data)
    except (requests.RequestException, ValueError) as exc:
        event['error'] = type(exc).__name__
    finally:
        event['seconds'] = round(time.monotonic() - start, 3)
        with (folder / 'events.jsonl').open('a') as log:
            print(json.dumps(event), file=log)
        time.sleep(.35)


def parse(data, expected):
    doc = html.fromstring(data)
    actual = doc.xpath('string(//dd[@itemprop="publicationNumber"])').strip()
    if not re.fullmatch(expected + r'(?:A[19]?|B[12])?', actual) or not re.fullmatch(r'US\d+(A[19]?|B[12])', actual):
        raise ValueError('wrong edition')
    return doc, actual


def collect(folder, key):
    folder.mkdir()
    number = re.match(r'US(\d+)', key)[1]
    fetch(folder, 'uspto.pdf', 'https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/' + number.zfill(7))
    data = fetch(folder, 'record.html', f'https://patents.google.com/patent/{key}/en')
    if not isinstance(data, bytes) or not data:
        return
    doc, actual = parse(data, key)
    print(actual, flush=True)
    for url in doc.xpath('//a[@itemprop="pdfLink"]/@href')[:1]:
        fetch(folder, 'google.pdf', url)
    for i, url in enumerate(doc.xpath('//meta[@itemprop="full"]/@content')):
        if fetch(folder, f'asset-{i:03}.png', url) in (401, 403, 429):
            break


if __name__ == '__main__':
    root = Path('runs') / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    root.mkdir(parents=True)
    print(root, flush=True)
    (root / 'manifest.csv').write_bytes(Path('manifest.csv').read_bytes())
    with (root / 'manifest.csv').open() as stream:
        for row in csv.DictReader(stream):
            key = normalize(row['input'])
            try:
                collect(root / key, key)
            except ValueError as exc:
                print(key, exc, file=sys.stderr)
