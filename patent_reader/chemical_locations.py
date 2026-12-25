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

from .grant_notices import heading


@dataclass(frozen=True)
class Target:
    token: str
    width: int
    height: int
    following: int
    standalone: bool = False


@dataclass(frozen=True)
class Block:
    page: int
    x: int
    y: int
    width: int
    height: int
    ink: int
    occupied: int
    continued: bool = False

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
    for node, chunk, before in zip(reversed(images), reversed(chunks), reversed(chunks[:-1])):
        token = node.get('id', '')
        if (token not in sizes or node.get('img-content') != 'chem'
                or not node.xpath('ancestor::chemistry') or node.get('inline') != 'no'):
            break
        width, height = sizes[token]
        following = len(' '.join(' '.join(chunk).split()))
        parent = node.xpath('ancestor::chemistry[1]')[0].getparent()
        standalone = len(parent.xpath('.//img')) == 1 and bool(''.join(before).strip())
        limit = 4096 if standalone else 2100
        if not (220 <= width <= 910 and 110 <= height <= limit and 14 <= following <= 3500):
            break
        result.append(Target(token, width, height, following, standalone))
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
                             bottom-top, int(band.sum()), len(run),
                             top == (360 if grant else 460) and continuation(column, top)))
    return out


Region = tuple[int, int, int, int, int]
Regions = tuple[Region, ...]


def continuation(column: np.ndarray, top: int) -> bool:
    """Check the centered printed continuation mark without reading claim text."""
    band = column[top:top+27]
    xs = np.flatnonzero(band.any(axis=0))
    return (140 <= len(xs) <= 155 and 153 <= xs[-1]-xs[0]+1 <= 164
            and abs(int(xs[0]+xs[-1]) - column.shape[1]) <= 24
            and 940 <= int(band.sum()) <= 1120
            and not column[top-4:top].any() and not column[top+27:top+30].any())


def split_regions(target: Target, first: Block, second: Block) -> Regions:
    """Require two consecutive columns, a printed cue, and one source illustration."""
    if not target.standalone or not second.continued or first.continued:
        return ()
    left = first.x < 1280
    if (second.x < 1280) == left or second.page != first.page + int(not left):
        return ()
    if not 2400 <= first.y+first.height <= 3150 or first.y < 410:
        return ()
    # Both pieces must be sparse diagrams. A continuation label alone, prose,
    # a table rule or an off-column image must not become the second piece.
    for part in (first, second):
        area = part.width * part.height
        origin = 305 if part.x < 1280 else 1290
        if not (part.height >= 180 and part.occupied >= .8 * part.height
                and .009 * area <= part.ink < .065 * area
                and origin+12 <= part.x and part.x+part.width <= origin+918
                and .6 * target.width <= part.width <= target.width+6):
            return ()
    # Typesetting removes white space at the break. Count the two drawings
    # without the continuation line. Never use the tolerance for isolated images.
    height = first.height + second.height - 27
    if not (.89 * target.height <= height <= target.height+10
            and abs(max(first.width, second.width)-target.width) <= 6):
        return ()
    # Preserve the relative horizontal placement and the printed continuation.
    parts = []
    for part in (first, second):
        page, _, y, _, bottom = part.region()
        x = 305 if part.x < 1280 else 1290
        parts.append((page, round(x*420/2560), y, round((x+930)*420/2560), bottom))
    return tuple(parts)


def locate(wanted: list[Target], printed: list[Block]) -> dict[str, Regions]:
    """Require an uninterrupted matching suffix, stopping at the first conflict."""
    result = {}
    index = len(printed)
    for target in wanted:
        ink = 0
        while index:
            index -= 1
            block = printed[index]
            area = block.width * block.height
            if block.height >= 96 and block.ink < area * .065:
                break
            ink += block.ink
        else:
            break
        if not (target.following * 72 <= ink <= target.following * 110 + 450
                and block.y+block.height < 3160):
            break
        if block.continued:
            if not index:
                break
            parts = split_regions(target, printed[index-1], block)
            if not parts:
                break
            index -= 1
            result[target.token] = parts
        elif (target.height <= 2100 and abs(block.width-target.width) <= 6
              and abs(block.height-target.height) <= 10
              and block.occupied >= block.height * .8 and block.ink >= area * .009):
            result[target.token] = (block.region(),)
        else:
            break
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


def correction(image: Image.Image, edition: str) -> bool:
    """Read only the notice header, in memory, on a plausible grant attachment."""
    if not re.fullmatch(r'US[0-9]+B[12]', edition):
        return False
    # Both centered heading lines must span the gutter. Avoid reading body columns.
    ink = ~np.asarray(image)[:, 1240:1290]
    if not ink[180:240].any() or not ink[250:320].any():
        return False
    band = io.BytesIO()
    image.crop((0, 0, image.width, 584)).save(band, 'PPM')
    text = subprocess.check_output(
        ['tesseract', 'stdin', 'stdout', '--psm', '6'], input=band.getvalue(),
        timeout=6, stderr=subprocess.DEVNULL).decode('utf-8', errors='replace')
    return heading(text, edition) == 'correction'


def scan(data: bytes, wanted: list[Target], grant: bool,
         edition: str = '') -> tuple[dict[str, Regions], int | None]:
    """Return suggested regions and the first trailing certificate page, if any."""
    if not wanted or len(data) > 64 * 1024 * 1024:
        return {}, None
    info = subprocess.run(['pdfinfo', '-'], input=data, capture_output=True,
                          check=True, timeout=6).stdout
    count = re.search(rb'(?m)^Pages:\s+(\d+)\s*$', info)
    if not count or not 2 <= (last := int(count[1])) <= 5000:
        return {}, None
    found: list[Block] = []
    certificate = None
    claim_end = None
    for page in range(last, max(1, last-8), -1):
        raw = subprocess.run(['pdftoppm', '-mono', '-singlefile', '-scale-to', '3300',
                              '-f', str(page), '-l', str(page), '-'],
                             input=data, capture_output=True, check=True, timeout=6).stdout
        with Image.open(io.BytesIO(raw), formats=['PPM']) as image:
            if image.size not in ((2550, 3300), (2560, 3300)) or image.mode != '1':
                return {}, None
            mask = ~np.asarray(image)
            if claim_end is None:
                if image.width != 2560 or not terminal(mask):
                    if not grant or last-page >= 4 or not correction(image, edition):
                        return {}, None
                    certificate = page
                    continue
                claim_end = page
            if image.width != 2560:
                return {}, None
            found = blocks(mask, page, grant) + found
        hits = locate(wanted, found)
        if (len(hits) == len(wanted) or claim_end-page == 3
                or (hits and min(x[0][0] for x in hits.values()) > page)):
            return hits, certificate
    return (locate(wanted, found), certificate) if claim_end is not None else ({}, None)


def detect(data: bytes, wanted: list[Target], grant: bool, edition: str = '') -> dict[str, Region]:
    """The original offline interface cannot skip pages without an edition."""
    # Legacy callers expect a single box. Never pass them a partial structure.
    return {key: parts[0] for key, parts in scan(data, wanted, grant, edition)[0].items()
            if len(parts) == 1}
