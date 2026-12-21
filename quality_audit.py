"""Level 2D. Compare only the pinned, saved XML/HTML/PDF triples."""
from collections import Counter
import csv
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from patent_reader import folio, google_html, paragraph_labels, sources
from patent_reader.cache import Cache, digest
from patent_reader.model import Document, Node
from redbook_replay import ROOT, Sample, checked, samples

EVIDENCE = ROOT/'evidence'
OUT = ROOT/'runs/odp-level-2d'


def compact(text: str) -> str:
    return ''.join(text.split())


def blocks(doc: Document, kind: str) -> list[tuple[str | None, str]]:
    return [(n.label, compact(n.content())) for n in doc.walk(kind)]


def labels(doc: Document) -> list[str]:
    return [n.label for n in doc.walk('paragraph') if n.label]


def math_tree(n: Node, layout: bool) -> tuple:
    children = tuple(math_tree(c, layout) for c in n.children if c.kind != 'text' or c.text.strip())
    return (n.kind, n.attributes.get('operator'), compact(n.text),
            sorted(n.attributes.items()) if layout and n.kind=='math_element' else (), children)


def rows(doc: Document, spans: bool) -> list:
    result = []
    for row in doc.walk('row'):
        cells = [(compact(c.content()), c.attributes.get('colspan','1'), c.attributes.get('rowspan','1'))
                 for c in row.children if c.kind in ('cell','header_cell')]
        if spans:
            result.append(cells)
        elif any(v for v, _, _ in cells):
            result.append([v for v, _, _ in cells if v])
    return result


def compare(x: Document, h: Document) -> dict:
    if x.edition != h.edition or any([s.kind for s in d.sections] != ['abstract','description','claims']
                                     for d in (x,h)):
        raise ValueError(f'{x.edition}: edition or section mismatch')
    result = {}
    for k in ('abstract','description','claims','claim','claim_reference','subscript','superscript'):
        result[k] = blocks(x,k)==blocks(h,k)
    result['claim_spaces'] = [(n.label,' '.join(n.content().split())) for n in x.walk('claim')] == [
        (n.label,' '.join(n.content().split())) for n in h.walk('claim')]
    for layout in (False,True):
        result['math_layout' if layout else 'math_tree'] = (
            [math_tree(n,layout) for n in x.walk('math')]==[math_tree(n,layout) for n in h.walk('math')])
        result['row_spans' if layout else 'nonempty_cells'] = rows(x,layout)==rows(h,layout)
    return result


def probes(key: str) -> list[dict]:
    result = []
    for sample in ('folio1','folio2','folio3','folio4'):
        base = EVIDENCE/sample
        pins = json.loads((base/'positions.json').read_text())
        with (base/'references.psv').open() as f:
            for row in csv.DictReader(f,delimiter='|'):
                if row['key'] != key:
                    continue
                if sample=='folio1':
                    targets = [(k,v) for k,v in row.items() if ':' in k]
                    first = int(row['first_page'])
                    positions = pins[key]
                else:
                    col, line = int(row['column']), int(row['line'])
                    targets = [(f'{col}:{line+i}',v) for i,v in enumerate((row['phrase'],row['next'])) if v]
                    first = int(row['page'])-(col-1)//2
                    positions = pins[key+'/'+targets[0][0]]
                for (label,phrase),pos in zip(targets,positions,strict=True):
                    if phrase != '!ambiguous':
                        result.append(dict(label=label,phrase=phrase,position=pos,first=first,
                                           sample=sample,type=row.get('type','folio1')))
    return result


def translate(x: Document, h: Document, targets: list[dict]) -> list[dict]:
    """Transfer reviewed HTML pins only across a proven claim preamble insertion."""
    if not targets:
        return []
    a,b = [compact(folio.body_text(json.loads(d.serialize()))) for d in (x,h)]
    if a == b:
        return targets
    prefix = compact(next(h.walk('description')).content())
    preamble = compact(''.join(n.content() for n in next(x.walk('claims')).walk('preamble')))
    cut = len(prefix)
    if (not prefix or not preamble or not b.startswith(prefix) or
            a != prefix + preamble + b[cut:]):
        raise ValueError(f'{x.edition}: review printed reference positions')
    translated = []
    for t in targets:
        start = t['position']
        if start < cut < start + len(compact(t['phrase'])):
            raise ValueError('Reference crosses inserted text')
        translated.append(dict(t,position=start + (len(preamble) if start>=cut else 0)))
    return translated


def citations(cache: Cache, doc: Document, pdf: str, pages: int, targets: list) -> list:
    tree = doc.serialize()
    text = folio.body_text(json.loads(tree))
    record = dict(edition=doc.edition,pdf=dict(sha256=pdf),text=dict(sha256=cache.put(tree.encode())))
    raw = folio.scan_map(cache,record)
    mapping = json.loads(raw) if raw else None
    if mapping and (mapping['id']!=doc.edition or mapping['pdfSha256']!=pdf or
                    mapping['textSha256']!=digest(text.encode()) or mapping['processor']!=folio.processor()):
        raise ValueError(f'{doc.edition}: stale Folio map')
    payload = json.dumps(dict(text=text,mapping=mapping,pages=pages,probes=targets))
    return json.loads(subprocess.check_output(['node',str(ROOT/'quality_folio.mjs')],input=payload.encode()))


def passages(doc: Document, ref: dict) -> dict:
    text = compact(next(doc.walk('description')).content())
    last = list(doc.walk('claim'))[-1]
    i = text.find(compact(ref['early']))
    return dict(early=i>=0, middle=i>=0 and compact(ref['middle']) in text[i+len(compact(ref['early'])):],
                final=compact(ref['final']) in compact(last.content()),
                last_label=(last.label or '').lstrip('0')==ref['printed_last_claim'])


def audit(s: Sample, refs: dict, root: Path) -> dict:
    html = checked(s.html,s.html_digest)
    pdf = s.pdf()
    ed, meta = sources.inspect_html(html,s.edition)
    if ed!=s.edition or meta['publication_date']!=s.date or sources.verify_pdf(pdf,ed,s.date)!=ed:
        raise ValueError(f'{s.edition}: identity conflict')
    x = s.document()
    h = google_html.normalize(html,ed,pdf_sha256=s.pdf_digest)
    if x.source_sha256!=s.xml_digest or h.source_sha256!=s.html_digest:
        raise ValueError(f'{ed}: digest conflict')
    result = dict(edition=ed, date=s.date, pdf=s.pdf_digest, xml=s.xml_digest, html=s.html_digest,
                  same=compare(x,h), raw_labels_equal=labels(x)==labels(h))
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/'source.pdf'
        path.write_bytes(pdf)
        if ed.endswith('A1'):
            readings = paragraph_labels.scan(path)
            result['html_verified_update'] = paragraph_labels.verify(h,readings)
            result['read_labels'] = len(readings)
        else:
            info = subprocess.check_output(['pdfinfo',str(path)]).decode()
            pages = int(re.search(r'^Pages:\s+(\d+)',info,re.M)[1])
            cache = Cache(root/ed)
            targets = probes(sources.number(ed))
            xml_targets = translate(x,h,targets)
            cache.put(pdf)
        for name, doc in [('XML',x),('HTML',h)]:
            stats = dict(warnings=Counter(w.code for w in doc.diagnostics), revision=doc.revision,
                         counts={k:len(list(doc.walk(k))) for k in ('claim','claim_reference','table','row','math',
                                                                    'subscript','superscript')}, labels=len(labels(doc)))
            if ed in refs:
                stats['passages'] = passages(doc,refs[ed])
            if ed.endswith('A1'):
                stats['printed_sequence'] = bool(readings) and labels(doc)==[v for _,v in readings]
            else:
                stats['citations'] = citations(cache,doc,s.pdf_digest,pages,xml_targets if name=="XML" else targets)
            result[name] = stats
    result['labels_equal']=labels(x)==labels(h)
    return result


def main() -> None:
    os.umask(0o077)
    OUT.mkdir(parents=True,exist_ok=True)
    cases = [s for s in samples() if s.xml_digest]
    if len(cases)!=79 or len({s.edition for s in cases})!=79:
        raise ValueError('Expected 79 unique paired snapshots')
    with (EVIDENCE/'2026-12-12/passages.csv').open() as f:
        refs = {r['edition']:r for r in csv.DictReader(f)}
    with TemporaryDirectory(dir=OUT) as tmp:
        dest = Path(tmp)/'audit.jsonl'
        with dest.open('w') as out:
            for s in cases:
                print(s.edition,flush=True)
                print(json.dumps(audit(s,refs,OUT),sort_keys=True),file=out)
        final = OUT/(digest(dest.read_bytes())+'.jsonl')
        if not final.exists():
            dest.rename(final)
        print(final)


if __name__=='__main__':
    main()
