"""Recognize headings on unmapped trailing US grant pages. Never transcribe the body."""
from pathlib import Path
import re
import subprocess

# This degraded, offset patent-number line is not machine readable. The original
# page was visually checked. A new scan must stand on its own evidence.
REVIEWED = {
    ('US5509853A', 'd3838570fc8ed5d85cadc63739156cd75440b74fe0b91d8f101d3ba53b302001', 9):
        'correction',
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


def read_heading(pdf: Path, page: int) -> str:
    # Fixed-size top band only. Poppler uses physical page positions.
    band = subprocess.check_output(
        ['pdftoppm', '-scale-to', '2600', '-f', str(page), '-l', str(page),
         '-singlefile', '-H', '460', '-gray', str(pdf)], timeout=6, stderr=subprocess.DEVNULL)
    return subprocess.check_output(
        ['tesseract', 'stdin', 'stdout', '--psm', '6'], input=band, timeout=6,
        stderr=subprocess.DEVNULL).decode('utf-8', errors='replace')


def detect(pdf: Path, edition: str, sha: str, last_column_page: int, unknown: list[int]) -> list[dict]:
    """Bound extra work to four trailing candidates. Keep every unverified header."""
    notices = []
    for page in sorted({p for p in unknown if p > last_column_page})[-4:]:
        kind = REVIEWED.get((edition, sha, page))
        evidence = 'reviewed' if kind else 'header'
        if not kind:
            try:
                kind = heading(read_heading(pdf, page), edition)
            except (OSError, subprocess.SubprocessError):
                continue
        if kind:
            notices.append(dict(page=page, kind=kind, evidence=evidence))
    return notices
