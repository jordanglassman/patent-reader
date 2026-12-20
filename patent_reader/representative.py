"""Locate the cover illustration in the original drawings without OCR."""
from contextlib import closing
from io import BytesIO
import json
import sqlite3
from threading import Lock

import numpy as np
from PIL import Image
from scipy.fft import irfft2, rfft2
from scipy.ndimage import gaussian_filter

from .resources import jobs
from .cache import Cache, saved_analysis
from .pdf_pages import render_page

VERSION = 'cover-art-2'
HEIGHT, WIDTH = 128, 96
_worker = Lock()


def cover_art(image: Image.Image) -> Image.Image | None:
    """Look below a horizontal whitespace band separating the front matter."""
    image = image.convert('L')
    image.thumbnail((680, 880))
    ink = np.asarray(image) < 160
    height, width = ink.shape
    rows = np.flatnonzero(ink.sum(axis=1) > 1)
    gaps = []
    for a, b in zip(rows, rows[1:]):
        # A short abstract can end above the usual search window. Require
        # a wide separator reaching well into the illustration area there.
        short = .30*height < a <= .37*height and b > .45*height and b-a > .10*height
        if b < .80*height and (short or (.37*height < a < .75*height and b-a > 5)):
            gaps.append((b-a, b))
    if not gaps:
        return None
    _, top = max(gaps)
    ys, xs = np.nonzero(ink[top:])
    if np.ptp(xs) < .15*width or np.ptp(ys) < .1*height:
        return None
    return image.crop((xs.min(), top, xs.max()+1, top+ys.max()+1))


def _ink(image: Image.Image) -> np.ndarray:
    return gaussian_filter((255-np.asarray(image, dtype='f'))/255, .78)


def templates(art: Image.Image) -> list[tuple[int, int, np.ndarray]]:
    """Prepare upright and sideways templates once, keeping artwork proportions."""
    result = []
    for angle in (0, 90, 270):
        view = art.rotate(angle, expand=True)
        for w in range(28, 90, 2):
            h = round(w*view.height/view.width)
            if not 21 <= h <= 111:
                continue
            patch = _ink(view.resize((w, h)))
            patch -= patch.mean()
            norm = np.linalg.norm(patch)
            if norm > 0:
                result.append((h, w, rfft2(patch/norm, (HEIGHT, WIDTH)).conj()))
    return result


def _integral(a: np.ndarray) -> np.ndarray:
    return np.pad(a.astype(float).cumsum(0).cumsum(1), ((1, 0), (1, 0)))


def match_sheet(image: Image.Image, patterns: list[tuple[int, int, np.ndarray]]) -> tuple[float, list]:
    """Peak normalized cross-correlation, excluding the sheet header."""
    ink = _ink(image.convert('L').resize((WIDTH, HEIGHT)))
    spectrum = rfft2(ink)
    sums, squares = _integral(ink), _integral(ink*ink)
    best, box = 0., []
    for h, w, pattern in patterns:
        def area(z: np.ndarray) -> np.ndarray:
            return z[h:, w:] - z[:-h, w:] - z[h:, :-w] + z[:-h, :-w]
        variance = area(squares) - area(sums)**2/(h*w)
        correlation = irfft2(spectrum*pattern)[:HEIGHT-h+1, :WIDTH-w+1]
        scores = correlation/np.sqrt(np.maximum(variance, .001))
        scores[:13] = 0
        y, x = np.unravel_index(scores.argmax(), scores.shape)
        if scores[y, x] > best:
            best = float(scores[y, x])
            box = [int(x)/WIDTH, int(y)/HEIGHT, w/WIDTH, h/HEIGHT]
    return best, box


def locate(cache: Cache, record: dict) -> dict | None:
    pdf = cache.read(record['pdf']['sha256'])
    if not pdf:
        raise ValueError('Missing PDF')
    with Image.open(BytesIO(render_page(pdf, 1))) as page:
        art = cover_art(page)
    if art is None:
        return None
    patterns = templates(art)
    best, runner_up, match = 0., 0., None
    for sheet in record['drawings']['sheets']:
        data = cache.read(sheet['sha256'])
        if not data:
            raise ValueError('Missing drawing')
        with Image.open(BytesIO(data), formats=['PNG']) as image:
            score, box = match_sheet(image, patterns)
        if score > best:
            runner_up, best = best, score
            match = dict(page=sheet['page'], box=box)
        else:
            runner_up = max(runner_up, score)
    # Similar diagrams often recur with only small changes in their labels.
    return match if best >= .87 and best-runner_up >= .10 else None


def representative(cache: Cache, record: dict) -> dict | None:
    # The immutable revision binds the cover, sheet order and every PNG digest.
    key = VERSION + ':' + record['revision']
    cached = saved_analysis(cache, 'cover_matches', key)
    if cached is not None:
        return json.loads(cached)
    with jobs.job('representative'), _worker, closing(sqlite3.connect(cache.index)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS cover_matches (key TEXT PRIMARY KEY, digest TEXT)')
        row = db.execute('SELECT digest FROM cover_matches WHERE key=?', (key,)).fetchone()
        data = cache.read(row[0]) if row else None
        if data:
            return json.loads(data)
        match = locate(cache, record)
        ref = cache.put(json.dumps(match, allow_nan=False).encode())
        db.execute('INSERT OR REPLACE INTO cover_matches VALUES (?,?)', (key, ref))
        return match
