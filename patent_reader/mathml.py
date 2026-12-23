"""Accept only mathematical presentation attributes the reader can render."""
import re

from .model import Document, Node

STYLE = {'displaystyle': {'true', 'false'}, 'mathsize': {'normal'},
         'mathvariant': {'bold', 'normal'}}
ALIGN = {'columnalign': {'left', 'center', 'right'}}
BOOL = {'true', 'false'}
SUPPORTED = {
    'mi': {'mathvariant': {'normal'}},
    'mstyle': STYLE, 'mo': {'stretchy': BOOL},
    'mfenced': {'open': None, 'close': None, 'separators': None},
    'mtable': {**ALIGN, 'equalcolumns': BOOL, 'equalrows': BOOL},
    'mtr': ALIGN, 'mtd': ALIGN,
}


def presentation(element, node: Node, doc: Document) -> None:
    tag = element.tag
    if tag == 'mspace':
        for name, value in element.attrib.items():
            if name in ('width', 'height') and re.fullmatch(r'[0-9](?:\.[0-9]+)?e[mx]', value):
                node.attributes[name] = value
            else:
                doc.warn('unsupported_math_layout', node.source_path)
        return
    rules = SUPPORTED.get(tag, {})
    for key, value in element.attrib.items():
        if key in rules and (rules[key] is None or value in rules[key]):
            node.attributes[key] = value
        elif key not in node.attributes:
            doc.warn('unsupported_math_layout', node.source_path)
    if tag not in ('malignmark', 'maligngroup'):
        return
    # A leading group in a table cell aligns the row at the cell start.
    # A leading mark in an msub occupies the empty base of a trailing script.
    parent = element.getparent()
    supported = (parent.tag == 'mtd' if tag == 'maligngroup' else
                 parent.tag == 'msub' and len(parent) >= 2)
    if (not supported or element.getprevious() is not None or len(element)
            or element.text_content().strip() or (parent.text or '').strip()):
        doc.warn('unsupported_math_layout', node.source_path)
