"""US chemistry candidates from printed order and surrounding prose.

Measure ink, whitespace and printed order only. No glyph recognition. Positions
are suggestions, never reviewed citations or input to text normalization.
"""
from dataclasses import dataclass
from itertools import groupby
import io
import re
import subprocess

from lxml import etree, html
import numpy as np
from PIL import Image

from .grant_notices import MAX_CERTIFICATE_PAGES, certificate_header, certificate_position


@dataclass(frozen=True)
class Target:
    token: str
    width: int
    height: int
    following: int
    standalone: bool = False
    suffix: bool = True
    neighbor: str | None = None
    remaining: int = 0
    group_slot: int = 0
    stack_slot: int = 0
    stack_size: int = 0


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
    chain: bool = False
    group_rows: int = 0
    paired: tuple[tuple[int, int, int], ...] = ()

    def region(self) -> tuple[int, int, int, int, int]:
        # Preserve the entire isolated component group with a white border.
        return (self.page, *(round(v * 420 / 2560) for v in
                (self.x-12, self.y-12, self.x+self.width+12, self.y+self.height+12)))


def targets(root: html.HtmlElement, sizes: dict[str, tuple[int, int]], *,
            grant: bool = False) -> list[Target]:
    """Count intervening text in source order, including unsupported image boundaries."""
    claims = root.xpath('//section[@itemprop="claims"]')
    if len(claims) != 1 or not sizes:
        return []
    description = root.xpath('//section[@itemprop="description"]')
    result: list[Target] = []
    remaining = 0
    for section in claims + (description if len(description) == 1 else []):
        images = section.xpath('.//img')
        if len(images) > 2000:
            break
        chunks: list[list[str]] = [[]]
        for event, node in etree.iterwalk(section, events=('start', 'end')):
            if event == 'start' and node.tag == 'img':
                chunks.append([])
            text = node.text if event == 'start' else node.tail
            if text and (node is not section or event == 'start'):
                chunks[-1].append(text)
        lengths = [len(' '.join(' '.join(chunk).split())) for chunk in chunks]
        stack = stack_targets(images, lengths, sizes) if section is claims[0] else []
        result.extend(stack)
        # The final two claim images must be adjacent siblings in the same claim.
        pair = []
        if (grant and not stack and section is claims[0] and len(images) >= 2 and not lengths[-2]
                and lengths[-3] and 14 <= lengths[-1] <= 500):
            a, b = images[-2:]
            parents = a.xpath('ancestor::chemistry[1]')
            if (parents and parents[0].getnext() is not None
                    and parents[0].getnext() in b.xpath('ancestor::chemistry[1]')
                    and parents[0].getparent().xpath('.//img') == [a, b]
                    and a.xpath('ancestor::div[@class="claim"]')
                    and all(node.get('inline') == 'no' and node.get('img-content') == 'chem'
                            and node.get('id') in sizes
                            and 780 <= sizes[node.get('id')][0] <= 910
                            and 800 <= sizes[node.get('id')][1] <= 3000 for node in (a, b))):
                pair = [a, b]
        suffix = section is claims[0] and len(images) <= 256
        neighbor = None
        for i in range(len(images)-1, -1, -1):
            node = images[i]
            token = node.get('id', '')
            following = lengths[i+1]
            remaining += following
            if remaining > 70000 or len(result) >= 128:
                return _connected(result)
            if (token not in sizes or node.get('img-content') != 'chem'
                    or not node.xpath('ancestor::chemistry') or node.get('inline') != 'no'):
                suffix = False
                neighbor = None
                continue
            width, height = sizes[token]
            if stack and i >= len(images)-len(stack):
                suffix = False
                neighbor = None
                continue
            if node in pair:
                result.append(Target(token, width, height, following, suffix=False,
                                     remaining=remaining, group_slot=pair.index(node)+1))
                suffix = False
                neighbor = None
                continue
            parent = node.xpath('ancestor::chemistry[1]')[0].getparent()
            standalone = len(parent.xpath('.//img')) == 1 and lengths[i] > 0
            # Full-width claims use their own geometry. Keep them as barriers
            # for both narrow-column algorithms, including grouped source images.
            if (section is claims[0] and standalone and 1100 <= width <= 1900
                    and 180 <= height <= 950 and following >= 45):
                result.append(Target(token, width, height, following, standalone=True,
                                     suffix=False, remaining=remaining))
            if not (220 <= width <= 910 and 110 <= height <= (4096 if standalone else 2100)):
                suffix = False
                neighbor = None
                continue
            suffix = suffix and 14 <= following <= 32000
            result.append(Target(token, width, height, following, standalone, suffix,
                                 neighbor if 45 <= following <= 4000 else None, remaining))
            neighbor = token
        remaining += lengths[0]
    return _connected(result)


def _connected(items: list[Target]) -> list[Target]:
    neighbors = {x.neighbor for x in items}
    return [x for x in items if x.stack_slot or x.group_slot or x.width > 910 or x.suffix or x.neighbor or x.token in neighbors]


def chain_end(band: np.ndarray) -> bool:
    """Look for a continuous thin zigzag ending at a page break, without OCR."""
    h, w = band.shape
    if not (28 <= h <= 80 and 180 <= w <= 420 and .06 <= band.mean() <= .16):
        return False
    # Sample back from the free end at the supported 3300-pixel scan scale.
    # Each vertical slice must cross one stroke. Allow a label at the left.
    stroke = band[:, -161:]
    thickness = stroke.sum(axis=0)
    top = stroke.argmax(axis=0)
    bottom = h-1-stroke[::-1].argmax(axis=0)
    if (thickness.min() < 2 or thickness.max() > 7
            or np.any(bottom-top > thickness)):
        return False
    steps = np.diff((top+bottom)[::-8] / 2)
    if np.any(np.abs(steps) > 7):
        return False
    slopes = np.sign(steps[np.abs(steps) >= 3])
    legs = np.split(slopes, np.flatnonzero(np.diff(slopes))+1)
    return len(legs) == 4 and all(3 <= len(leg) <= 7 for leg in legs)


Region = tuple[int, int, int, int, int]
Regions = tuple[Region, ...]


def stack_targets(images: list[html.HtmlElement], lengths: list[int],
                  sizes: dict[str, tuple[int, int]]) -> list[Target]:
    """A final uninterrupted list of tall source images in one claim."""
    if len(images) < 2 or not 0 <= lengths[-1] <= 1000:
        return []
    parents = images[-1].xpath('ancestor::chemistry[1]')
    if not parents or not parents[0].xpath('ancestor::div[@class="claim"]'):
        return []
    parent = parents[0].getparent()
    group = parent.xpath('.//img')
    n = len(group)
    if (not 2 <= n <= 12 or group != images[-n:] or any(lengths[-n:-1])
            or not lengths[-n-1]):
        return []
    result = []
    previous = None
    for i, node in enumerate(group, 1):
        token = node.get('id', '')
        w, h = sizes.get(token, (0, 0))
        wrappers = node.xpath('ancestor::chemistry[1]')
        if (not wrappers or wrappers[0].getparent() is not parent
                or (previous is not None and previous.getnext() is not wrappers[0])
                or node.get('inline') != 'no' or node.get('img-content') != 'chem'
                or not 650 <= w <= 900 or not 1300 <= h <= 3100):
            return []
        previous = wrappers[0]
        result.append(Target(token, w, h, lengths[-1] if i == n else 0,
                             suffix=False, remaining=lengths[-1], stack_slot=i, stack_size=n))
    if len({t.token for t in result}) != n or max(t.width for t in result)-min(t.width for t in result) < 20:
        return []
    return result


def stack_bands(mask: np.ndarray, page: int, grant: bool) -> list[Block]:
    """Separate individual diagrams and small printed labels within each column."""
    result = []
    for left, right in ((305, 1236), (1290, 2220)):
        column = mask[:, left:right]
        rows = np.flatnonzero(column.any(axis=1))
        rows = rows[rows >= (340 if grant else 410)]
        for run in np.split(rows, np.flatnonzero(np.diff(rows) > 9)+1):
            if not len(run):
                continue
            y = int(run[0])
            ink = column[run]
            xs = np.flatnonzero(ink.any(axis=0))
            result.append(Block(page, left+int(xs[0]), y, int(xs[-1]-xs[0])+1,
                                int(run[-1])-y+1, int(ink.sum()), len(run),
                                (y in (360, 460) and len(run) <= 27 and continuation(column, y))
                                or (not grant and y == 497 and len(run) == 26
                                    and 140 <= len(xs) <= 155 and 153 <= xs[-1]-xs[0]+1 <= 164
                                    and abs(int(xs[0]+xs[-1])-column.shape[1]) <= 70
                                    and 940 <= ink.sum() <= 1120)))
    return result


def stack_partition(group: list[Target], rows: list[tuple[int, int]]) -> list[int]:
    """Count complete partitions, retaining only a unique path to each endpoint."""
    paths: dict[int, list[int] | None] = {0: []}
    for target in group:
        next_paths: dict[int, list[int] | None] = {}
        for start, path in paths.items():
            width = height = 0
            for end in range(start+1, min(start+8, len(rows))+1):
                w, h = rows[end-1]
                width = max(width, w)
                height += h
                if (end-start >= 2 and abs(width-target.width) <= 4
                        and target.height*.78 <= height <= target.height):
                    next_paths[end] = None if end in next_paths or path is None else path+[end]
        paths = next_paths
    return paths.get(len(rows)) or []


def stack_locations(group: list[Target], bands: list[Block]) -> dict[str, Regions]:
    """Match the complete last list, preserving captions and column breaks."""
    group = sorted(group, key=lambda t: t.stack_slot)
    if not 2 <= len(group) <= 12 or any(
            t.stack_size != len(group) or t.stack_slot != i for i, t in enumerate(group, 1)):
        return {}

    def diagram(b: Block) -> bool:
        return (260 <= b.height <= 740 and 500 <= b.width <= 900
                and .009 <= b.ink/(b.width*b.height) <= .06 and b.occupied >= .75*b.height)

    def caption(b: Block) -> bool:
        return 22 <= b.height <= 70 and 450 <= b.width <= 850 and b.ink >= .08*b.width*b.height

    def column(b: Block) -> int:
        return 2*b.page + int(b.x >= 1280)

    last = next((i for i in reversed(range(len(bands))) if diagram(bands[i])), -1)
    if last < 0:
        return {}
    stop = last+1
    if stop < len(bands) and caption(bands[stop]) and bands[stop].height >= 50:
        stop += 1
    tail = sum(b.ink for b in bands[stop:])
    if not group[-1].following*72 <= tail <= group[-1].following*110+450:
        return {}
    start = last
    while start:
        b = bands[start-1]
        if not (diagram(b) or caption(b) or b.continued or
                (14 <= b.height <= 28 and 25 <= b.width <= 65 and
                 abs(b.x+b.width//2-(775 if b.x < 1280 else 1755)) <= 25)):
            break
        start -= 1
    if not start or bands[start].continued or not diagram(bands[start]):
        return {}
    before = bands[start-1]
    if (column(before) != column(bands[start]) or before.width < 300
            or before.ink < .075*before.width*before.height or before.height > 200):
        return {}
    rows: list[list[Block]] = []
    cue = None
    for i in range(start, stop):
        b = bands[i]
        prev = bands[i-1]
        if column(b) != column(prev):
            balanced = b.continued and column(prev)%2 == 0 and prev.y+prev.height >= 1500
            if (column(b) != column(prev)+1 or (prev.y+prev.height < 2650 and not balanced)
                    or not (b.continued or (diagram(b) and b.y <= 480 and caption(prev)))):
                return {}
        elif b.continued:
            return {}
        if b.continued:
            cue = b
        elif diagram(b):
            rows.append([cue, b] if cue else [b])
            cue = None
        elif cue or not rows:
            return {}
        else:
            rows[-1].append(b)
    if cue or not 2*len(group) <= len(rows) <= 8*len(group):
        return {}
    # Captioned lists must carry a caption on every diagram. Keep a short
    # conjunction with its preceding diagram, outside the size comparison.
    sizes = []
    captions = 0
    for row in rows:
        parts = [b for b in row if not b.continued and b.width >= 450]
        captions += int(len(parts) > 1)
        sizes.append((max(b.width for b in parts), sum(b.height for b in parts)))
    if captions not in (0, len(rows)):
        return {}
    ends = stack_partition(group, sizes)
    result = {}
    first = 0
    for t, end in zip(group, ends):
        pieces = [b for row in rows[first:end] for b in row]
        boxes = []
        for _, items in groupby(pieces, column):
            chunk = list(items)
            left = min(b.x for b in chunk)
            right = max(b.x+b.width for b in chunk)
            bottom = chunk[-1].y+chunk[-1].height
            if bottom >= 3160:
                return {}
            boxes.append(Block(chunk[0].page, left, chunk[0].y, right-left,
                               bottom-chunk[0].y, 0, 0).region())
        if len(boxes) > 3 or boxes[-1][0]-boxes[0][0] > 1:
            return {}
        result[t.token] = tuple(boxes)
        first = end
    return result


def group_rows(band: np.ndarray, continued: bool) -> int:
    """Count similar isolated diagrams within one grant column, excluding label rows."""
    rows = np.flatnonzero(band.any(axis=1))
    runs = np.split(rows, np.flatnonzero(np.diff(rows) > 5)+1)
    if continued:
        # Retain the printed continuation and centered conjunction in the crop.
        if len(runs) != 3 or not 14 <= len(runs[-1]) <= 28:
            return 0
        xs = np.flatnonzero(band[runs[-1]].any(axis=0))
        if not (25 <= len(xs) <= 65 and abs(int(xs[0]+xs[-1])-930) <= 35):
            return 0
        runs = runs[1:-1]
    if not 1 <= len(runs) <= 5:
        return 0
    for run in runs:
        ink = band[run]
        xs = np.flatnonzero(ink.any(axis=0))
        if not (300 <= len(run) <= 480 and 12 <= xs[0] and xs[-1] < 918
                and len(xs) >= 730 and .012 <= ink.mean() <= .045):
            return 0
    return len(runs)


def grouped_locations(pair: list[Target], printed: list[Block]) -> dict[str, Regions]:
    """Match both source images to a terminal grant list or neither."""
    if len(pair) != 2 or len(printed) < 4:
        return {}
    first, last = sorted(pair, key=lambda t: t.group_slot)
    if (first.group_slot, last.group_slot) != (1, 2):
        return {}
    stack, continued, final, prose = printed[-4:]
    if not (stack.group_rows >= 2 and not stack.continued and stack.x >= 1290
            and 2900 <= stack.y+stack.height <= 3150
            and continued.page == stack.page+1 == final.page == prose.page
            and continued.continued and continued.y == 360
            and continued.group_rows == final.group_rows == 1 and not final.continued
            and max(continued.x, final.x, prose.x) < 1280
            and 36 <= final.y-continued.y-continued.height <= 100
            and last.following * 72 <= prose.ink <= last.following * 110+450
            and prose.ink > .065 * prose.width * prose.height):
        return {}
    # Require distinct width assignments and comparable print compaction.
    left = min(continued.x, final.x)
    width = max(continued.x+continued.width, final.x+final.width)-left
    ratio = stack.height / first.height
    end_ratio = (final.y+final.height-continued.y-27) / last.height
    if not (abs(first.width-stack.width) <= 4 and abs(last.width-width) <= 4
            and abs(first.width-width) > 4 and abs(last.width-stack.width) > 4
            and .70 <= ratio <= 1 and .70 <= end_ratio <= 1 and abs(ratio-end_ratio) <= .12):
        return {}
    # Keep all original spacing and the conjunction, never synthesize a separator.
    _, x, y, right, _ = continued.region()
    page, x2, _, right2, bottom = final.region()
    return {first.token: (stack.region(),),
            last.token: ((page, min(x, x2), y, max(right, right2), bottom),)}


def paired_rows(band: np.ndarray, left: int, right: int) -> tuple[tuple[int, int, int], ...]:
    """Measure two sparse, right-aligned drawings within a single print block."""
    rows = np.flatnonzero(band.any(axis=1))
    breaks = np.flatnonzero(np.diff(rows) > 10)
    if len(breaks) != 1:
        return ()
    parts = []
    for run in np.split(rows, breaks+1):
        ink = band[run]
        xs = np.flatnonzero(ink.any(axis=0))
        width = int(xs[-1]-xs[0])+1
        height = int(run[-1]-run[0])+1
        count = int(ink.sum())
        if (not 180 <= height <= 600 or len(run) < .9*height or width < 400
                or not .009 <= count/(width*height) <= .055
                or abs(left+int(xs[-1])+1-right) > 3):
            return ()
        parts.append((width, height, count))
    return tuple(parts)


def spaced_locations(suffix: list[Target], printed: list[Block]) -> dict[str, Regions]:
    """Anchor compressed two-row illustrations to an exact diagram and surrounding prose."""
    if len(suffix) < 3:
        return {}
    final, middle, anchor = suffix[:3]
    if (not all(t.suffix and t.standalone for t in suffix[:3])
            or anchor.neighbor != middle.token or middle.neighbor != final.token
            or min(abs(a.width-b.width) for a, b in
                   ((anchor, middle), (anchor, final), (middle, final))) < 20):
        return {}
    diagrams = [i for i, b in enumerate(printed)
                if b.height >= 96 and b.ink < .065*b.width*b.height]
    if len(diagrams) < 3:
        return {}
    positions = diagrams[-3:][::-1]
    last = printed[positions[0]]
    boundary = len(printed)
    result = {}
    for t, index in zip(suffix[:3], positions):
        b = printed[index]
        ink = sum(x.ink for x in printed[index+1:boundary])
        boundary = index
        if (b.page != last.page or (b.x < 1280) != (last.x < 1280)
                or b.continued or b.y+b.height >= 3160
                or abs(b.x+b.width-last.x-last.width) > 3
                or abs(b.width-t.width) > 4
                or not t.following*76 <= ink <= t.following*106):
            return {}
        if t is anchor:
            if (abs(b.height-t.height) > 10 or b.occupied < .8*b.height
                    or b.ink < .009*b.width*b.height):
                return {}
        elif (len(b.paired) != 2 or not .78*t.height <= b.height <= .95*t.height
              or min(w for w, _, _ in b.paired) < .9*t.width):
            return {}
        result[t.token] = (b.region(),)

    # A repeated source size can corroborate an expanded pair in the
    # preceding column. Compare both components independently, in order.
    if len(suffix) < 4 or len(diagrams) < 5 or last.x < 1280:
        return result
    earlier = suffix[3]
    i, j = diagrams[-5:-3]
    a, b = printed[i], printed[j]
    if (not earlier.standalone or earlier.neighbor != anchor.token
            or (earlier.width, earlier.height) != (final.width, final.height)
            or j != i+1 or a.page != last.page or b.page != last.page
            or max(a.x, b.x) >= 1280 or a.continued or b.continued
            or abs(a.x+a.width-b.x-b.width) > 3
            or not earlier.height <= b.y+b.height-a.y <= earlier.height*1.4
            or not earlier.following*76 <= sum(x.ink for x in printed[j+1:boundary]) <= earlier.following*106):
        return result
    for part, (width, height, count) in zip((a, b), last.paired):
        if (abs(part.width-width) > 4 or abs(part.height-height) > 5
                or abs(part.ink-count) > .04*count or part.occupied < .9*part.height):
            return result
    left = min(a.x, b.x)
    result[earlier.token] = (Block(a.page, left, a.y, max(a.x+a.width, b.x+b.width)-left,
                                   b.y+b.height-a.y, 0, 0).region(),)
    return result


def blocks(mask: np.ndarray, page: int, grant: bool, grouped: bool = False) -> list[Block]:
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
            continued = top == (360 if grant else 460) and continuation(column, top)
            count = (group_rows(band, continued) if grouped and grant
                     and bottom-top >= 300 and len(xs) >= 730 else 0)
            paired = ()
            if not grant and 370 <= bottom-top <= 1240 and xs[-1]-xs[0]+1 >= 400:
                paired = paired_rows(band, left, left+int(xs[-1])+1)
            out.append(Block(page, left+int(xs[0]), top, int(xs[-1]-xs[0])+1,
                             bottom-top, int(band.sum()), len(run),
                             continued,
                             grant and left == 1290 and top >= 2950
                             and chain_end(band[:, xs[0]:xs[-1]+1]), count, paired))
    return out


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
    if first.chain:
        # This short lead is only supported from the bottom right of a grant
        # to a near-full-width diagram under the next page's continuation mark.
        area = second.width * second.height
        if not (not left and 2950 <= first.y <= 3090 and 1300 <= first.x <= 1330
                and second.y == 360 and second.height >= 400
                and 317 <= second.x and second.x+second.width <= 1224
                and second.occupied >= .8 * second.height
                and .009 * area <= second.ink < .065 * area
                and abs(second.width-target.width) <= 10
                and .84 * target.height <= first.height+second.height-27 <= target.height+10):
            return ()
    else:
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


def earlier(wanted: list[Target], printed: list[Block],
            anchored: dict[str, Regions]) -> dict[str, Regions]:
    """Restart only on unambiguous pairs in the same source section."""
    by_token = {t.token: t for t in wanted}
    diagrams = []
    prose = [0]
    for i, block in enumerate(printed):
        sparse = block.height >= 96 and block.ink < block.width * block.height * .065
        if sparse:
            diagrams.append(i)
        prose.append(prose[-1] + (0 if sparse else block.ink))

    def agrees(t: Target, i: int) -> bool:
        b = printed[i]
        # The cumulative prose check rules out repeated examples far from the claim.
        return (not b.continued and b.y+b.height < 3160 and b.occupied >= b.height*.8
                and b.ink >= b.width*b.height*.009 and t.height <= 2100
                and abs(b.width-t.width) <= 6 and abs(b.height-t.height) <= 10
                and t.remaining*74 <= prose[-1]-prose[i+1] <= t.remaining*106+450)

    choices: dict[str, set[int]] = {}
    owners: dict[int, set[str]] = {}
    pairs = []
    for t in wanted:
        if not t.neighbor or t.neighbor not in by_token:
            continue
        other = by_token[t.neighbor]
        if abs(t.width-other.width) < 20 and abs(t.height-other.height) < 20:
            continue
        for i, j in zip(diagrams, diagrams[1:]):
            if (not agrees(t, i) or not agrees(other, j)
                    or not t.following*76 <= prose[j]-prose[i+1] <= t.following*106):
                continue
            pair = ((t.token, i), (other.token, j))
            for key, position in pair:
                choices.setdefault(key, set()).add(position)
                owners.setdefault(position, set()).add(key)
            pairs.append(pair)

    # Reject both sides of any conflict. An established suffix always takes priority.
    proposed = {}
    for pair in pairs:
        if all(len(choices[key]) == len(owners[pos]) == 1 for key, pos in pair):
            for key, pos in pair:
                proposed[key] = (printed[pos].region(),)

    def order(region: Region) -> tuple[int, bool, int]:
        return region[0], region[1] >= 210, region[2]

    sequence = {**proposed, **anchored}
    bad = {k for k in proposed if k in anchored and proposed[k] != anchored[k]}
    keys = [t.token for t in reversed(wanted) if t.token in sequence]
    for i, key in enumerate(keys):
        for later in keys[i+1:]:
            if order(sequence[key][-1]) >= order(sequence[later][0]):
                bad.update((key, later))
    return {k: proposed[k] for pair in pairs
            if all(key in proposed and key not in bad for key, _ in pair)
            for k, _ in pair if k not in anchored}


def wide_bands(mask: np.ndarray, page: int, later_ink: int) -> tuple[list[tuple[Block, int]], int]:
    """Measure intact application diagrams before the column split loses the gutter."""
    # Dense rows approximate prose. Count each column separately so two sparse
    # fragments at the same height do not become a line of text.
    text = np.zeros(len(mask), dtype=np.int64)
    for column in (mask[:, 305:1236], mask[:, 1290:2220]):
        ink = column.sum(axis=1, dtype=np.int64)
        text += np.where(ink >= 85, ink, 0)
    trailing = np.cumsum(text[::-1])[::-1] + later_ink
    rows = np.flatnonzero(mask.any(axis=1))
    rows = rows[rows >= 410]
    result = []
    label = None
    for run in np.split(rows, np.flatnonzero(np.diff(rows) > 36)+1):
        if not len(run):
            continue
        top, end = int(run[0]), int(run[-1])+1
        xs = np.flatnonzero(mask[top:end].any(axis=0))
        # A small detached formula number at the upper right belongs in the crop.
        if end-top <= 32 and xs[0] >= 2000 and xs[-1]-xs[0] <= 100:
            label = (top, end)
            continue
        if label and top-label[1] <= 65:
            top = label[0]
            xs = np.flatnonzero(mask[top:end].any(axis=0))
        label = None
        width, height = int(xs[-1]-xs[0])+1, end-top
        if not (1100 <= width <= 1900 and 180 <= height <= 950
                and 300 <= xs[0] and xs[-1] < 2220 and end < 3150
                and len(run) >= height*.8 and np.diff(xs).max() <= 48):
            continue
        band = mask[top:end]
        ink_count = int(band.sum())
        if (.009 <= ink_count/(width*height) <= .045
                and band[:, 1236:1290].any(axis=0).all()):
            block = Block(page, int(xs[0]), top, width, height, ink_count, len(run))
            result.append((block, int(trailing[end])))
    return result, int(trailing[410])


def wide_locations(targets: list[Target], bands: list[tuple[Block, int]],
                   known: dict[str, Regions], wanted: list[Target]) -> dict[str, Regions]:
    """Require independent geometry and remaining prose agreement in source order."""
    matches: dict[str, list[Block]] = {}
    for t in targets:
        matches[t.token] = [b for b, ink in bands
                            if abs(t.width-b.width) <= 6 and abs(t.height-b.height) <= 16
                            and t.remaining*65 <= ink <= t.remaining*110]
    result = {}
    by_token = {t.token: t for t in wanted}
    for t in targets:
        choices = matches[t.token]
        if len(choices) != 1:
            continue
        block = choices[0]
        if sum(block in options for options in matches.values()) != 1:
            continue
        # A wide image must not cross an established excerpt or another candidate.
        box = block.region()
        others = {key: (options[0].region(),) for key, options in matches.items()
                  if len(options) == 1 and key != t.token}
        others.update(known)
        for key, parts in others.items():
            if by_token[key].remaining > t.remaining:
                if (parts[-1][0], parts[-1][4]) >= (box[0], box[2]):
                    break
            elif (parts[0][0], parts[0][2]) <= (box[0], box[4]):
                break
        else:
            result[t.token] = (box,)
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
    pending: tuple[int, int] | None = None
    certificates = 0
    claim_end = None
    stack = [t for t in wanted if t.stack_slot]
    stack_print: list[Block] = []
    wanted = sorted(wanted, key=lambda t: t.remaining)
    wide = [t for t in wanted if t.width > 910] if not grant else []
    bands: list[tuple[Block, int]] = []
    later_ink = 0
    pair = [t for t in wanted if t.group_slot] if grant else []
    suffix = [t for t in wanted if t.suffix]
    for page in range(last, max(1, last-13-MAX_CERTIFICATE_PAGES), -1):
        try:
            raw = subprocess.run(['pdftoppm', '-mono', '-singlefile', '-scale-to', '3300',
                                  '-f', str(page), '-l', str(page), '-'],
                                 input=data, capture_output=True, check=True, timeout=6).stdout
            with Image.open(io.BytesIO(raw), formats=['PPM']) as image:
                if image.size not in ((2550, 3300), (2560, 3300)) or image.mode != '1':
                    break
                mask = ~np.asarray(image)
                if claim_end is None:
                    if image.width != 2560 or not terminal(mask):
                        if (not grant or last-page >= MAX_CERTIFICATE_PAGES
                                or not re.fullmatch(r'US[0-9]+B[12]', edition)):
                            return {}, None
                        position = certificate_position(certificate_header(image), edition)
                        if not position:
                            return {}, None
                        index, total = position
                        if position != (pending or (total, total)):
                            return {}, None
                        pending = (index-1, total) if index > 1 else None
                        certificates += int(index == 1)
                        if certificates > 4:
                            return {}, None
                        certificate = page
                        continue
                    if pending:
                        return {}, None
                    claim_end = page
                if image.width != 2560:
                    break
                if stack:
                    stack_print = stack_bands(mask, page, grant) + stack_print
                if wide:
                    candidates, later_ink = wide_bands(mask, page, later_ink)
                    bands.extend(candidates)
                found = blocks(mask, page, grant, bool(pair)) + found
        except (OSError, ValueError, subprocess.SubprocessError):
            # A failed earlier page cannot invalidate a contiguous matched suffix.
            return (locate(suffix, found), certificate) if found else ({}, None)
        hits = locate(suffix, found)
        if len(hits) == len(wanted):
            return hits, certificate
        if claim_end-page >= 12:
            break
    if not found:
        return {}, None
    hits = locate(suffix, found)
    if pair:
        hits.update(grouped_locations(pair, found))
    if stack:
        hits.update(stack_locations(stack, stack_print))
    hits.update(earlier(wanted, found, hits))
    if wide:
        hits.update(wide_locations(wide, bands, hits, wanted))
    if not hits and not grant:
        hits = spaced_locations(suffix, found)
    return hits, certificate


def detect(data: bytes, wanted: list[Target], grant: bool, edition: str = '') -> dict[str, Region]:
    """The original offline interface cannot skip pages without an edition."""
    # Legacy callers expect a single box. Never pass them a partial structure.
    return {key: parts[0] for key, parts in scan(data, wanted, grant, edition)[0].items()
            if len(parts) == 1}
