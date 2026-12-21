"""Produce a local, per-edition review sheet from a complete Level 2D run."""
from collections import Counter
import csv
import json
from pathlib import Path
import sys
from typing import Iterator

from quality_audit import digest, samples


def report(path: Path) -> Iterator[dict]:
    raw = path.read_bytes()
    if digest(raw) != path.stem:
        raise ValueError('Audit digest mismatch')
    cases = [s for s in samples() if s.xml_digest]
    rows = list(map(json.loads, raw.splitlines()))
    if len(cases) != 79 or len(rows) != len(cases):
        raise ValueError('Incomplete audit')
    for s, row in zip(cases, rows, strict=True):
        if (row['edition'], row['date'], row['xml'], row['html'], row['pdf']) != (
                s.edition, s.date, s.xml_digest, s.html_digest, s.pdf_digest):
            raise ValueError(f'{s.edition}: wrong audit inputs')
        result = dict(edition=s.edition, date=s.date,
                      differences=' '.join(k for k,v in row['same'].items() if not v),
                      labels_updated=row.get('html_verified_update',''),
                      labels_agree=row['labels_equal'])
        for source in ('XML','HTML'):
            data = row[source]
            result[source+'_labels'] = data['labels']
            result[source+'_printed_labels'] = ('matched' if data.get('printed_sequence') else
                'unverified' if 'printed_sequence' in data else '')
            result.update({source+'_'+k:v for k,v in data['counts'].items()})
            result[source+'_warnings'] = ' '.join(f'{k}={v}' for k,v in data['warnings'].items())
            lines = data.get('citations',[])
            scores = Counter(r['selection'] if r['selection']==r['lookup'] else 'mixed' for r in lines)
            result[source+'_targets'] = len(lines)
            for score in ('high_correct','approx_correct','unavailable'):
                result[source+'_'+score] = scores.pop(score,0)
            result[source+'_other'] = sum(scores.values())
        yield result


if __name__=='__main__':
    results = list(report(Path(sys.argv[1])))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(results[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(results)
