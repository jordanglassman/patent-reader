"""M1 comparison helpers. Signatures are for diagnostics only, never display text."""
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

from patent_reader.claims import sequence_status
from probe import parse
from text_audit import audit


def math_signature(node):
    """Keep operand order, script placement, fractions and matrix boundaries."""
    if not len(node):
        return ''.join(node.text_content().split()).replace('\u2062', '')
    children = [math_signature(child) for child in node]
    if node.tag in ('mrow', 'math', 'mtd'):
        return ''.join(children)
    return node.tag[1:] + '(' + '|'.join(children) + ')'


def table_grid(table):
    """Record each source cell including blanks. Do not rectangularize sparse rows."""
    rows = table.xpath('./tr|./thead/tr|./tbody/tr|./tfoot/tr')
    return [[(cell.get('rowspan', '1'), cell.get('colspan', '1'),
              ' '.join(cell.text_content().split()))
             for cell in row.xpath('./th|./td')] for row in rows]


def inline_scripts(node):
    """Retain script position in context, even when element text is identical."""
    result = node.text or ''
    for child in node:
        value = inline_scripts(child)
        if child.tag in ('sup', 'sub'):
            value = f'<{child.tag}>{value}</{child.tag}>'
        result += value + (child.tail or '')
    return result


def claim_blocks(doc):
    return [(node.get('num'), ' '.join(node.text_content().split()))
            for node in doc.xpath('//section[@itemprop="claims"]//*[@class="claim"][@num]')]


def records(root, evidence):
    events = [json.loads(line) for line in (evidence/'requests.jsonl').read_text().splitlines()]
    hashes = {(r['key'], r['name']): r['sha256'] for r in events
              if r.get('status') == 200}
    with (evidence/'observations.csv').open() as stream:
        for row in csv.DictReader(stream):
            key = row['key']
            for name in ('uspto.pdf', 'record.html'):
                raw = (root/key/name).read_bytes()
                if hashlib.sha256(raw).hexdigest() != hashes.get((key, name)):
                    raise ValueError(f'{key}: {name} differs from reviewed snapshot')
                if name == 'record.html':
                    doc, edition = parse(raw, row['edition'])
            yield edition, doc


def inspect(doc):
    base = audit(doc)
    blocks = claim_blocks(doc)
    markers = doc.xpath('//section[@itemprop="description"]//para-num/@num')
    lines = doc.xpath('//section[@itemprop="description"]//*[@class="description-line"]')
    repeated = sum(bool(re.match(rf"^0*{int(n.get('num'))}\.(?=\s|FIGS?\.)", n.text_content().strip()))
                   for n in lines if n.get('num', '').isdecimal())
    issues = [base['review']] if base['review'] else []
    for marker in doc.xpath('//section[@itemprop="description"]//para-num'):
        line = marker.getnext()
        if line is None or line.get('num') != marker.get('num', '').strip('[]'):
            issues.append('check paragraph attachment')
            break
    orphaned = doc.xpath('//section[@itemprop="claims"]//*[@class="claim-text" and '
                         'not(ancestor::*[@class="claim" and @num])]')
    if orphaned:
        issues.append('claim text outside numbered block')
    if repeated:
        issues.append('check inline paragraph prefixes')
    status = sequence_status(blocks)
    if status == 'ordered with grouped range':
        issues = [item.replace('review claim sequence', 'preserve grouped range') for item in issues]
    if status.startswith('check'):
        issues.append(status)
    return dict(first_marker=markers[0] if markers else '', explicit=len(markers),
                inline_prefixes=repeated, list_candidates=base['list_candidates'],
                claim_blocks=len(blocks), orphaned=len(orphaned), sequence=status, last_label=base['last_label'],
                **{k: base[k] for k in ('sub','sup','math','table')}, review=' | '.join(issues))


def report(root, evidence):
    rows = [dict(edition=edition, **inspect(doc)) for edition, doc in records(root, evidence)]
    writer = csv.DictWriter(sys.stdout, list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)


if __name__ == '__main__':
    report(Path(sys.argv[1]), Path(sys.argv[2]))
