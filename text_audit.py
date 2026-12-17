"""Offline structural fidelity checks for the M1 Google HTML snapshot."""
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

from probe import parse


def paragraph_labels(section):
    # Only recognize list items that fill a gap in a numbered description.
    # Keep their origin explicit. In particular, 0000 is a wrapper in this sample.
    explicit = section.xpath('.//para-num/@num')
    labels = []
    candidates = []
    for node in section.xpath('.//para-num | .//li[@num]'):
        raw = node.get('num', '')
        if node.tag == 'para-num':
            labels.append(raw.strip('[]'))
        elif explicit and raw.isdecimal() and int(raw) > 0 and f'[{raw}]' not in explicit:
            labels.append(raw)
            candidates.append(raw)
    return labels, candidates


def ordered(labels):
    return all(s.isdecimal() and int(s) == i for i, s in enumerate(labels, 1))


def audit(doc):
    issues = []
    sections = {}
    for name in ('description', 'claims'):
        blocks = doc.xpath(f'//section[@itemprop="{name}"]//*[@itemprop="content"]')
        if len(blocks) != 1 or not blocks[0].text_content().strip():
            issues.append(f'check {name}')
        if blocks:
            sections[name] = blocks[0]
    desc = sections.get('description')
    labels, candidates = paragraph_labels(desc) if desc is not None else ([], [])
    if not ordered(labels):
        issues.append('check paragraph sequence')
    if candidates:
        issues.append('review list labels')
    claims = doc.xpath('//section[@itemprop="claims"]//*[@class="claim"][@num]')
    nums = [node.get('num') for node in claims]
    declared = doc.xpath('string(//section[@itemprop="claims"]//*[@itemprop="count"])').strip()
    if claims and str(len(claims)) != declared:
        issues.append('claim count mismatch')
    if 'claims' in sections and not claims:
        issues.append('missing claim labels')
    if not ordered(nums):
        issues.append('review claim sequence')
    for node, num in zip(claims, nums):
        text = ' '.join(node.text_content().split())
        if not text or (num.isdecimal() and not re.match(rf'^0*{int(num)}\s*[.)]\s*\S', text)):
            issues.append('check visible claim numbering or body')
            break
    counts = {tag: sum(len(block.xpath('.//' + tag)) for block in sections.values())
              for tag in ('heading', 'sub', 'sup', 'math', 'table')}
    return dict(paragraphs=len(labels), list_candidates=' '.join(candidates),
                claim_blocks=len(nums), declared=declared, last_label=nums[-1] if nums else '',
                **counts, review=' | '.join(issues))


def snapshot(root, evidence):
    events = [json.loads(line) for line in (evidence/'requests.jsonl').read_text().splitlines()]
    rows = []
    with (evidence/'observations.csv').open() as stream:
        for row in csv.DictReader(stream):
            key = row['key']
            data = (root/key/'record.html').read_bytes()
            if not any(e['key'] == key and e['name'] == 'record.html' and
                       e.get('sha256') == hashlib.sha256(data).hexdigest() for e in events):
                raise ValueError(f'{key} changed snapshot')
            doc, edition = parse(data, row['edition'])
            rows.append(dict(edition=edition, **audit(doc)))
    writer = csv.DictWriter(sys.stdout, list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)


if __name__ == '__main__':
    snapshot(Path(sys.argv[1]), Path(sys.argv[2]))
