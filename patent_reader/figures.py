"""Optional local label recognition on verified drawing PNGs only."""
from contextlib import closing
import csv
from io import BytesIO, StringIO
import json
import os
import re
import sqlite3
import subprocess
from threading import Lock

import numpy as np
from PIL import Image

from .resources import jobs
from .cache import Cache, saved_analysis

VERSION = 'drawing-labels-1'
_worker = Lock()
# Label and its center in the original, unrotated sheet.
Hit = tuple[str, float, float]


def labels(tsv: str, size: tuple[int, int], angle: int) -> list[Hit]:
    groups: dict[tuple[str, ...], list[dict]] = {}
    for row in csv.DictReader(StringIO(tsv), delimiter='\t', quoting=csv.QUOTE_NONE):
        if row.get('level') == '5' and row.get('text'):
            key = tuple(row[k] for k in ('block_num', 'par_num', 'line_num'))
            groups.setdefault(key, []).append(row)
    hits = []
    for words in groups.values():
        match = re.fullmatch(r'FIG(?:URE)?\.?\s*([0-9]{1,3}[A-Z]?)',
                             ' '.join(w['text'] for w in words).upper())
        if not match or not all(float(w['conf']) >= 85 for w in words):
            continue
        x, y = [(min(int(w[k]) for w in words) + max(int(w[k]) + int(w[d]) for w in words))
                / (2 * extent) for k, d, extent in [('left', 'width', size[0]), ('top', 'height', size[1])]]
        if angle == 90:
            x, y = 1-y, x
        elif angle == 270:
            x, y = y, 1-x
        if 0 < x < 1 and 0 < y < 1:
            hits.append((match[1], x, y))
    return hits


def regions(image: Image.Image, hits: list[Hit]) -> dict[str, list[float]]:
    """Separate shared figures only at full whitespace gutters between labels."""
    if len(hits) < 2:
        return {}
    ink = np.asarray(image) < 155
    height, width = ink.shape
    # Exclude a short isolated publication header above all labels.
    rows = np.flatnonzero(ink.any(axis=1))
    for a, b in zip(rows, rows[1:]):
        if a > .11 * height:
            break
        if b-a > .025 * height and a < min(y for _, _, y in hits)*height:
            ink[:a+1] = False
            break
    boxes = {}
    for axis, extent in [(0, height), (1, width)]:
        ordered = sorted(hits, key=lambda h: h[2-axis])
        centers = [h[2-axis]*extent for h in ordered]
        occupied = np.flatnonzero(ink.any(axis=1-axis))
        gaps = [(b-a, (a+b)//2) for a, b in zip(occupied, occupied[1:]) if b-a > .015*extent]
        cuts = [0]
        for low, high in zip(centers, centers[1:]):
            options = sorted(((gap, mid) for gap, mid in gaps if low < mid < high), reverse=True)
            if not options or (len(options) > 1 and options[1][0] > .8*options[0][0]):
                break
            cuts.append(options[0][1])
        if len(cuts) != len(hits):
            continue
        if boxes:  # Two plausible partitions.
            return {}
        for (label, x, y), start, end in zip(ordered, cuts, cuts[1:] + [extent]):
            ys, xs = np.nonzero(ink[start:end] if axis == 0 else ink[:, start:end])
            if len(xs) < width*height*.001:
                return {}
            if axis == 0:
                ys += start
            else:
                xs += start
            left, top = xs.min()/width, ys.min()/height
            right, bottom = (xs.max()+1)/width, (ys.max()+1)/height
            if (right-left < .12 or bottom-top < .1 or
                    not (left <= x <= right and top <= y <= bottom)):
                return {}
            left, top = max(0., left-.02), max(0., top-.02)
            boxes[label] = [left, top, min(1., right+.02)-left, min(1., bottom+.02)-top]
    return boxes


def recognize(view: Image.Image) -> str:
    data = BytesIO()
    view.save(data, format='PNG')
    result = subprocess.run(['tesseract', 'stdin', 'stdout', '--psm', '11', 'tsv'],
                            input=data.getvalue(), capture_output=True, check=True,
                            timeout=12, env={**os.environ, 'OMP_THREAD_LIMIT': '1'})
    return result.stdout.decode()


def detect(png: bytes) -> list[dict]:
    with Image.open(BytesIO(png), formats=['PNG']) as source:
        image = source.convert('L')
    image.thumbnail((1500, 1950))
    for angle in (0, 270, 90):
        view = image.rotate(angle, expand=True)
        hits = labels(recognize(view), view.size, angle)
        if hits:
            if len({h[0] for h in hits}) != len(hits):
                return []
            boxes = regions(image, hits)
            return [dict(label=name, box=boxes.get(name)) for name, _, _ in hits]
    return []


def sheet_figures(cache: Cache, sha: str, png: bytes, *, numerals: bool = False) -> list[dict]:
    # Serialize expensive work across browser tabs. Failures remain retryable.
    key = ('drawing-numerals-2' if numerals else VERSION) + ':' + sha
    cached = saved_analysis(cache, 'figure_maps', key)
    if cached is not None:
        return json.loads(cached)
    with jobs.job('figures'), _worker, closing(sqlite3.connect(cache.index)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS figure_maps (key TEXT PRIMARY KEY, digest TEXT)')
        row = db.execute('SELECT digest FROM figure_maps WHERE key=?', (key,)).fetchone()
        saved = cache.read(row[0]) if row else None
        if saved:
            return json.loads(saved)
        figures = detect_numerals(png) if numerals else detect(png)
        ref = cache.put(json.dumps(figures, allow_nan=False).encode())
        db.execute('INSERT OR REPLACE INTO figure_maps VALUES (?,?)', (key, ref))
        return figures


def _candidates(tsv: str, size: tuple[int, int], angle: int) -> list[tuple[float, dict]]:
    """Map individual printed tokens back to the original sheet, excluding captions."""
    lines: dict[tuple[str, ...], list[dict]] = {}
    for word in csv.DictReader(StringIO(tsv), delimiter='\t', quoting=csv.QUOTE_NONE):
        if word.get('level') == '5' and word.get('text'):
            lines.setdefault(tuple(word[k] for k in ('block_num', 'par_num', 'line_num')), []).append(word)
    hits = []
    for words in lines.values():
        if any(re.match(r'^(?:FIG|SHEET|PATENT|US\b)', w['text'], re.I) for w in words):
            continue
        for word in words:
            token = word['text']
            if not re.fullmatch(r'[0-9]{1,5}[a-zA-Z]?', token) or not 50 <= float(word['conf']) <= 100:
                continue
            x, w = (int(word[k]) / size[0] for k in ('left', 'width'))
            y, h = (int(word[k]) / size[1] for k in ('top', 'height'))
            if angle == 90:
                x, y, w, h = 1-y-h, x, h, w
            elif angle == 270:
                x, y, w, h = y, 1-x-w, h, w
            if 0 <= x < x+w <= 1 and .09 <= y < y+h <= 1:
                hits.append((float(word['conf']), dict(label=token, box=[x, y, w, h])))
    return hits


def numeral_boxes(tsv: str, size: tuple[int, int], angle: int) -> list[dict]:
    return [hit for score, hit in _candidates(tsv, size, angle) if score >= 85]


def _overlap(a: list[float], b: list[float]) -> float:
    x, y, w, h = a
    i, j, u, v = b
    width = max(0., min(x+w, i+u) - max(x, i))
    height = max(0., min(y+h, j+v) - max(y, j))
    return width * height / min(w*h, u*v)


def combine_numerals(first: list[tuple[float, dict]], second: list[tuple[float, dict]]) -> list[dict]:
    """Keep distinct locations. A marginal score needs independent scale agreement."""
    hits = []
    for score, hit in first:
        nearby = [(c, other) for c, other in second if _overlap(hit['box'], other['box']) >= .5]
        if not nearby:
            if score >= 85:
                hits.append(hit)
            continue
        if len(nearby) != 1:
            continue
        confidence, other = nearby[0]
        if other['label'] != hit['label'] or max(score, confidence) < 80:
            continue
        if sum(_overlap(other['box'], a['box']) >= .5 for _, a in first) == 1:
            hits.append(hit if score >= confidence else other)
    for score, hit in second:
        if score >= 85 and not any(_overlap(hit['box'], a['box']) >= .5 for _, a in first):
            hits.append(hit)
    return hits


def detect_numerals(png: bytes) -> list[dict]:
    with Image.open(BytesIO(png), formats=['PNG']) as source:
        image = source.convert('L')
    smaller = image.copy()
    smaller.thumbnail((1350, 1755))
    image.thumbnail((2000, 2600))
    for angle in (0, 270, 90):
        view = image.rotate(angle, expand=True)
        primary = _candidates(recognize(view), view.size, angle)
        secondary = []
        if smaller.size != image.size:
            small = smaller.rotate(angle, expand=True)
            secondary = _candidates(recognize(small), small.size, angle)
        hits = combine_numerals(primary, secondary)
        if hits:
            return hits
    return []
