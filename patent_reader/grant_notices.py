"""Recognize headings on unmapped trailing US grant pages. Never transcribe the body."""
import io
from pathlib import Path
import re
import subprocess

from PIL import Image

# This degraded, offset patent-number line is not machine readable. The original
# page was visually checked. A new scan must stand on its own evidence.
REVIEWED = {
    ('US5509853A', 'd3838570fc8ed5d85cadc63739156cd75440b74fe0b91d8f101d3ba53b302001', 9):
        'correction',
    # Both copies have two distinct one-page certificates. At these resolutions
    # the page counters or punctuation can be misread. Verified on both scans.
    **{('US8672134B2', sha, page): 'correction' for sha in (
        '9f505492762cdde4afed278cb9bfbf7b977ac041586e088d5303cfde956da6c8',
        '7d8667c8de32c0b9cdeb96347e12969113b308c790578fb45726766f3d712cd9',
    ) for page in (20, 21)},
}


def heading(text: str, edition: str) -> str | None:
    """Require a standalone heading, a second cue and the corresponding patent."""
    match = re.fullmatch(r'US(\d+)(A|B[12])', edition)
    if not match:
        return None
    rows = [' '.join(line.upper().split()) for line in text.splitlines() if line.strip()]
    if len(rows) < 2:
        return None
    if rows[:2] == ['UNITED STATES PATENT AND TRADEMARK OFFICE', 'CERTIFICATE OF CORRECTION']:
        kind = 'correction'
        if len(rows) < 3:
            return None
        number = re.match(r'^PATENT (?:NO\.?|NUMBER)\s*:?\s*(.*)', rows[2])
        if not number:
            return None
        line = number[1]
    elif rows[0] == 'DISCLAIMER' and 'DISCLAIMER FILED' in ' '.join(rows[1:6]):
        kind = 'disclaimer'
        line = rows[1]
    else:
        return None
    identity = re.match(r'^(\d{1,3}(?:,\d{3})+|\d+)(?:\s+([A-Z]\d))?(?=\s|$)', line)
    if not identity or identity[1].replace(',', '') != match[1]:
        return None
    if identity[2] and identity[2] != match[2]:
        return None
    return kind


MAX_CERTIFICATE_PAGES = 12


def certificate_position(text: str, edition: str) -> tuple[int, int] | None:
    """Only a first sheet may use the main heading. Continuations need their own identity."""
    rows = [' '.join(line.upper().split()) for line in text.splitlines() if line.strip()]
    if len(rows) < 2 or not re.fullmatch(r'US[0-9]+B[12]', edition):
        return None
    identity = re.escape(f'{int(edition[2:-2]):,} {edition[-2:]}')
    number = r'PAGE ([1-9][0-9]?) OF ([1-9][0-9]?)'
    continued = re.fullmatch(r'CERTIFICATE OF CORRECTION \(CONTINUED\) ' + number, rows[0])
    if continued:
        if not re.fullmatch(r'U\.S\. PAT\. NO\. ' + identity, rows[1]):
            return None
        index, total = map(int, continued.groups())
        return (index, total) if 2 <= index <= total <= MAX_CERTIFICATE_PAGES else None
    if heading(text, edition) != 'correction':
        return None
    first = re.fullmatch(r'PATENT NO\. *: *' + identity + r'(?: ' + number + r')?', rows[2])
    if not first:
        return None
    if not first[1]:
        # Older standalone notices may lack printed numbering.
        return (1, 1) if not any('PAGE' in row for row in rows[3:]) else None
    total = int(first[2])
    return (1, total) if first[1] == '1' and total <= MAX_CERTIFICATE_PAGES else None


def certificate_header(image: Image.Image) -> str:
    """Check only the header of a plausible 3300-high grant attachment."""
    def occupied(box: tuple[int, int, int, int]) -> bool:
        return image.crop(box).getextrema()[0] == 0

    centered = occupied((1240, 180, 1290, 240)) and occupied((1240, 250, 1290, 320))
    if not centered and not (occupied((175, 180, 340, 241)) and occupied((175, 250, 340, 320))
                             and occupied((2100, 180, 2400, 241))):
        return ''

    def read(band: Image.Image, *args: str) -> str:
        buf = io.BytesIO()
        band.save(buf, 'PPM')
        return subprocess.check_output(
            ['tesseract', 'stdin', 'stdout', '--psm', *args], input=buf.getvalue(),
            timeout=6, stderr=subprocess.DEVNULL).decode('utf-8', errors='replace').strip()

    text = read(image.crop((0, 0, image.width, 584 if centered else 340)), '6')
    if centered and occupied((2080, 350, 2420, 480)):
        # A serif 1 can read as a bar. Require a numeric second reading of the
        # actual counter and agreement on every legible digit.
        line = re.search(r'(?im)\bPage ([0-9|]{1,2}) of ([0-9|]{1,2}) *$', text)
        if not line:
            return ''
        if '|' in line[0]:
            crop = image.crop((2080, 350, 2420, 480)).convert('L')
            args = ('7', '-c', 'tessedit_char_whitelist=Pageof0123456789 ')
            label = read(crop.resize((250, 96)), *args)
            expected = line[0].strip().upper().replace('|', '1')
            # Tesseract 5.3 can drop the final digit at reduced resolution.
            # Retry only a truncated counter with an agreeing first number.
            if label.upper() == expected.rsplit(' ', 1)[0]:
                label = read(crop, *args)
            if label.upper() != expected:
                return ''
            text = text[:line.start()] + label + text[line.end():]
    return text


def read_heading(pdf: Path, page: int) -> str:
    # Fixed-size top band only. Poppler uses physical page positions.
    band = subprocess.check_output(
        ['pdftoppm', '-scale-to', '2600', '-f', str(page), '-l', str(page),
         '-singlefile', '-H', '460', '-gray', str(pdf)], timeout=6, stderr=subprocess.DEVNULL)
    return subprocess.check_output(
        ['tesseract', 'stdin', 'stdout', '--psm', '6'], input=band, timeout=6,
        stderr=subprocess.DEVNULL).decode('utf-8', errors='replace')


def scanned_position(pdf: Path, page: int, edition: str) -> tuple[int, int] | None:
    raw = subprocess.check_output(
        ['pdftoppm', '-scale-to', '3300', '-f', str(page), '-l', str(page),
         '-singlefile', '-H', '584', '-mono', str(pdf)], timeout=6, stderr=subprocess.DEVNULL)
    with Image.open(io.BytesIO(raw), formats=['PPM']) as image:
        if image.size not in ((2550, 584), (2560, 584)) or image.mode != '1':
            return None
        return certificate_position(certificate_header(image), edition)


def detect(pdf: Path, edition: str, sha: str, last_column_page: int, unknown: list[int]) -> list[dict]:
    """Report a numbered certificate once, at its verified first physical page."""
    notices = {}
    candidates = {p for p in unknown if p > last_column_page}
    checked: dict[int, tuple[int, int] | None] = {}

    def position(page: int) -> tuple[int, int] | None:
        if page not in checked and page in candidates and len(checked) < MAX_CERTIFICATE_PAGES:
            checked[page] = None
            checked[page] = scanned_position(pdf, page, edition)
        return checked.get(page)

    for page in sorted(candidates)[-4:]:
        kind = REVIEWED.get((edition, sha, page))
        evidence = 'reviewed' if kind else 'header'
        if not kind:
            try:
                text = read_heading(pdf, page)
                kind = heading(text, edition)
                if ('CERTIFICATE OF CORRECTION' in text.upper()
                        and ('CONTINUED' in text.upper() or 'PAGE' in text.upper())
                        and edition.endswith(('B1', 'B2'))):
                    current = position(page)
                    if not current:
                        continue
                    index, total = current
                    page = page-index+1
                    if not all(position(page+i) == (i+1, total) for i in range(total)):
                        continue
                    kind = 'correction'
            except (OSError, ValueError, subprocess.SubprocessError):
                continue
        if kind:
            notices[page] = dict(page=page, kind=kind, evidence=evidence)
    return [notices[p] for p in sorted(notices)]
