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

# PDF page 29 (printed page 19), left column. The bold 4 is inline in
# both sources. This review supports a reading boundary, not a new source claim.
INLINE_CLAIM_PAIR = (
    'US20260386463A1',
    '2bd1b71b18efd1101211c5077d77347a3853e0ad0678ca11365f4c718f627580',
    '6211915f97387d72bc4d779136c23bc182e9cae26ea26c70275fbbf45cf9b1f2',
)


def text_version(edition: str, digest: str, pdf_sha256: str | None, data: bytes) -> str:
    base = f'{VERSION}:{digest}'
    # Only invalidate editions that can contain the newly supported inline tag.
    if re.search(rb'<smallcaps\b', data, re.I):
        base += ':smallcaps-1'
    if re.search(rb'<(?:chemistry|mspace|sub2|sup2)\b', data, re.I):
        base += ':notation-1'
    if edition.startswith('US') and re.search(rb'<chemistry\b|CUSTOM-CHARACTER-', data, re.I):
        base += ':image-references-1'
    if re.search(rb'<semantics\b', data, re.I):
        base += ':math-bars-1'
    if (edition, digest, pdf_sha256) == INLINE_CLAIM_PAIR:
        return f'{base}:inline-claim-1:{pdf_sha256}'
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
    'smallcaps': 'small_caps', 'sub2': 'subscript', 'sup2': 'superscript',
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


def _annotated_bar(element: html.HtmlElement, side: str) -> bool:
    """Recognize only a redundant Mathematica label on a literal MathML bar."""
    if (element.tag != 'semantics' or len(element) != 2
            or any(k not in ('definitionurl', 'encoding') or v for k, v in element.items())
            or (element.text or '').strip()):
        return False
    op, label = element
    return (op.tag == 'mo' and not op.attrib and not len(op) and op.text == '❘'
            and not (op.tail or '').strip() and not (label.tail or '').strip()
            and label.tag == 'annotation' and not len(label)
            and label.attrib == {'encoding': 'Mathematica'}
            and label.text == rf'"\[{side}BracketingBar]"')


def _image_elements(root: html.HtmlElement, edition: str) -> set[html.HtmlElement]:
    """Only plain image links and their matching CDX/MOL metadata are understood."""
    from .chemistry import validated_images

    known = set()
    for token, (image, url, _, _) in validated_images(root, edition).items():
        link = image.getparent()
        if (link.tag != 'a' or set(link.keys()) != {'href'} or len(link) != 1
                or (link.text or '').strip() or (image.tail or '').strip()):
            continue
        if token.startswith('CUSTOM-CHARACTER-'):
            if next(image.iterancestors('chemistry'), None) is None:
                known.update((link, image))
            continue
        block = link.getparent()
        wrapper = block.getparent()
        if (block.tag != 'div' or block.get('class') != 'patent-image' or len(block) != 1
                or wrapper is None or wrapper.tag != 'chemistry' or wrapper[0] != block
                or image.get('img-content') not in ('chem', 'table')):
            continue
        known.update((link, image))
        if len(wrapper) == 1:
            known.add(wrapper)
            continue
        meta = wrapper[1]
        if (len(wrapper) != 2 or meta.tag != 'attachments' or meta.attrib or len(meta) != 2
                or (meta.text or '').strip() or not wrapper.get('id')):
            continue
        stem = url.rsplit('/', 1)[-1][:-4]
        if all(child.tag == 'attachment' and not len(child)
               and not (child.text or '').strip() and not (child.tail or '').strip()
               and child.attrib == {'attachment-type': ext, 'idref': wrapper.get('id'),
                                    'file': stem + '.' + ext.upper()}
               for child, ext in zip(meta, ('cdx', 'mol'))):
            known.update((wrapper, meta, *meta))
    return known


def build_node(element: html.HtmlElement, key: str, doc: Document,
               math: bool = False, review: LabelReview | None = None,
               images: set[html.HtmlElement] | None = None) -> Node:
    # Keep the original operator XPath and the wrapper's tail. Unknown or
    # mismatched annotations take the normal diagnostic path without data loss.
    if math and element.tag == 'semantics':
        row = element.getparent()
        if (row.tag == 'mrow' and len(row) >= 3 and element in (row[0], row[-1])
                and _annotated_bar(row[0], 'Left') and _annotated_bar(row[-1], 'Right')):
            return build_node(element[0], key, doc, math, review)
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
    if doc.edition.startswith('WO'):
        if tag == 'claim':
            kind = 'claim'
        if tag in ('claims', 'description', 'claim-text', 'invention-title'):
            kind = {'claim-text': 'claim_part', 'invention-title': 'heading'}.get(tag, 'group')
        if tag in ('ol', 'li') and key.startswith('claims.'):
            kind = 'group'
    node = Node(kind, key, path)
    if tag in BLOCKED:
        doc.warn('blocked_content', path)
        return node
    node.attributes = {a: element.get(a) for a in ATTRS if a in element.attrib}
    if images and element in images:
        if tag == 'img':
            if element.get('img-content') != 'character':
                node.attributes = {'missing_structure': 'true'}
            doc.warn('chemical_image_reference', path)
        else:
            node.kind = 'group'
    elif tag == 'img' and next(element.iterancestors('chemistry'), None) is not None:
        node.attributes = {'missing_structure': 'true'}
        doc.warn('missing_structure_image', path)
    elif kind == 'unsupported':
        doc.warn('unsupported_element', path)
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
                                                math or tag == 'math', review, images))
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


def split_inline_claim(section: Node, doc: Document) -> None:
    """Move existing runs into a separately selectable block without editing them."""
    claims = list(section.walk('claim'))
    if (section.attributes.get('declared_count') != '19' or
            [c.label for c in claims] != [f'{i:05d}' for i in range(1, 21) if i != 4]):
        return
    third = claims[2]
    parts = list(third.walk('claim_part'))
    if len(parts) != 2:
        return
    runs = parts[1].children
    if ([n.kind for n in runs] != ['text', 'bold', 'text', 'claim_reference', 'text']
            or runs[1].content() != '4' or not runs[2].text.startswith('. ')
            or runs[3].attributes.get('idref') != 'CLM-00001'):
        return
    # Closing indentation belongs after the moved text, in its original order.
    if parts[1] not in parts[0].children or parts[0] not in third.children:
        return
    inner_end = parts[0].children.index(parts[1]) + 1
    outer_end = third.children.index(parts[0]) + 1
    tail = parts[0].children[inner_end:] + third.children[outer_end:]
    if any(n.kind != 'text' or n.text.strip() for n in tail):
        return
    parent = next(n for n in section.walk() if third in n.children)
    marker = runs[1]
    key = third.id + '.inline'
    part = Node('claim_part', key + '.body', marker.source_path, children=runs[1:])
    fourth = Node('claim', key, marker.source_path, label=marker.content(),
                  attributes={'label_source': 'inline', 'pdf_page': '29'}, children=[part, *tail])
    del runs[1:]
    del parts[0].children[inner_end:]
    del third.children[outer_end:]
    parent.children.insert(parent.children.index(third) + 1, fourth)
    section.attributes['source_title'] = section.attributes['title']
    section.attributes['title'] = 'Claims'
    doc.warn('inline_claim_boundary', marker.source_path)


def normalize(raw: bytes | None, expected: str, *, pdf_sha256: str | None = None,
              international: bool = False) -> Document:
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
    pattern = r'WO[0-9]{10}A[12]' if international else r'US[0-9]+(?:A[19]?|B[12])'
    if (not re.fullmatch(pattern, expected)
            or len(ids) != 1 or ids[0].text_content().strip() != expected):
        doc.warn('identity_conflict', expected)
        return doc
    if (len(re.findall(rb'<section\b', data, re.I)) != len(re.findall(rb'</section\s*>', data, re.I))
            or any(err.type_name in {'ERR_TAG_NAME_MISMATCH', 'ERR_TAG_NOT_FINISHED',
                                     'ERR_INVALID_ENCODING'} for err in parser.error_log)):
        doc.warn('malformed_html', expected)
    if international:
        # Google places hidden original words next to a translation. Keep the
        # translated tail separate from the original, retained in the raw file.
        translated = bool(root.xpath('//section//*[@itemprop="translatedLanguage"]'))
        for src in root.xpath('//section//span[@class="google-src-text"]'):
            if src.tail and src.tail.strip() and translated:
                src.drop_tree()
            else:
                doc.warn('hidden_content', src.getroottree().getpath(src))
    images = _image_elements(root, expected) if not international and root.find('.//img') is not None else None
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
        node = build_node(blocks[0], name, doc, review=review, images=images)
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
            parent = 'ancestor::*[@class="claim" and @num]'
            if international:
                parent += ' or ancestor::claim[@num]'
                ocr = blocks[0].xpath('descendant-or-self::*[@load-source="WIPO-OCR"]')
                for claim in claims:
                    text = claim.content().strip()
                    label = claim.label or ''
                    if (re.fullmatch(r'[1-9][0-9]{0,4}', label) and text
                            and not re.match(r'[0-9]+\s*[.)]', text)
                            and not ocr):
                        part = next(claim.walk('claim_part'), claim)
                        part.children.insert(0, Node('text', claim.id + '.num', claim.source_path + '/@num',
                                                     text=label + '. '))
            if blocks[0].xpath(f'.//*[@class="claim-text" and not({parent})]'):
                doc.warn('orphan_claim_text', name)
            if (expected, digest, pdf_sha256) == INLINE_CLAIM_PAIR:
                split_inline_claim(node, doc)
                claims = list(node.walk('claim'))
            status = sequence_status([(c.label or '', c.content().strip()) for c in claims])
            if status.startswith('check'):
                doc.warn('claim_sequence_conflict', name)
            for claim in claims:
                if not claim.content().strip() or len(list(claim.walk('claim'))) != 1:
                    doc.warn('invalid_claim', claim.source_path)
        doc.sections.append(node)
    historical.split_reviewed_claims(doc, pdf_sha256)
    return doc
