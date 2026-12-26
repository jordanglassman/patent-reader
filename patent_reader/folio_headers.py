"""Identify printed column pairs in full-page US grant scans.

Only two small header windows are compared to digit shapes. Never interpret
body ink as document text. Page indexes can disqualify a reading, not supply it.
"""
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .folio_fonts import HEADER_FONT
from .scan_geometry import scan_crop

SIZE = (2560, 3300)
LEGACY_SIZE = (2320, 3408)
# Native page dimensions -> measured horizontal shift of both columns.
# The two layouts share vertical positions, pitch and glyph scale.
COLUMN_SHIFT = {SIZE: 0, LEGACY_SIZE: -77}


@dataclass(frozen=True)
class Sheet:
    page: int
    left: int
    path: Path
    size: tuple[int, int] = SIZE
    centers: tuple[int, int, int, int] | None = None
    crop: int | None = None


def _mask(image: Image.Image) -> np.ndarray:
    digit = image.crop(image.getbbox()).convert('L').resize((22, 34))
    return np.asarray(digit, dtype=float) / 255


@lru_cache(maxsize=1)
def _templates() -> np.ndarray:
    font = ImageFont.truetype(str(HEADER_FONT), 50)
    masks = []
    # Include capital I as a negative control for a one-shaped header.
    for n in '0123456789I':
        image = Image.new('1', (50, 65))
        ImageDraw.Draw(image).text((0, 0), n, font=font, fill=1)
        masks.append(_mask(image))
    return np.stack(masks)


def digit(mask: np.ndarray) -> int | None:
    """Reject uncertain digits, including ones resembling a capital I."""
    if HEADER_FONT.name == 'LiberationSerif-Bold.ttf':
        # Compare stroke placement rather than exact serif edges.
        from scipy.ndimage import gaussian_filter
        delta = _scan_templates()[:, 0] - gaussian_filter(mask, 1.3)
        errors = (delta ** 2).mean(axis=(1, 2))
        maximum, margin = .12, .035
    else:
        errors = np.abs(_templates()-mask).mean(axis=(1, 2))
        maximum, margin = .18, .08
    best, second = np.argsort(errors[:10])[:2]
    if errors[best] > maximum or errors[second]-errors[best] < margin or errors[10]-errors[best] <= .02:
        return None
    return int(best)


def _number(image: Image.Image, center: int) -> int | None:
    ink = ~np.asarray(image.crop((center-86, 282, center+86, 343)))
    xs = np.flatnonzero(ink.any(axis=0))
    if not 15 <= len(xs) <= 100 or abs((xs[0]+xs[-1])/2 - 86) > 6:
        return None
    groups = np.split(xs, np.flatnonzero(np.diff(xs) > 1)+1)
    if len(groups) > 4:
        return None
    value = 0
    for i, cols in enumerate(groups):
        ys = np.flatnonzero(ink[:, cols].any(axis=1))
        if not (16 <= len(cols) <= 24 and 32 <= len(ys) <= 37 and 46 <= ys[-1] <= 50):
            return None
        # Adjacent ones can be kerned more tightly than other digits.
        if i and not 22 <= cols[0]-groups[i-1][0] <= 28:
            return None
        mask = _mask(Image.fromarray(ink[:, cols]))
        best = digit(mask)
        if best is None or (not i and best == 0):
            return None
        value = value*10 + int(best)
    return value


def header(image: Image.Image) -> int | None:
    if image.mode != '1' or image.size not in COLUMN_SHIFT:
        return None
    shift = COLUMN_SHIFT[image.size]
    left = _number(image, 775 + shift)
    if left and left % 2 and _number(image, 1748 + shift) == left+1:
        return left
    return None


@lru_cache(maxsize=1)
def _scan_templates() -> np.ndarray:
    from scipy.ndimage import gaussian_filter, maximum_filter
    return np.array([[gaussian_filter(variant, 1.3) for variant in (t, maximum_filter(t, 2))]
                     for t in _templates()])


def _paper_digit(ink: np.ndarray) -> int | None:
    from scipy.ndimage import gaussian_filter

    if not 14 <= ink.shape[1] <= 29 or not 30 <= ink.shape[0] <= 40:
        return None
    mask = gaussian_filter(_mask(Image.fromarray(ink)), 1.3)
    delta = _scan_templates() - mask
    if HEADER_FONT.name == 'LiberationSerif-Bold.ttf':
        errors = (delta ** 2).mean(axis=(2, 3)).min(axis=1)
        maximum, margin = .12, .018
    else:
        errors = np.abs(delta).mean(axis=(2, 3)).min(axis=1)
        maximum, margin = .22, .025
    best, second = np.argsort(errors)[:2]
    if best == 10 or errors[best] > maximum or errors[second]-errors[best] < margin:
        return None
    return int(best)


def _paper_number(window: np.ndarray) -> tuple[int, int, int] | None:
    """Read one isolated one- or two-digit group, including touching numerals."""
    from scipy.ndimage import find_objects, label

    components, _ = label(window, np.ones((3, 3)))
    boxes = [(x, y, i) for i, (y, x) in enumerate(find_objects(components), 1)
             if 30 <= y.stop-y.start <= 40 and 14 <= x.stop-x.start <= 53]
    if len(boxes) not in (1, 2):
        return None
    boxes.sort(key=lambda box: box[0].start)
    left, right = boxes[0][0].start, boxes[-1][0].stop
    top = min(y.start for _, y, _ in boxes)
    bottom = max(y.stop for _, y, _ in boxes)
    if left == 0 or right == window.shape[1] or top == 0 or bottom == window.shape[0]:
        return None
    # A damaged neighbour must not turn a pair into a single digit.
    pixels = [components[y, x] == i for x, y, i in boxes]
    if window[top:bottom, max(0,left-34):right+34].sum() > sum(p.sum() for p in pixels)+35:
        return None
    if len(boxes) == 2:
        (x, y, _), (u, v, _) = boxes
        if not 20 <= (u.start+u.stop-x.start-x.stop)/2 <= 29 or abs(y.start-v.start) > 3:
            return None
    elif 40 <= right-left <= 53:
        # A short ink bridge can join two glyphs on a photocopy.
        ink = pixels[0]
        mid = ink.shape[1]//2
        cut = mid-2 + int(ink[:,mid-2:mid+3].sum(axis=0).argmin())
        if ink[:,cut].sum() > 7:
            return None
        pixels = [ink[:,:cut], ink[:,cut:]]
    digits = [_paper_digit(p) for p in pixels]
    if None in digits or digits[0] == 0:
        return None
    value = int(''.join(map(str, digits)))
    return value, (left+right)//2, (top+bottom)//2


def shifted_pair(image: Image.Image) -> tuple[int, tuple[int, int, int, int]] | None:
    """Read both headings independently on translated, slightly tilted paper scans."""
    if image.mode != '1' or image.size != LEGACY_SIZE:
        return None
    pair = []
    for center in (690, 1640):
        window = ~np.asarray(image.crop((center-110, 140, center+110, 370)))
        result = _paper_number(window)
        if not result:
            return None
        number, x, y = result
        pair.append((number, center-110+x, 140+y))
    (left, x, y), (right, u, v) = pair
    if left % 2 and right == left+1 and 935 <= u-x <= 985 and abs(y-v) <= 12:
        return left, (x, y, u, v)
    return None


def consistent(sheets: list[Sheet]) -> list[Sheet]:
    """Require one origin and reject duplicates, reordering and shifts.

    Missing pairs remain holes, even when the following pair is legible.
    Without 1/2 require consecutive independent pairs to establish origin.
    """
    if not sheets or len({s.size for s in sheets}) != 1:
        return []
    origins = {s.page - (s.left-1)//2 for s in sheets}
    if len(origins) != 1 or min(origins) < 1:
        return []
    pages = {s.page for s in sheets}
    if len(pages) != len(sheets):
        return []
    shifted = [s for s in sheets if s.centers]
    if shifted and len(shifted) != len(sheets):
        return []
    if (shifted or min(s.left for s in sheets) != 1) and not any(p+1 in pages for p in pages):
        return []
    return sorted(sheets, key=lambda s: s.page)


def _output(*args: str) -> str:
    result = subprocess.run(args, capture_output=True, check=True, timeout=30)
    return result.stdout.decode('utf-8', errors='replace')


def poppler_version() -> bytes:
    return subprocess.run(['pdfimages', '-v'], capture_output=True, check=True, timeout=10).stderr


def eligible_pages(info: str, inventory: str) -> set[int]:
    """Require one native-size bilevel image, no rotation, and full page boxes."""
    pages = {int(p) for p in re.findall(r'Page\s+(\d+) rot:\s+0\s*$', info, re.M)}
    dimensions = {}
    for width, height in COLUMN_SHIFT:
        matching = pages.copy()
        for kind in ('MediaBox', 'CropBox'):
            pattern = rf'Page\s+(\d+) {kind}:\s+0\.00\s+0\.00\s+{width}\.00\s+{height}\.00\s*$'
            matching &= {int(p) for p in re.findall(pattern, info, re.M)}
        for page in matching:
            dimensions[page] = [str(width), str(height)]
    images: dict[int, list[list[str]]] = defaultdict(list)
    for line in inventory.splitlines():
        fields = line.split()
        if fields and fields[0].isdigit():
            images[int(fields[0])].append(fields)
    return {p for p in dimensions if len(images[p]) == 1
            and images[p][0][2:8] == ['image', *dimensions[p], 'gray', '1', '1']
            and images[p][0][12:14] == ['72', '72']}


def discover(pdf: Path) -> tuple[list[Sheet], list[int]]:
    """Inspect a verified PDF in its own temporary working directory."""
    info = _output('pdfinfo', '-box', '-f', '1', '-l', '999999', str(pdf))
    inventory = _output('pdfimages', '-list', str(pdf))
    total = re.search(r'^Pages:\s+(\d+)', info, re.M)
    if not total:
        return [], []
    count = int(total[1])
    crop = scan_crop(info, inventory, SIZE)
    pages = eligible_pages(info, inventory) if crop is None else set(range(1, count+1))
    if not pages or max(pages) > count:
        return [], []
    sheets = []
    # Extract only eligible runs. Poppler includes the PDF page number in
    # each name, so skipped pages and extra images cannot shift later headers.
    pending = sorted(pages, reverse=True)
    while pending:
        start = end = pending.pop()
        while pending and pending[-1] == end+1 and end-start < 31:
            end = pending.pop()
        prefix = pdf.parent / f'batch{start}'
        subprocess.run(['pdfimages', '-p', '-f', str(start), '-l', str(end),
                        str(pdf), str(prefix)], check=True, timeout=90, capture_output=True)
        for path in sorted(pdf.parent.glob(prefix.name+'-*.pbm')):
            page = int(path.stem.split('-')[1])
            if not start <= page <= end:
                continue
            with Image.open(path) as image:
                size = image.size
                left = header(image)
                centers = None
                if not left and size == LEGACY_SIZE:
                    shifted = shifted_pair(image)
                    if shifted:
                        left, centers = shifted
            if left:
                sheets.append(Sheet(page, left, path, size, centers, crop))
            else:
                path.unlink()
    accepted = consistent(sheets)
    if not accepted:
        return [], []
    origin = accepted[0].page - (accepted[0].left-1)//2
    unknown = sorted(set(range(origin, count+1)) - {s.page for s in accepted})
    return accepted, unknown
