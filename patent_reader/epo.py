"""European Publication Server XML. Parse the publication identity, never the filename."""
from datetime import date
import re

from lxml import etree

from .model import Document
from .redbook import KINDS, MAX_BYTES, SECTIONS, build_section

VERSION = 'epo-1'
TAGS = {**KINDS, **dict.fromkeys(('patcit', 'nplcit', 'text', 'title', 'formula-text'), 'group')}


def parse(raw: bytes, edition: str, published: str | None) -> etree._Element:
    if not raw or len(raw) > MAX_BYTES or b'<!ENTITY' in raw or b'\x00' in raw:
        raise ValueError('Unsafe or empty EPO XML')
    parser = etree.XMLParser(encoding='UTF-8', resolve_entities=False, no_network=True, load_dtd=False,
                             remove_comments=True, remove_pis=True)
    try:
        root = etree.fromstring(raw, parser)
    except etree.XMLSyntaxError as exc:
        raise ValueError('Malformed EPO XML') from exc
    if not re.fullmatch(r'EP[0-9]{7}(?:A[12]|B1)', edition):
        raise ValueError('Unsupported edition')
    if published is None:
        published = root.get('date-publ', '')
        if not re.fullmatch('[0-9]{8}', published):
            raise ValueError('Invalid publication date')
    stamp = date.fromisoformat(published).strftime('%Y%m%d')
    fields = {'country': 'EP', 'doc-number': edition[2:9], 'kind': edition[9:], 'date-publ': stamp}
    if root.tag != 'ep-patent-document' or any(root.get(k) != v for k, v in fields.items()):
        raise ValueError('EPO identity mismatch')
    for path, want in (('B190', 'EP'), ('B110', edition[2:9]),
                       ('B130', edition[9:]), ('B140/date', stamp)):
        nodes = root.findall('SDOBI/B100/' + path)
        if len(nodes) != 1 or nodes[0].text != want or len(nodes[0]):
            raise ValueError('Conflicting EPO bibliography')
    return root


def metadata(root: etree._Element, published: str) -> dict:
    language = root.get('lang', 'en')
    titles = root.xpath('./SDOBI//B540/B541[text()=$lang]/following-sibling::*[1][self::B542]', lang=language)
    filing = root.findtext('.//B220/date')
    wo = root.findtext('.//B871/dnum/pnum')
    return dict(title=''.join(titles[0].itertext()).strip() if len(titles) == 1 else None,
                publication_date=published, application_number=root.findtext('.//B210'),
                filing_date=date.fromisoformat(filing).isoformat() if filing else None,
                inventors=root.xpath('./SDOBI//B721/snm/text()'),
                proprietors=root.xpath('./SDOBI//B731/snm/text()'),
                applicants=root.xpath('./SDOBI//B711/snm/text()'),
                related_wo=wo if wo and re.fullmatch('WO[0-9]{8,10}', wo) else None)


def normalize(root: etree._Element, edition: str, digest: str, labels: int,
              reviewed_split: bool = False, illustrations: dict[str, str] | None = None) -> Document:
    doc = Document(edition, digest, f'{VERSION}:{edition}:{digest}:{labels}')
    language = root.get('lang', 'en')
    for name in SECTIONS:
        parts = [node for node in root.findall(name) if node.get('lang') == language]
        if not parts and name == 'abstract' and edition.endswith('B1'):
            continue
        if len(parts) != 1 or any(parts[0].find('.//' + tag) is not None for tag in SECTIONS):
            doc.warn('ambiguous_content' if parts else 'missing_section', name)
            continue
        part = parts[0]
        if name == 'claims':
            prepare_claims(part, doc, reviewed_split)
        if name == 'description':
            # EPO supplies a raster alternative alongside the actual equation.
            for image in part.xpath('.//maths[math or formula-text]/img'):
                if not (image.tail or '').strip():
                    image.getparent().remove(image)
        tags = TAGS
        if name == 'abstract' and illustrations:
            tags = {**TAGS, 'img': 'illustration'}
        section = build_section(part, name, doc, kinds=tags, us_labels=False)
        for image_node in section.walk('illustration'):
            data = (illustrations or {}).get(image_node.attributes.get('file', ''))
            if data:
                image_node.attributes['png'] = data
            else:
                doc.warn('unsupported_element', image_node.source_path)
        section.attributes['title'] = name.capitalize()
        if not section.content().strip():
            doc.warn('empty_section', name)
        if name == 'description' and labels:
            paragraphs = list(section.walk('paragraph'))
            if [p.attributes.get('num') for p in paragraphs] == [f'{i:04}' for i in range(1, labels + 1)]:
                for p in paragraphs:
                    p.label = '[' + p.attributes['num'] + ']'
            else:
                doc.warn('paragraph_sequence_conflict', name)
        doc.sections.append(section)
    return doc


def prepare_claims(part: etree._Element, doc: Document, reviewed_split: bool) -> None:
    claims = part.findall('claim')
    # EP0066899B1 p.5 columns 7–8, verified against the pinned pair.
    if reviewed_split and doc.edition == 'EP0066899B1' and len(claims) == 6:
        claims[0].extend(list(claims[1]))
        part.remove(claims.pop(1))
    if not claims:
        doc.warn('missing_section', 'claims')
    for ordinal, claim in enumerate(claims, 1):
        num = claim.get('num', '')
        first = claim.find('claim-text')
        if first is None:
            continue
        inline = re.match(r'\s*([0-9]+)\.', first.text or '')
        if not num and inline:
            num = inline[1]
        if not re.fullmatch(r'[0-9]{1,6}', num) or int(num) != ordinal or (inline and int(inline[1]) != ordinal):
            doc.warn('claim_sequence_conflict', claim.get('id', 'claims'))
            continue
        claim.set('num', str(int(num)))
        if not inline:
            first.text = str(int(num)) + '. ' + (first.text or '')
