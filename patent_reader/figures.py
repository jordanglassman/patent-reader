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


def detect(png: bytes) -> list[dict]:
    with Image.open(BytesIO(png), formats=['PNG']) as source:
        image = source.convert('L')
    image.thumbnail((1500, 1950))
    for angle in (0, 270, 90):
        view = image.rotate(angle, expand=True)
        data = BytesIO()
        view.save(data, format='PNG')
        result = subprocess.run(['tesseract', 'stdin', 'stdout', '--psm', '11', 'tsv'],
                                input=data.getvalue(), capture_output=True, check=True,
                                timeout=12, env={**os.environ, 'OMP_THREAD_LIMIT': '1'})
        hits = labels(result.stdout.decode(), view.size, angle)
        if hits:
            if len({h[0] for h in hits}) != len(hits):
                return []
            boxes = regions(image, hits)
            return [dict(label=name, box=boxes.get(name)) for name, _, _ in hits]
    return []


def sheet_figures(cache: Cache, sha: str, png: bytes) -> list[dict]:
    # Serialize expensive work across browser tabs. Failures remain retryable.
    key = VERSION + ':' + sha
    cached = saved_analysis(cache, 'figure_maps', key)
    if cached is not None:
        return json.loads(cached)
    with jobs.job('figures'), _worker, closing(sqlite3.connect(cache.index)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS figure_maps (key TEXT PRIMARY KEY, digest TEXT)')
        row = db.execute('SELECT digest FROM figure_maps WHERE key=?', (key,)).fetchone()
        saved = cache.read(row[0]) if row else None
        if saved:
            return json.loads(saved)
        figures = detect(png)
        ref = cache.put(json.dumps(figures, allow_nan=False).encode())
        db.execute('INSERT OR REPLACE INTO figure_maps VALUES (?,?)', (key, ref))
        return figures
