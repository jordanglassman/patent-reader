"""WO sheet fractions in isolated page margins. No document text recognition."""
from collections.abc import Iterator
from dataclasses import dataclass
from io import BytesIO
import re
import subprocess
from threading import BoundedSemaphore

import numpy as np
from PIL import Image

VERSION = 'wo-margins-2'
MAX_SHEETS = 64
_slots = BoundedSemaphore(2)


@dataclass(frozen=True)
class Mark:
    page: int
    y: int
    number: int
    total: int


Label = tuple[int, int, Image.Image]


def candidates(pdf: bytes, first: int, last: int, scale: int = 1) -> Iterator[Label]:
    raw = subprocess.run(['pdftoppm', '-gray', '-scale-to', str(1500*scale), '-f', str(first),
                          '-l', str(last), '-'], input=pdf, capture_output=True, check=True, timeout=15)
    stream = BytesIO(raw.stdout)
    for page in range(first, last+1):
        if stream.readline() != b'P5\n':
            raise ValueError('Missing page')
        w, h = map(int, stream.readline().split())
        if stream.readline() != b'255\n' or not (900*scale <= w <= 1200*scale and h == 1500*scale):
            raise ValueError('Unsupported WO layout')
        data = np.frombuffer(stream.read(w*h), dtype=np.uint8).reshape(h,w)
        for start, end in ((12, 235), (1280, 1460)):
            band = data[start*scale:end*scale, w//2-145*scale:w//2+145*scale]
            ink = band < 155
            rows = np.flatnonzero(ink.any(axis=1))
            for line in np.split(rows, np.where(np.diff(rows)>2)[0]+1):
                if not len(line) or not 9*scale <= line[-1]-line[0]+1 <= 34*scale:
                    continue
                a, b = int(line[0]), int(line[-1])+1
                cols = np.flatnonzero(ink[a:b].any(axis=0))
                x, z = int(cols[0]), int(cols[-1])+1
                if 18*scale <= z-x <= min(112*scale, 5*(b-a)) and abs(x+z-290*scale) <= 140*scale:
                    yield page, start+(a+b)//(2*scale), Image.fromarray(band[a:b, x:z])


def recognize(labels: list[Label], width: int = 36) -> list[Mark]:
    if not labels:
        return []
    # Keep label rows separate. TSV positions preserve the mapping even on skipped rows.
    image = Image.new('L', (340, 80*len(labels)), 255)
    for i, (_, _, crop) in enumerate(labels):
        tile = crop.resize((round(crop.width*width/crop.height), 36))
        image.paste(tile, ((340-tile.width)//2, 80*i+22))
    buf = BytesIO()
    image.save(buf, format='PNG')
    output = subprocess.run(['tesseract', 'stdin', 'stdout', '--psm', '6', '-c',
                             'tessedit_char_whitelist=0123456789/-', 'tsv'],
                            input=buf.getvalue(), capture_output=True, check=True, timeout=10)
    readings = ['']*len(labels)
    for line in output.stdout.decode().splitlines()[1:]:
        fields = line.split('\t')
        if len(fields) == 12 and fields[0] == '5':
            row = int(fields[7])//80
            if row >= len(labels) or (int(fields[7])+int(fields[9])-1)//80 != row:
                raise ValueError('Ambiguous sheet label')
            readings[row] += fields[11]
    marks = []
    for (page, y, _), text in zip(labels, readings):
        match = re.fullmatch(r'-?([1-9][0-9]?)/([1-9][0-9]?)-?',text)
        if match:
            marks.append(Mark(page,y,int(match[1]), int(match[2])))
    return marks


def sequence(marks: set[Mark], last: int) -> list[int]:
    """Only one complete run, near the end, on the same margin across all sheets."""
    runs = set()
    for first in marks:
        if first.number != 1 or not 2 <= first.total <= MAX_SHEETS:
            continue
        end = first.page + first.total - 1
        if first.page < 3 or not 0 <= last-end <= 8:
            continue
        pages = tuple(range(first.page, end+1))
        if all(any(m.page == p and m.number == i and m.total == first.total
                   and abs(m.y-first.y) <= 34 for m in marks)
               for i, p in enumerate(pages, 1)):
            runs.add(pages)
    if len(runs) != 1:
        return []
    pages = runs.pop()
    if any(m.page not in pages for m in marks):
        return []
    return list(pages)


def retry_labels(pdf: bytes, marks: set[Mark], last: int) -> list[int]:
    # Rescan only a small number of gaps. Never interpolate missing numbers.
    for first in sorted(marks, key=lambda m: (m.page, m.y, m.total)):
        if (first.number != 1 or not 3 <= first.total <= MAX_SHEETS
                or not 0 <= last-first.page-first.total+1 <= 8):
            continue
        seen = {m.page for m in marks if m.total == first.total and abs(m.y-first.y) <= 34
                and m.page == first.page + m.number - 1 and m.number <= first.total}
        gaps = sorted(set(range(first.page, first.page+first.total)) - seen)
        if not 1 <= len(gaps) <= min(2, first.total//3):
            continue
        labels = [t for p in gaps for t in candidates(pdf, p, p, scale=2) if abs(t[1]-first.y) <= 34]
        # Narrow numerals can merge with a slash. Compare aspect ratios
        # using both grayscale and binary versions of the same margin.
        variants = []
        for page, y, crop in labels:
            for width in range(24, 53, 4):
                tile = crop.resize((round(width*crop.width/crop.height), 36))
                variants.append((page, y, tile))
        for threshold in (None, 155):
            tiles = variants if threshold is None else [
                (page, y, tile.point(lambda v: 255 if v > threshold else 0))
                for page, y, tile in variants]
            marks.update(recognize(tiles))
        return sequence(marks, last)
    return []


def detect(pdf: bytes) -> list[int]:
    with _slots:
        info = subprocess.run(['pdfinfo', '-'], input=pdf, capture_output=True, check=True, timeout=10)
        count = re.search(rb'^Pages:\s+(\d+)\s*$', info.stdout, re.M)
        if not count:
            return []
        last = int(count[1])
        labels: list[Label] = []
        marks: set[Mark] = set()
        # Look back from the search report. Extend only if numbering reaches
        # the beginning of the window. Bound both raster memory and CPU.
        stop = last
        while stop >= max(3, last-71):
            start = max(3, stop-11)
            labels[:0] = list(candidates(pdf, start, stop))
            if len(labels) > 220:
                return []
            marks.update(recognize(labels))
            if start == 3 or not any(m.page < start+3 and m.number > 1 for m in marks):
                break
            stop = start-1
        pages = sequence(marks, last)
        if pages or not labels:
            return pages
        marks.update(recognize(labels, width=28))
        for threshold in (180, 100, 220):
            pages = sequence(marks, last)
            if pages:
                return pages
            binary = [(p, y, c.point(lambda v: 255 if v > threshold else 0)) for p, y, c in labels]
            marks.update(recognize(binary))
        return sequence(marks, last) or retry_labels(pdf, marks, last)
