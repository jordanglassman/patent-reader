"""Conservative US claim-image candidates from the end of a portrait scan.

Measure ink, whitespace and printed order only. No glyph recognition. Positions
are suggestions, never reviewed citations or input to text normalization.
"""
from dataclasses import dataclass
import io
import re
import subprocess

from lxml import etree, html
import numpy as np
from PIL import Image


@dataclass(frozen=True)
class Target:
    token: str
    width: int
    height: int
    following: int


@dataclass(frozen=True)
class Block:
    page: int
    x: int
    y: int
    width: int
    height: int
    ink: int
    occupied: int

    def region(self) -> tuple[int, int, int, int, int]:
        # Preserve the entire isolated component group with a white border.
        return (self.page, *(round(v * 420 / 2560) for v in
                (self.x-12, self.y-12, self.x+self.width+12, self.y+self.height+12)))


def targets(root: html.HtmlElement, sizes: dict[str, tuple[int, int]]) -> list[Target]:
    sections = root.xpath('//section[@itemprop="claims"]')
    if len(sections) != 1:
        return []
    # Never silently skip a missing, malformed or non-chemical intervening image.
    section = sections[0]
    images = section.xpath('.//img')
    if not images or len(images) > 256:
        return []
    chunks: list[list[str]] = [[]]
    for event, node in etree.iterwalk(section, events=('start', 'end')):
        if event == 'start' and node.tag == 'img':
            chunks.append([])
        text = node.text if event == 'start' else node.tail
        if text and (node is not section or event == 'start'):
            chunks[-1].append(text)
    result = []
    for node, chunk in zip(reversed(images), reversed(chunks)):
        token = node.get('id', '')
        if (token not in sizes or node.get('img-content') != 'chem'
                or not node.xpath('ancestor::chemistry') or node.get('inline') != 'no'):
            break
        width, height = sizes[token]
        following = len(' '.join(' '.join(chunk).split()))
        if not (220 <= width <= 910 and 110 <= height <= 2100 and 14 <= following <= 3500):
            break
        result.append(Target(token, width, height, following))
        if len(result) == 24:
            break
    return result


def blocks(mask: np.ndarray, page: int, grant: bool) -> list[Block]:
    out = []
    # Exclude headers and the grant's center line numbers.
    for left, right in ((305, 1236), (1290, 2220)):
        column = mask[:, left:right]
        rows = np.flatnonzero(column.any(axis=1))
        rows = rows[rows >= (340 if grant else 410)]
        for run in np.split(rows, np.flatnonzero(np.diff(rows) > 36) + 1):
            if not len(run):
                continue
            top, bottom = int(run[0]), int(run[-1])+1
            band = column[top:bottom]
            xs = np.flatnonzero(band.any(axis=0))
            out.append(Block(page, left+int(xs[0]), top, int(xs[-1]-xs[0])+1,
                             bottom-top, int(band.sum()), len(run)))
    return out


def locate(wanted: list[Target], printed: list[Block]) -> dict[str, tuple[int, int, int, int, int]]:
    """Require an uninterrupted matching suffix, stopping at the first conflict."""
    result = {}
    index = len(printed)
    for target in wanted:
        ink = 0
        while index:
            index -= 1
            block = printed[index]
            area = block.width * block.height
            # A tall, sparse group interrupts prose even if it fails the size test.
            if block.height >= 96 and block.ink < area * .065:
                break
            ink += block.ink
        else:
            break
        # Calibrated 300 dpi body type. Small allowances cover terminal stars.
        if not (target.following * 72 <= ink <= target.following * 110 + 450
                and abs(block.width-target.width) <= 6
                and abs(block.height-target.height) <= 10
                and block.occupied >= block.height * .8
                and block.ink >= area * .009
                and block.y+block.height < 3160):
            break
        result[target.token] = block.region()
    return result


def terminal(mask: np.ndarray) -> bool:
    """Five evenly spaced closing marks in the final occupied column."""
    for left, right in ((1290, 2220), (305, 1236)):
        column = mask[:, left:right]
        rows = np.flatnonzero(column.any(axis=1))
        if not len(rows) or rows[-1] <= 410:
            continue
        line = np.split(rows, np.flatnonzero(np.diff(rows) > 2)+1)[-1]
        if not 13 <= len(line) <= 18:
            return False
        xs = np.flatnonzero(column[line].any(axis=0))
        marks = np.split(xs, np.flatnonzero(np.diff(xs) > 9)+1)
        return (len(marks) == 5 and 330 <= xs[0] <= 360
                and all(12 <= len(mark) <= 19 for mark in marks)
                and all(52 <= gap <= 58 for gap in np.diff([m[0] for m in marks])))
    return False


def detect(data: bytes, wanted: list[Target], grant: bool) -> dict[str, tuple[int, int, int, int, int]]:
    if not wanted or len(data) > 64 * 1024 * 1024:
        return {}
    info = subprocess.run(['pdfinfo', '-'], input=data, capture_output=True,
                          check=True, timeout=6).stdout
    count = re.search(rb'(?m)^Pages:\s+(\d+)\s*$', info)
    if not count or not 2 <= (last := int(count[1])) <= 5000:
        return {}
    found: list[Block] = []
    for page in range(last, max(1, last-4), -1):
        raw = subprocess.run(['pdftoppm', '-mono', '-singlefile', '-scale-to', '3300',
                              '-f', str(page), '-l', str(page), '-'],
                             input=data, capture_output=True, check=True, timeout=6).stdout
        with Image.open(io.BytesIO(raw), formats=['PPM']) as image:
            if image.size != (2560, 3300) or image.mode != '1':
                return {}
            mask = ~np.asarray(image)
            if page == last and not terminal(mask):
                return {}
            found = blocks(mask, page, grant) + found
        hits = locate(wanted, found)
        if len(hits) == len(wanted) or (found and hits and min(x[0] for x in hits.values()) > page):
            return hits
    return locate(wanted, found)
