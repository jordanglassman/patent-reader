"""Check manually reviewed PDF excerpts against one exact HTML edition at a time."""
import argparse
import csv
import sys
from pathlib import Path

from fidelity import claim_blocks, records

EVIDENCE = Path('evidence/2026-12-12')


def check(doc, ref):
    sections = doc.xpath('//section[@itemprop="description"]')
    text = ' '.join(sections[0].text_content().split()) if len(sections) == 1 else ''
    claims = claim_blocks(doc)
    early = text.find(ref['early'])
    middle = text.find(ref['middle'], early + len(ref['early']) if early >= 0 else 0)
    expected = ref['printed_last_claim']
    if claims:
        number, body = claims[-1]
        end = ref['final'] in body
        label = 'match' if expected and number.lstrip('0') == expected else 'review'
    else:
        # Older HTML may include claim wording inside the description.
        end = ref['final'] in text[middle+len(ref['middle']):] if middle >= 0 else ref['final'] in text
        label = 'no structured claims'
    return dict(early=early >= 0, middle=middle >= 0, final=end, last_label=label)


def report(root, evidence):
    with (EVIDENCE/'passages.csv').open() as stream:
        refs = {row['edition']: row for row in csv.DictReader(stream)}
    rows = []
    for edition, doc in records(root, evidence):
        ref = refs.pop(edition)
        if not all(ref[field].strip() for field in ('early', 'middle', 'final')):
            raise ValueError(f'Missing excerpt for {edition}')
        rows.append(dict(edition=edition, **check(doc, ref)))
    if refs:
        raise ValueError(f'Missing editions: {sorted(refs)}')
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('evidence', type=Path)
    args = parser.parse_args()
    results = report(args.snapshot, args.evidence)
    output = csv.DictWriter(sys.stdout, list(results[0]), lineterminator='\n')
    output.writeheader()
    output.writerows(results)
