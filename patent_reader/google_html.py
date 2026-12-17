"""Convert an exact US Google Patents HTML edition to ordered, inert data."""
import hashlib
import re
from collections import Counter

from lxml import etree, html

from . import historical
from .claims import sequence_status
from .model import Document, Node
from .mathml import presentation
from .reviewed_labels import REVIEWS, LabelReview, join_continuations, review_digest

VERSION = 'google-html-4'


def text_version(edition: str, digest: str, pdf_sha256: str | None, data: bytes) -> str:
    base = f'{VERSION}:{digest}'
    # Only invalidate editions that can contain the newly supported inline tag.
    if re.search(rb'<smallcaps\b', data, re.I):
        base += ':smallcaps-1'
    if historical.reviewed_pair(edition, digest, pdf_sha256):
        return f'{base}:historical-1:{pdf_sha256}'
    review = REVIEWS.get((edition, digest, pdf_sha256)) if pdf_sha256 else None
    return f'{base}:review:{pdf_sha256}:{review_digest(review)}' if review else base


SECTIONS = ('abstract', 'description', 'claims')
BLOCKS = {
    'description-line': 'paragraph', 'description-paragraph': 'paragraph',
    'claim-text': 'claim_part', 'abstract': 'paragraph',
}
TAGS = {
    'smallcaps': 'small_caps',
    'heading': 'heading', 'p': 'paragraph', 'b': 'bold', 'strong': 'bold',
    'u': 'underline', 'i': 'italic', 'em': 'italic', 'sup': 'superscript', 'sub': 'subscript',
    'pre': 'preformatted', 'br': 'break', 'figure-callout': 'figure_reference',
    'figref': 'figure_link', 'claim-ref': 'claim_reference', 'claim-statement': 'preamble',
    'table': 'table', 'thead': 'table_head', 'tbody': 'table_body', 'tfoot': 'table_foot',
    'tr': 'row', 'td': 'cell', 'th': 'header_cell', 'ul': 'list', 'ol': 'ordered_list',
    'li': 'item', 'math': 'math', 'description-of-drawings': 'drawing_description',
    'summary-of-invention': 'summary', 'para-num': 'paragraph_marker',
}
GROUPS = {'abstract', 'div', 'span', 'maths', 'tables', 'patent-tables'}
MATH = set('mi mo mn mtext mrow msub msup msubsup mfrac mtr mtd mtable mspace msqrt mroot mover munder munderover mfenced mstyle mpadded maligngroup malignmark'.split())
ATTRS = ('id', 'idref', 'idrefs', 'num', 'label', 'rowspan', 'colspan', 'cols',
         'align', 'lang', 'xml:space', 'overflow', 'filenames', 'listing-type')
BLOCKED = {'script', 'style', 'iframe', 'object', 'embed', 'svg', 'template', 'form'}


def build_node(element: html.HtmlElement, key: str, doc: Document,
               math: bool = False, review: LabelReview | None = None) -> Node:
    tag = element.tag
    classes = element.get('class', '').split()
    path = element.getroottree().getpath(element)
    kind = TAGS.get(tag, 'group' if tag in GROUPS else 'unsupported')
    if tag == 'div':
        kind = next((BLOCKS[c] for c in classes if c in BLOCKS), 'group')
        if 'claim' in classes and element.get('num'):
            kind = 'claim'
    if math and tag in MATH:
        kind = 'math_element'
    node = Node(kind, key, path)
    if tag in BLOCKED:
        doc.warn('blocked_content', path)
        return node
    if kind == 'unsupported':
        doc.warn('unsupported_element', path)
    node.attributes = {a: element.get(a) for a in ATTRS if a in element.attrib}
    if kind == 'math_element':
        node.attributes['operator'] = tag
        presentation(element, node, doc)
    if kind in ('cell', 'header_cell'):
        for attr in ('rowspan', 'colspan'):
            if not re.fullmatch(r'[1-9][0-9]{0,3}', node.attributes.get(attr, '1')):
                doc.warn('invalid_span', path)
                del node.attributes[attr]
    raw = element.get('num', '')
    if kind == 'claim':
        node.label = raw
    if kind == 'paragraph' and 'description-line' in classes:
        marker = element.getprevious()
        if marker is not None and marker.tag == 'para-num':
            node.label = marker.get('num')
            if not node.label or node.label.strip('[]') != raw:
                doc.warn('paragraph_label_conflict', path)
            node.attributes['label_source'] = 'marker'
    def add_text(value: str | None, source: str) -> None:
        if value:
            node.children.append(Node('text', f'{key}.{len(node.children)}', source, text=value))

    text = element.text
    if node.label and node.kind == 'paragraph' and raw.isdecimal() and text:
        prefix = re.match(rf'^\s*{re.escape(raw)}\.(?=\s|FIGS?\.)\s*', text)
        if prefix and node.attributes.get('label_source') == 'marker':
            node.attributes['inline_prefix'] = prefix[0]
            text = text[prefix.end():]
            printed = review.get(element.get('id', '')) if review else None
            if (printed and node.label == f'[{raw}]' and prefix[0] == f'{raw}. '
                    and printed.label == f'[{raw.zfill(4)}]'):
                node.attributes.update(source_label=node.label, label_source='reviewed_pdf',
                                       pdf_page=str(printed.page))
                node.label = printed.label
            else:
                doc.warn('check_inline_prefix', path)
    add_text(text, path + '/text()[1]')
    for child in element:
        source = child.getroottree().getpath(child)
        if isinstance(child.tag, str):
            hidden = bool(re.search(r'(?:^|;)\s*display\s*:\s*none\s*(?:;|$)',
                                    child.get('style', ''), re.I))
            if child.tag == 'para-num' and not child.text_content().strip():
                after = child.getnext()
                if after is None or 'description-line' not in after.get('class', '').split():
                    doc.warn('detached_marker', source)
            elif (hidden and child.tag == 'span' and node.kind == 'paragraph'
                  and node.label and child.text_content().strip() == node.label
                  and 'hidden_label' not in node.attributes):
                node.attributes['hidden_label'] = child.text_content()
                node.attributes['hidden_label_index'] = str(len(node.children))
            else:
                if hidden:
                    doc.warn('hidden_content', source)
                node.children.append(build_node(child, f'{key}.{len(node.children)}', doc,
                                                math or tag == 'math', review))
        add_text(child.tail, source + '/following-sibling::text()[1]')
    return node


def check_paragraphs(section: Node, doc: Document, review: LabelReview | None) -> None:
    """Consider list labels only when they exactly fill a gap between markers."""
    previous = 0
    items: list[Node] = []
    for node in section.walk():
        if node.kind == 'item' and re.fullmatch(r'0*[1-9][0-9]*', node.attributes.get('num', '')):
            items.append(node)
        if node.kind != 'paragraph' or not node.label:
            continue
        number = node.label.strip('[]')
        if not re.fullmatch('[0-9]{1,9}', number):
            doc.warn('invalid_paragraph_label', node.source_path)
            continue
        current = int(number)
        if current != previous + 1:
            if (previous and current == previous + len(items) + 1 and
                    all(item.attributes['num'].lstrip('0') == str(i)
                        for i, item in enumerate(items, previous + 1))):
                for item in items:
                    item.kind = 'paragraph'
                    item.label = item.attributes['num']
                    item.attributes['label_source'] = 'numbered_item'
                    printed = review.get(item.attributes.get('id', '')) if review else None
                    if printed and printed.label.strip('[]') == item.label:
                        item.label = printed.label
                        item.attributes.update(label_source='reviewed_pdf', pdf_page=str(printed.page))
                    else:
                        doc.warn('check_list_label', item.source_path)
            else:
                doc.warn('paragraph_sequence_conflict', node.source_path)
        items.clear()
        previous = current
    # An end-of-description list has no following marker to anchor its numbers.
    # Keep the items unnumbered until every printed label has been confirmed.
    if (previous and doc.edition.endswith(('A1', 'A9')) and
            all(item.attributes['num'] == f'{i:04d}'
                for i, item in enumerate(items, previous + 1))):
        for item in items:
            item.attributes['label_source'] = 'trailing_item'
    if review:
        join_continuations(section, review)


def normalize(raw: bytes | None, expected: str, *, pdf_sha256: str | None = None) -> Document:
    """Require a resolved edition. Never substitute a related grant or application."""
    data = raw or b''
    digest = hashlib.sha256(data).hexdigest() if data else None
    doc = Document(expected, digest, text_version(expected, digest or 'missing', pdf_sha256, data))
    if not data or data.lstrip().startswith(b'%PDF-'):
        doc.warn('structured_text_unavailable', expected)
        return doc
    parser = html.HTMLParser(encoding='utf-8', no_network=True, remove_comments=True)
    try:
        root = html.fromstring(data, parser=parser)
    except (ValueError, etree.ParserError, etree.XMLSyntaxError):
        doc.warn('malformed_html', expected)
        return doc
    ids = root.xpath('//dd[@itemprop="publicationNumber"]')
    if (not re.fullmatch(r'US[0-9]+(?:A[19]?|B[12])', expected)
            or len(ids) != 1 or ids[0].text_content().strip() != expected):
        doc.warn('identity_conflict', expected)
        return doc
    if (len(re.findall(rb'<section\b', data, re.I)) != len(re.findall(rb'</section\s*>', data, re.I))
            or any(err.type_name in {'ERR_TAG_NAME_MISMATCH', 'ERR_TAG_NOT_FINISHED',
                                     'ERR_INVALID_ENCODING'} for err in parser.error_log)):
        doc.warn('malformed_html', expected)
    sections = [s for s in root.xpath('//section[@itemprop]') if s.get('itemprop') in SECTIONS]
    counts = Counter(s.get('itemprop') for s in sections)
    for name in SECTIONS:
        if counts[name] != 1:
            doc.warn('duplicate_section' if counts[name] else 'missing_section', name)
    for section in sections:
        name = section.get('itemprop')
        blocks = section.xpath('.//*[@itemprop="content"]')
        if counts[name] != 1:
            continue
        if len(blocks) != 1 or section.xpath('.//section'):
            doc.warn('ambiguous_content', name)
            continue
        review = REVIEWS.get((expected, digest, pdf_sha256)) if name == 'description' else None
        node = build_node(blocks[0], name, doc, review=review)
        node.kind = name
        node.attributes['title'] = section.xpath('normalize-space(h2)')
        if not node.content().strip():
            doc.warn('empty_section', name)
        if name == 'description':
            check_paragraphs(node, doc, review)
        if name == 'claims':
            claims = list(node.walk('claim'))
            count = section.xpath('string(.//*[@itemprop="count"])').strip()
            if count:
                node.attributes['declared_count'] = count
            if not claims or (count and str(len(claims)) != count):
                doc.warn('claim_count_conflict', name)
            if blocks[0].xpath('.//*[@class="claim-text" and not(ancestor::*[@class="claim" and @num])]'):
                doc.warn('orphan_claim_text', name)
            status = sequence_status([(c.label or '', c.content().strip()) for c in claims])
            if status.startswith('check'):
                doc.warn('claim_sequence_conflict', name)
            for claim in claims:
                if not claim.content().strip() or len(list(claim.walk('claim'))) != 1:
                    doc.warn('invalid_claim', claim.source_path)
        doc.sections.append(node)
    historical.split_reviewed_claims(doc, pdf_sha256)
    return doc
