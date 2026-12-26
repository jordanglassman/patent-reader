"""Verify HTML paragraph numbers against isolated bracketed labels in US scans.

Never transcribe body text. Require a complete independent match in reading
order before changing any label or resolving its provisional diagnostic.
"""
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from drawings import SharedScans

from .folio_headers import HEADER_FONT, _mask, digit
from .model import Document
from .scan_geometry import application_scan

VERSION = 'printed-labels-4'
PENDING = {'check_inline_prefix', 'check_list_label'}
# Native page size -> left column label start, right column start, list indent.
LAYOUTS = {(2320, 3408): (250, 1223, 75),
           (2560, 3300): (330, 1303, 38),
           (2550, 3300): (330, 1303, 38)}


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    edges = np.flatnonzero(np.diff(mask, prepend=False, append=False))
    return [(int(a), int(b)) for a, b in edges.reshape(-1, 2)]


def _bracket(ink: np.ndarray) -> bool:
    h, w = ink.shape
    return (7 <= w <= 11 and 30 <= h <= 36 and
            ink[:, :4].any(axis=1).all() and not ink[5:-5, -2:].any() and
            ink[:4, -2:].any() and ink[-4:, -2:].any())


def _label(ink: np.ndarray) -> str | None:
    spans = _runs(ink.any(axis=0))
    if len(spans) != 6 or not 2 <= spans[0][0] <= 6 or not 91 <= spans[-1][1] <= 103:
        return None
    left, *digits, right = [ink[:, a:b] for a, b in spans]
    if not _bracket(left) or not _bracket(right[:, ::-1]):
        return None
    value = ''
    for glyph in digits:
        if not (12 <= glyph.shape[1] <= 18 and 23 <= glyph.any(axis=1).sum() <= 28):
            return None
        number = digit(_mask(Image.fromarray(glyph)))
        if number is None:
            return None
        value += str(number)
    return f'[{value}]'


def page_labels(image: Image.Image) -> list[str]:
    if image.mode != '1' or image.size not in LAYOUTS:
        return []
    left, right, indent = LAYOUTS[image.size]
    labels = []
    for column in (left, right):
        found = []
        for x in (column, column+indent, column+2*indent):
            ink = ~np.asarray(image.crop((x-4, 380, x+105, 3150)))
            for a, b in _runs(ink[:, :14].any(axis=1)):
                if 30 <= b-a <= 36:
                    label = _label(ink[a:b])
                    if label:
                        found.append((a, label))
        labels.extend(label for _, label in sorted(found))
    return labels


def scan(pdf: Path, *, shared: SharedScans | None = None) -> list[tuple[int, str]]:
    """Use only one full-size, unrotated bilevel image per page."""
    def output(*args: str) -> str:
        return subprocess.run([*args, str(pdf)], capture_output=True, timeout=30,
                              check=True).stdout.decode(errors='replace')
    info = output('pdfinfo', '-box', '-f', '1', '-l', '999999')
    inventory = (shared.inventory.decode(errors='replace') if shared else output('pdfimages', '-list'))
    pages = [line.split() for line in inventory.splitlines()[2:] if line.strip()]
    count = re.search(r'^Pages:\s+(\d+)', info, re.M)
    if not count or not 2 <= len(pages) <= 500 or len(pages) != int(count[1]):
        return []
    if not application_scan(info, inventory):
        for page, row in enumerate(pages, 1):
            if (len(row) < 14 or row[0] != str(page) or row[2] != 'image' or
                    row[5:8] != ['gray', '1', '1'] or row[12:14] != ['72', '72'] or
                    (int(row[3]), int(row[4])) not in LAYOUTS or
                    not re.search(rf'^Page\s+{page} rot:\s+0\s*$', info, re.M)):
                return []
            for kind in ('MediaBox', 'CropBox'):
                if not re.search(rf'^Page\s+{page} {kind}:\s+0\.00\s+0\.00\s+{row[3]}\.00\s+{row[4]}\.00\s*$', info, re.M):
                    return []
    readings: list[tuple[int, str]] = []
    if shared:
        # Keep all page-box, rotation and resolution checks above. A sorted
        # list alone is insufficient evidence of the printed page number.
        if len(shared.paths) != len(pages):
            raise ValueError('Incomplete shared PDF scans')
        for page, (path, row) in enumerate(zip(shared.paths, pages, strict=True), 1):
            match = re.fullmatch(r'scan-(\d+)-\d+\.pbm', path.name)
            if not match or int(match[1]) != page:
                raise ValueError('Shared PDF page order mismatch')
            with Image.open(path) as image:
                if image.mode != '1' or image.size != (int(row[3]), int(row[4])):
                    raise ValueError('Shared PDF image layout mismatch')
                if page > 1:
                    readings.extend((page, label) for label in page_labels(image))
        return readings
    with TemporaryDirectory() as folder:
        for start in range(2, len(pages)+1, 16):
            end = min(start+15, len(pages))
            prefix = Path(folder)/'sheet'
            subprocess.run(['pdfimages', '-p', '-f', str(start), '-l', str(end), str(pdf),
                            str(prefix)], check=True, capture_output=True, timeout=60)
            paths = sorted(prefix.parent.glob('sheet-*.pbm'))
            if len(paths) != end-start+1:
                return []
            for page, path in enumerate(paths, start):
                if int(path.stem.split('-')[1]) != page:
                    return []
                with Image.open(path) as image:
                    readings.extend((page, label) for label in page_labels(image))
                path.unlink()
    return readings


def verify(doc: Document, readings: list[tuple[int, str]]) -> bool:
    """Resolve only the two known HTML patterns, never infer a missing number."""
    if not re.fullmatch(r'US[0-9]+A[19]', doc.edition):
        return False
    description = next(doc.walk('description'), None)
    if description is None:
        return False
    paragraphs = [p for p in description.walk() if (p.kind == 'paragraph' and p.label)
                  or (p.kind == 'item' and p.attributes.get('label_source') == 'trailing_item')]
    if len(paragraphs) < 3 or len(readings) != len(paragraphs):
        return False
    pending = {d.location: d.code for d in doc.diagnostics if d.code in PENDING}
    # Trailing list items have no displayed paragraph label or diagnostic.
    # Only promote them if the entire sequence is independently proven.
    pending.update({p.source_path: 'check_list_label' for p in paragraphs if p.kind == 'item'})
    if not pending or any(d.code in {'invalid_paragraph_label', 'paragraph_label_conflict',
                                     'paragraph_sequence_conflict', 'detached_marker',
                                     'malformed_html'} for d in doc.diagnostics):
        return False
    # A zero-numbered item with its own contents can be a continuation.
    # Confirming digits alone cannot establish the boundaries of that text.
    for item in description.walk('item'):
        if item.attributes.get('num') == '0000' and any(
                c.kind != 'list' and (c.kind != 'text' or c.text.strip()) for c in item.children):
            return False
    inline = 'check_inline_prefix' in pending.values()
    if inline and (len(pending) != len(paragraphs) or set(pending.values()) != {'check_inline_prefix'}):
        return False
    matched = set()
    previous = 1
    for i, (node, (page, printed)) in enumerate(zip(paragraphs, readings), 1):
        raw = node.attributes.get('num')
        if page < max(previous, 2) or printed != f'[{i:04d}]' or raw not in (str(i), printed[1:-1]):
            return False
        previous = page
        code = pending.get(node.source_path)
        if code == 'check_inline_prefix':
            prefix = node.attributes.get('inline_prefix', '')
            if (node.attributes.get('label_source') != 'marker' or node.label != f'[{raw}]'
                    or prefix.strip() != raw+'.' or not node.content().strip()):
                return False
        elif code == 'check_list_label':
            if raw != printed[1:-1] or not node.content().strip():
                return False
            if node.kind == 'item':
                if node.attributes.get('label_source') != 'trailing_item' or node.label:
                    return False
            elif node.attributes.get('label_source') != 'numbered_item' or node.label != raw:
                return False
        elif node.label != printed:
            return False
        if code:
            matched.add(node.source_path)
    if matched != pending.keys():
        return False
    for node, (page, printed) in zip(paragraphs, readings):
        if node.source_path in matched:
            node.kind = 'paragraph'
            node.attributes.update(source_label=node.label or node.attributes['num'], label_source='verified_pdf', pdf_page=str(page))
            node.label = printed
    doc.diagnostics = [d for d in doc.diagnostics if d.code not in PENDING or d.location not in matched]
    return True
