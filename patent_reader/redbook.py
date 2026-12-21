"""Offline USPTO Red Book v4 text adapter. No DTD fetching or image substitution."""
from datetime import date
from hashlib import sha256
import re

from lxml import etree

from .claims import sequence_status
from .mathml import presentation
from .model import Document, Node

VERSION = 'redbook-1'
MAX_BYTES = 32 * 1024**2
SECTIONS = ('abstract', 'description', 'claims')
KINDS = {
    'heading': 'heading', 'p': 'paragraph', 'description-of-drawings': 'drawing_description',
    'claim': 'claim', 'claim-text': 'claim_part', 'claim-ref': 'claim_reference',
    'us-claim-statement': 'preamble', 'figref': 'figure_link', 'br': 'break',
    'b': 'bold', 'i': 'italic', 'u': 'underline', 'smallcaps': 'small_caps',
    'sub': 'subscript', 'sub2': 'subscript', 'sup': 'superscript', 'sup2': 'superscript',
    'ul': 'list', 'ol': 'ordered_list', 'li': 'item', 'maths': 'group', 'math': 'math',
    'tables': 'group', 'table': 'group', 'tgroup': 'table', 'thead': 'table_head',
    'tbody': 'table_body', 'tfoot': 'table_foot', 'row': 'row', 'entry': 'cell',
    'chemistry': 'group', 'img': 'unsupported',
}
MATH = frozenset('mi mo mn mtext mrow msub msup msubsup mfrac mtr mtd mtable mspace msqrt '
                 'mroot mover munder munderover mfenced mstyle mpadded'.split())
ATTRS = ('id', 'idref', 'num', 'level', 'cols', 'align', 'namest', 'nameend', 'morerows',
         'file', 'alt', 'list-style')


def _matches(root: etree._Element, expected: str, published: str) -> bool:
    application = expected.endswith(('A1', 'A9'))
    suffix = 'application' if application else 'grant'
    if root.tag != 'us-patent-' + suffix or len(root.findall(f'us-bibliographic-data-{suffix}')) != 1:
        return False
    refs = root.findall(f'us-bibliographic-data-{suffix}/publication-reference/document-id')
    if len(refs) != 1 or len(root.findall('*/publication-reference')) != 1:
        return False
    ref = refs[0]
    if any(len(ref.findall(k)) != 1 or len(ref.find(k)) for k in ('country', 'doc-number', 'kind', 'date')):
        return False
    number = ref.findtext('doc-number', '')
    kind = ref.findtext('kind', '')
    stamp = published.replace('-', '')
    return bool(re.fullmatch(r'US(?:[0-9]{11}A[19]|[0-9]{1,8}(?:A|B[12]))', expected)
                and re.fullmatch(r'[0-9]{1,12}', number) and int(number) > 0
                and ref.findtext('country') == 'US' and f'US{int(number)}{kind}' == expected
                and ref.findtext('date') == stamp and root.get('date-publ', stamp) == stamp)


def _span(element: etree._Element, node: Node, doc: Document) -> None:
    # CALS column names are identifiers, not necessarily numeric positions.
    group = next(element.iterancestors('tgroup'), None)
    if group is None:
        doc.warn('invalid_span', node.source_path)
        return
    if next(element.iterancestors('thead'), None) is not None:
        node.kind = 'header_cell'
    if 'namest' in element.attrib or 'nameend' in element.attrib:
        names = [c.get('colname') for c in group.findall('colspec')]
        start, end = element.get('namest'), element.get('nameend')
        if (not start or not end or names.count(start) != 1 or names.count(end) != 1
                or not 0 <= names.index(end) - names.index(start) < 1000):
            doc.warn('invalid_span', node.source_path)
        else:
            node.attributes['colspan'] = str(names.index(end) - names.index(start) + 1)
    if (extra := element.get('morerows')) is not None:
        if re.fullmatch('[0-9]{1,3}', extra):
            node.attributes['rowspan'] = str(int(extra) + 1)
        else:
            doc.warn('invalid_span', node.source_path)


def _build(el: etree._Element, key: str, doc: Document, math: bool = False) -> Node:
    path = el.getroottree().getpath(el)
    tag = el.tag
    kind = KINDS.get(tag, 'unsupported')
    if key in SECTIONS:
        kind = key
    elif math:
        kind = 'math_element' if tag in MATH else 'unsupported'
    attrs = {name: el.attrib[name] for name in ATTRS if name in el.attrib}
    node = Node(kind, key, path, attributes=attrs)
    if tag in ('script', 'style', 'object', 'iframe', 'svg'):
        doc.warn('blocked_content', path)
        return node
    if kind == 'unsupported':
        chemical = tag == 'img' and next(el.iterancestors('chemistry'), None) is not None
        doc.warn('missing_structure_image' if chemical else 'unsupported_element', path)
    elif kind == 'math_element':
        attrs['operator'] = tag
        if tag == 'mspace':
            for name, value in el.attrib.items():
                if name in ('width', 'height') and re.fullmatch(r'[0-9](?:\.[0-9]+)?e[mx]', value):
                    attrs[name] = value
                else:
                    doc.warn('unsupported_math_layout', path)
        else:
            presentation(el, node, doc)
    elif kind == 'cell':
        _span(el, node, doc)
    elif kind == 'claim':
        node.label = el.get('num')
        if not node.label or el.find('claim-text') is None or next(el.iterancestors('claim'), None) is not None:
            doc.warn('invalid_claim', path)
    elif kind == 'claim_part' and next(el.iterancestors('claim'), None) is None:
        doc.warn('orphan_claim_text', path)
    elif (kind in ('paragraph', 'item') and doc.edition.endswith(('A1', 'A9'))
          and next(el.iterancestors('description'), None) is not None):
        label = el.get('num', '')
        if re.fullmatch('[0-9]{1,9}', label):
            if int(label):
                node.kind = 'paragraph'
                node.label = '[' + label + ']'
                attrs['label_source'] = 'xml_' + tag
            elif kind == 'paragraph' and not (el.text or '').strip():
                node.kind = 'group'
        elif kind == 'paragraph' or label:
            doc.warn('invalid_paragraph_label', path)

    def text(value: str | None, location: str) -> None:
        if value and not (kind in ('table', 'row', 'table_head', 'table_body', 'table_foot')
                          and not value.strip()):
            node.children.append(Node('text', f'{key}.{len(node.children)}', location, text=value))

    text(el.text, path + '/text()[1]')
    for child in el:
        if (child.tag == 'colspec' and tag == 'tgroup' and not len(child)
                and not (child.text or '').strip() and not (child.tail or '').strip()):
            continue
        part = _build(child, f'{key}.{len(node.children)}', doc, math or kind == 'math')
        node.children.append(part)
        text(child.tail, part.source_path + '/following-sibling::text()[1]')
    if kind == 'row':
        # Some rows declare an empty offset cell then span that same column.
        cells = node.children
        if (len(cells) >= 2 and cells[1].attributes.get('namest') == 'offset'
                and cells[0].kind in ('cell', 'header_cell') and not cells[0].children):
            group = next(el.iterancestors('tgroup'), None)
            first = group.find('colspec') if group is not None else None
            if first is not None and first.get('colname') == 'offset' and 'colspan' in cells[1].attributes:
                cells.pop(0)
    return node


def normalize(raw: bytes | None, expected: str, published: str) -> Document:
    """Require an independently resolved edition and ISO publication date."""
    digest = sha256(raw).hexdigest() if raw else None
    doc = Document(expected, digest, f'{VERSION}:{expected}:{published}:{digest or "missing"}')
    if not raw or raw.lstrip().startswith(b'%PDF-'):
        doc.warn('structured_text_unavailable', expected)
        return doc
    if len(raw) > MAX_BYTES or b'<!ENTITY' in raw or b'\x00' in raw:
        doc.warn('unsafe_xml', expected)
        return doc
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False,
                             remove_comments=True, remove_pis=True, recover=False)
    try:
        root = etree.fromstring(raw, parser)
    except (ValueError, etree.XMLSyntaxError):
        doc.warn('malformed_xml', expected)
        return doc
    try:
        valid_date = date.fromisoformat(published).isoformat() == published
    except ValueError:
        valid_date = False
    if not valid_date or not _matches(root, expected, published):
        doc.warn('identity_conflict', expected)
        return doc
    if not re.fullmatch(r'v4\.\d+(?: \d{4}-\d{2}-\d{2})?', root.get('dtd-version', '')):
        doc.warn('unsupported_xml_version', expected)
        return doc
    for name in SECTIONS:
        parts = root.findall(name)
        if len(parts) != 1:
            doc.warn('duplicate_section' if parts else 'missing_section', name)
            continue
        if any(parts[0].find('.//' + tag) is not None for tag in SECTIONS):
            doc.warn('ambiguous_content', name)
            continue
        section = _build(parts[0], name, doc)
        section.attributes['title'] = name.capitalize()
        if not section.content().strip():
            doc.warn('empty_section', name)
        if name == 'description' and expected.endswith(('A1', 'A9')):
            labels = [n.label for n in section.walk('paragraph') if n.label]
            if not labels or any(int(label[1:-1]) != i for i, label in enumerate(labels, 1)):
                doc.warn('paragraph_sequence_conflict', name)
        if name == 'claims':
            statements = root.findall('us-claim-statement')
            if len(statements) == 1:
                section.children.insert(0, _build(statements[0], 'claims.preamble', doc))
            elif statements:
                doc.warn('ambiguous_content', name)
            claims = list(section.walk('claim'))
            count = root.findtext('./*/number-of-claims')
            if not claims or (count and count != str(len(claims))):
                doc.warn('claim_count_conflict', name)
            if sequence_status([(c.label or '', c.content().strip()) for c in claims]).startswith('check'):
                doc.warn('claim_sequence_conflict', name)
        doc.sections.append(section)
    return doc
