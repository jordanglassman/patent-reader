"""Offline evidence inventory. Counts are observations, never proof of fidelity."""
import csv
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image

from probe import normalize, parse


def pdf_stats(path):
    if not path.exists():
        return 'missing', ''
    try:
        info = subprocess.check_output(['pdfinfo', str(path)], timeout=15)
        pages = int(re.search(rb'Pages:\s+(\d+)', info)[1])
        layer = subprocess.check_output(['pdftotext', str(path), '-'], timeout=30)
        return pages, len(layer.strip())
    except (subprocess.SubprocessError, TypeError):
        return 'invalid', ''


def structure(doc):
    result = {}
    for name in ['title', 'publicationDate', 'inventor']:
        values = doc.xpath(f'//*[@itemprop="{name}"]/text()')
        result[name] = values[0].strip() if values else ''
    for name in ['abstract', 'description', 'claims']:
        sections = doc.xpath(f'//section[@itemprop="{name}"]//*[@itemprop="content"]')
        text = ' '.join(' '.join(s.text_content() for s in sections).split())
        result[name] = len(text)
    claims = doc.xpath('//section[@itemprop="claims"]')
    result['declared'] = doc.xpath('string(//section[@itemprop="claims"]//span[@itemprop="count"])')
    labels = [n.get('num') for c in claims for n in c.xpath('.//*[@class="claim"][@num]')]
    result['numbered'] = len(set(labels))
    result['tables_math'] = len(doc.xpath('//section[@itemprop="description"]//*[self::table or self::math or self::sup or self::sub]'))
    return result


def examine(root, row):
    key = normalize(row['input'])
    folder = root / key
    result = dict(row, key=key)
    for name in ['uspto', 'google']:
        result[name], result[name + '_text_bytes'] = pdf_stats(folder / (name + '.pdf'))
    if not (folder / 'record.html').exists():
        return dict(result, issue='missing HTML')
    try:
        doc, result['edition'] = parse((folder / 'record.html').read_bytes(), key)
    except ValueError:
        return dict(result, issue='edition mismatch')
    result.update(structure(doc))
    result['listed'] = len(doc.xpath('//meta[@itemprop="full"]/@content'))
    valid = set()
    for path in folder.glob('asset-*.png'):
        try:
            with Image.open(path) as image:
                image.load()
                valid.add(hashlib.sha256(path.read_bytes()).hexdigest())
        except (OSError, ValueError):
            continue
    result['decoded_unique'] = len(valid)
    issues = []
    if not result['description'] or not result['claims']:
        issues.append('missing section')
    if not result['numbered'] or str(result['numbered']) != result['declared']:
        issues.append('check claims')
    if not result['listed'] or result['listed'] != len(valid):
        issues.append('check images')
    if result['google'] != result['uspto'] or not isinstance(result['google'], int):
        issues.append('check PDFs')
    result['issue'] = ', '.join(issues)
    return result


def report(root):
    with (root / 'manifest.csv').open() as stream:
        rows = [examine(root, row) for row in csv.DictReader(stream)]
    with (root / 'summary.csv').open('w') as out:
        summary = csv.writer(out, lineterminator='\n')
        summary.writerow(['cohort', 'records', 'html_id', 'description', 'claim_count_agrees',
                          'uspto_pdf', 'google_pdf', 'images_listed', 'images_decoded'])
        for cohort in dict.fromkeys(row['cohort'] for row in rows):
            group = [r for r in rows if r['cohort'] == cohort]
            summary.writerow([cohort, len(group), sum('edition' in r for r in group),
                              sum(bool(r.get('description')) for r in group),
                              sum(bool(r.get('numbered')) and str(r['numbered']) == r['declared']
                                  for r in group),
                              sum(isinstance(r['uspto'], int) for r in group),
                              sum(isinstance(r['google'], int) for r in group),
                              sum(r.get('listed', 0) for r in group),
                              sum(r.get('decoded_unique', 0) for r in group)])
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with (root / 'observations.csv').open('w') as out:
        writer = csv.DictWriter(out, fields, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    with (root / 'requests.jsonl').open('w') as out:
        for path in sorted(root.glob('US*/events.jsonl')):
            for line in path.read_text().splitlines():
                print(json.dumps(dict(key=path.parent.name, **json.loads(line))), file=out)


if __name__ == '__main__':
    report(Path(sys.argv[1]))
