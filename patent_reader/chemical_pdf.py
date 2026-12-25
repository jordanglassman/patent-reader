"""Reviewed, revision-specific PDF excerpts. Never estimate a chemical bond."""
import io
import subprocess
from collections import OrderedDict
from threading import Lock
from weakref import WeakKeyDictionary

from PIL import Image

from .cache import Cache, digest
from .chemical_locations import Region, Target, scan
from .pdf_pages import render_page

# Coordinates in a 420-unit-wide page, in printed reading order.
# A new input pair needs a new visual review, even for the same edition.
REGIONS = {
    # US20260382516A1, claim 1. Keep fragments separate across column breaks.
    ('24d05dadd56f6e21189743563714e0df634b0c34c615790d2eb04cf06d5972ba',
     '2e54a45cd5bea6ad330f4aced05c6ae1792994b38ea902d8ce05b048a499d7cd'): {
        'EMI-C00108': [(97, 50, 450, 204, 513), (97, 211, 81, 368, 195)],
        'EMI-C00109': [(97, 272, 319, 304, 346)],
        'EMI-C00110': [(97, 211, 386, 368, 514), (98, 51, 81, 204, 189)],
        'EMI-C00111': [(98, 86, 208, 162, 274)],
        'EMI-C00112': [(98, 51, 338, 204, 513), (98, 211, 81, 368, 342)],
        'EMI-C00113': [(98, 211, 370, 368, 513), (99, 51, 81, 204, 383)],
    },
    # US20260367509A1, claims 1 and 6.
    ('0e7a58eb348721b4a6482f3da5cf0bf4102651c6defd9b0f0502bffc6842312a',
     '197bd5920f44a615b1ee065365c5375d160e4fac4a958ebded3ba3eb5d04d49b'): {
        'EMI-C00123': [(79, 211, 111, 368, 174)],
        'EMI-C00124': [(79, 211, 392, 368, 456)],
    },
    # US20260358288A1, claim 19.
    ('40a958ed17f59e9f758864297746691edfd357784eb7b7618a5853e0261825d9',
     '58c7b8bdcb9e7d93d1fe94f1a44767d9edf0c9ee9247b257e1f91591c3501189'): {
        'EMI-C00009': [(13, 211, 120, 368, 162)],
    },
}


def extract(data: bytes, parts: list[tuple[int, int, int, int, int]]) -> bytes:
    """Preserve relative scale and reading order across a column or page break."""
    fragments = []
    last = 0
    for page, *box in parts:
        if page != last:
            with Image.open(io.BytesIO(render_page(data, page)), formats=['PNG']) as source:
                scan = source.convert('L')
            last = page
        coords = tuple(round(v * scan.width / 420) for v in box)
        left, top, right, bottom = coords
        if not (0 <= left < right <= scan.width and 0 <= top < bottom <= scan.height):
            raise ValueError('Invalid PDF region')
        crop = scan.crop(coords)
        ink = crop.point(lambda v: 255 if v < 190 else 0).getbbox()
        if not ink or min(ink[0], ink[1], crop.width-ink[2], crop.height-ink[3]) < 3:
            raise ValueError('Blank or clipped chemistry region')
        fragments.append(crop)
    width = max(part.width for part in fragments)
    height = sum(part.height for part in fragments) + 24 * (len(fragments)-1)
    result = Image.new('L', (width, height), 255)
    y = 0
    for part in fragments:
        result.paste(part, ((width-part.width)//2, y))
        y += part.height + 24
    buf = io.BytesIO()
    result.save(buf, 'PNG')
    return buf.getvalue()


class Excerpts:
    """Bound render work and keep private results in their own session only."""

    def __init__(self) -> None:
        self.lock = Lock()
        self.saved: WeakKeyDictionary = WeakKeyDictionary()
        self.locations: WeakKeyDictionary = WeakKeyDictionary()

    def candidates(self, cache: Cache, record: dict, wanted: list[Target]) -> tuple[dict[str, Region], int | None]:
        pair = (record['html']['sha256'], (record.get('pdf') or {}).get('sha256'))
        if not pair[1] or not wanted:
            return {}, None
        with self.lock:
            maps = self.locations.setdefault(cache, OrderedDict())
            if pair not in maps:
                data = cache.read(pair[1])
                if not data or digest(data) != pair[1]:
                    return {}, None
                try:
                    maps[pair] = scan(data, wanted, 'B' in record['edition'], record['edition'])
                except (OSError, ValueError, subprocess.SubprocessError):
                    maps[pair] = ({}, None)
                if len(maps) > 16:
                    maps.popitem(last=False)
            return maps[pair]

    def load(self, cache: Cache, record: dict, token: str,
             candidate: tuple[int, int, int, int, int] | None = None) -> bytes | None:
        pair = (record['html']['sha256'], (record.get('pdf') or {}).get('sha256'))
        parts = REGIONS.get(pair, {}).get(token) or ([candidate] if candidate else None)
        if not parts:
            return None
        key = (pair, token, candidate)
        with self.lock:
            saved = self.saved.setdefault(cache, OrderedDict())
            if key not in saved:
                data = cache.read(pair[1])
                if not data or digest(data) != pair[1]:
                    return None
                try:
                    saved[key] = extract(data, parts)
                except (OSError, ValueError, subprocess.SubprocessError):
                    return None
                if len(saved) > 16:
                    saved.popitem(last=False)
            return saved[key]
