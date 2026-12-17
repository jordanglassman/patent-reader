"""Paragraph labels and continuations visually checked against published PDF bytes."""
from hashlib import sha256
import json
from typing import NamedTuple

from .model import Node


class PrintedLabel(NamedTuple):
    page: int
    label: str
    continuations: tuple[str, ...] = ()


LabelReview = dict[str, PrintedLabel]  # HTML element ID to printed evidence

REVIEWS: dict[tuple[str, str, str], LabelReview] = {
    # Every paragraph start checked against the original PDF. The HTML
    # marker and inline prefix both omit the printed leading zeroes.
    ('US20010000001A1',
     'a1f4f5c47226a1546b47c5683d7f087ae32140219847a610383a5ecfc2386a8a',
     '9577f7b32731e13063843ba426cf4dca32ef206aa47b9e7538129211b4dad94f'): {
        f'P-{n:05d}': PrintedLabel(page, f'[{n:04d}]')
        for page, first, last in ((2, 1, 9), (3, 10, 22), (4, 23, 30), (5, 31, 37))
        for n in range(first, last + 1)
    },
    ('US20230008565A1',
     'fac15439c021da007ee82add1fe7deb1576c193ab8447482f785c77d18c7ce93',
     'd02f762030e5d1981688bdd0938430703bddf0786381d9b15724b5f5ccb88f8c'): {
        'ul0001-0001': PrintedLabel(75, '[0294]'),
        'ul0001-0002': PrintedLabel(75, '[0295]'),
    },
    ('US20230176187A1',
     'be721d4e7ed0d327c010282ff01774fe7556727aa1adbf794eae265dedc7b5a4',
     '15d584823d6716d06f7cd91b1b69ae04149bf73d2bbae28f5145922d3687036e'): {
        'ul0001-0001': PrintedLabel(19, '[0053]'),
        'ul0001-0002': PrintedLabel(19, '[0054]'),
        'ul0001-0003': PrintedLabel(19, '[0055]'),
        'ul0001-0004': PrintedLabel(19, '[0056]'),
        'ul0001-0005': PrintedLabel(19, '[0057]'),
        'ul0001-0006': PrintedLabel(19, '[0058]'),
        'ul0002-0001': PrintedLabel(21, '[0079]'),
        'ul0002-0002': PrintedLabel(21, '[0080]'),
        'ul0002-0003': PrintedLabel(21, '[0081]'),
        'ul0002-0004': PrintedLabel(21, '[0082]'),
        'ul0002-0005': PrintedLabel(21, '[0083]'),
        'ul0002-0006': PrintedLabel(21, '[0084]'),
        'ul0002-0007': PrintedLabel(21, '[0085]'),
        'ul0003-0001': PrintedLabel(21, '[0087]', ('ul0003-0002', 'ul0003-0003')),
        'ul0003-0004': PrintedLabel(21, '[0088]', ('ul0003-0005', 'ul0003-0006')),
        'ul0003-0007': PrintedLabel(21, '[0089]', ('ul0003-0008',)),
    },
}


def review_digest(review: LabelReview) -> str:
    return sha256(json.dumps(review, sort_keys=True).encode()).hexdigest()


def join_continuations(section: Node, review: LabelReview) -> None:
    """Keep the original source nodes and whitespace within each verified paragraph."""
    for group in list(section.walk('list')):
        paragraph = None
        remaining: tuple[str, ...] = ()
        children = []
        for child in group.children:
            key = child.attributes.get('id', '')
            if paragraph and remaining:
                if child.kind == 'text' and not child.text.strip():
                    paragraph.children.append(child)
                    continue
                if child.kind == 'item' and key == remaining[0] and child.attributes.get('num') == '0000':
                    child.kind = 'group'
                    paragraph.children.append(child)
                    remaining = remaining[1:]
                    continue
            children.append(child)
            paragraph = child if child.attributes.get('label_source') == 'reviewed_pdf' else None
            remaining = review[key].continuations if paragraph else ()
        group.children = children
