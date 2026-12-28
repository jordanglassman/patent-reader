"""Extract original bilevel page images from the M1 USPTO PDF collection."""
import argparse
from contextlib import ExitStack
from dataclasses import dataclass
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from detect import barcode, classify, density, header_band, label, parse_label, read_band, legacy_label, printed_cover


class UnsupportedDrawingLayout(ValueError):
    """Valid PDF with pages outside the sheet extractor's supported layout."""


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass
class SharedScans:
    """A single processing pass owns these temporary, page-numbered images."""
    lifetime: ExitStack
    sha256: str = ''
    inventory: bytes = b''
    paths: tuple[Path, ...] = ()


def extract(pdf, dest, *, verify_single=None, verify_layout=None, shared: SharedScans | None = None):
    info = subprocess.check_output(['pdfinfo', str(pdf)], timeout=15).decode()
    fields = dict(line.split(':', 1) for line in info.splitlines() if ':' in line)
    count = int(fields['Pages'])
    if not 0 < count <= 500 or int(fields['Page rot']) != 0:
        raise UnsupportedDrawingLayout('Review page count or rotation')
    listing = subprocess.check_output(['pdfimages', '-list', str(pdf)], timeout=30)
    rows = [line.split() for line in listing.splitlines()[2:]]
    if len(rows) != count or any(
        int(r[0]) != i or r[2] != b'image' or r[7] != b'1' or
        int(r[3]) >= int(r[4]) or int(r[3])*int(r[4]) > 30000000
        for i, r in enumerate(rows, 1)
    ):
        raise UnsupportedDrawingLayout('Expected one portrait bilevel scan per page')
    with ExitStack() as local:
        tmp = local.enter_context(tempfile.TemporaryDirectory())
        numbering = ['-p'] if shared else []
        subprocess.run(['pdfimages', *numbering, str(pdf), str(Path(tmp)/'scan')], check=True, timeout=120)
        scans = sorted(Path(tmp).glob('scan-*.pbm'))
        if len(scans) != count:
            raise ValueError('Incomplete image extraction')
        result = inspect_scans(scans, pdf, dest, verify_single=verify_single, verify_layout=verify_layout)
        if shared:
            shared.lifetime.enter_context(local.pop_all())
            shared.sha256 = result['pdf_sha256']
            shared.inventory = listing
            shared.paths = tuple(scans)
        return result


def batch_headers(bands):
    # Tesseract separates pages with form feeds. Never assign a label to
    # a page when the number of returned records is uncertain.
    if len(bands) > 1:
        try:
            with tempfile.TemporaryDirectory() as tmp:
                names = []
                for i, band in enumerate(bands):
                    names.append(f'header-{i}.png')
                    band.save(Path(tmp) / names[-1])
                (Path(tmp) / 'headers.txt').write_text('\n'.join(names) + '\n')
                result = subprocess.run(
                    ['tesseract', 'headers.txt', 'stdout', '--psm', '7'],
                    cwd=tmp, capture_output=True, timeout=30, check=True)
                pages = result.stdout.split(b'\f')
                if len(pages) == len(bands):
                    return [parse_label(page) for page in pages]
        except (OSError, subprocess.SubprocessError):
            pass
    return [parse_label(read_band(band, '7')) for band in bands]


def sheet_labels(scans):
    labels = [None] * len(scans)
    pending = {}
    for i, path in enumerate(scans):
        with Image.open(path) as image:
            if len(scans) <= 3:
                labels[i] = label(image)
                continue
            band = header_band(image)
            if band is not None:
                pending[i] = band
        if pending and (len(pending) == 12 or i == len(scans) - 1):
            for index, pair in zip(pending, batch_headers(list(pending.values())), strict=True):
                labels[index] = pair
            pending.clear()
    return labels


class PageDensities:
    """Classify sparse gaps only when printed sheet numbers leave uncertainty."""
    def __init__(self, scans):
        self.scans = scans
        self.values = {}

    def __getitem__(self, index):
        if index not in self.values:
            with Image.open(self.scans[index]) as image:
                self.values[index] = density(image)
        return self.values[index]


def inspect_scans(scans, pdf, dest, *, verify_single=None, verify_absent=None, verify_layout=None):
    with Image.open(scans[0]) as image:
        cover = barcode(image)
    labels = sheet_labels(scans)
    densities = PageDensities(scans)
    if not cover and not any(labels) and densities[0] < 30:
        with Image.open(scans[0]) as image:
            cover = printed_cover(image)
    pages, warning = classify(labels, densities, cover)
    if not any(labels) and not cover and pages:
        for page in pages:
            with Image.open(scans[page-1]) as image:
                labels[page-1] = legacy_label(image)
        if any(labels):
            pages, warning = classify(labels, densities, cover)
    # Check before any paragraph-boundary filtering can hide a candidate.
    confirmed_absent = False
    # Density alone can misclassify sparse front matter and chemical
    # formulas. Only a verified full page sequence may override candidates.
    if (verify_layout or verify_absent) and warning and cover and not any(labels):
        try:
            if verify_layout:
                layout = verify_layout(scans, pdf)
                if layout is not None:
                    pages, warning = layout, ''
                    confirmed_absent = not layout
            else:
                confirmed_absent = verify_absent(scans)
            if confirmed_absent:
                pages = []
        except (ValueError, OSError, subprocess.SubprocessError):
            pass  # Keep the original warning when corroboration fails.
    if warning and cover and pages and not any(labels):
        # A sparse specification page with chemical structures can resemble a sheet.
        # Stop at a positive printed paragraph sequence, never infer absence.
        from patent_reader.paragraph_labels import HEADER_FONT, page_labels
        if HEADER_FONT.is_file():
            for i, page in enumerate(pages):
                with Image.open(scans[page-1]) as image:
                    if page_labels(image)[:2] == ['[0001]', '[0002]']:
                        pages = pages[:i]
                        break
    if (verify_single and not confirmed_absent and cover and warning and not any(labels) and len(scans) >= 3
            and pages in ([], [2])):
        try:
            if verify_single(scans[1], scans[2]):
                pages, warning = [2], ''
        except (ValueError, OSError, subprocess.SubprocessError):
            # Optional corroboration failed. Retain all candidates and the original warning.
            pass
    dest.mkdir()
    result = dict(pdf_sha256=digest(pdf), page_count=len(scans), warning=warning,
                  labels=labels, sheets=[])
    if confirmed_absent and not pages:
        result.update(confirmed_absent=True, warning='')
    for page in pages:
        target = dest / f'page-{page:04}.png'
        with Image.open(scans[page-1]) as image:
            image.save(target)
            with Image.open(target) as check:
                if check.size != image.size or check.tobytes() != image.tobytes():
                    raise ValueError('Pixel mismatch')
            result['sheets'].append(dict(page=page, printed=labels[page-1], pixels=image.size,
                                         file=target.name, sha256=digest(target)))
    (dest/'index.json').write_text(json.dumps(result, indent=2))
    return result


def batch(root, output):
    output.mkdir(parents=True)
    for pdf in sorted(root.glob('US*/uspto.pdf')):
        key = pdf.parent.name
        try:
            result = extract(pdf, output/key)
            print(key, len(result['sheets']), result['warning'], flush=True)
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            print(key, 'REVIEW', exc, flush=True)
            (output/f'{key}.error').write_text(str(exc))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    batch(args.root, args.output)
