"""Offline detector for single-scan USPTO pages. Only inspect sheet labels in the running header."""
import io
import re
import subprocess

from PIL import Image


def label(image):
    band = header_band(image)
    return parse_label(read_band(band, '7')) if band is not None else None


def header_band(image):
    w, h = image.size
    band = image.crop((int(w*.07), int(h*.058), int(w*.94), int(h*.095)))
    # Skip narrow headers (typical specification pages).
    ink = band.convert('L').point(lambda x: 255-x)
    box = ink.getbbox()
    if not box or box[2]-box[0] < w*.58:
        return None
    return band


def read_band(band, mode):
    stream = io.BytesIO()
    band.save(stream, format='PNG')
    result = subprocess.run(['tesseract', 'stdin', 'stdout', '--psm', mode],
                            input=stream.getvalue(), capture_output=True, timeout=15, check=True)
    return result.stdout


def legacy_label(image):
    w, h = image.size
    band = image.crop((int(w*.53), int(h*.15), int(w*.82), int(h*.207)))
    pair = parse_label(read_band(band, '6'))
    if pair:
        return pair
    # Some historical mastheads put the sheet line above the inventor.
    wider = image.crop((int(w*.50), int(h*.05), int(w*.90), int(h*.21)))
    return parse_label(read_band(wider, '6'))


def printed_cover(image):
    w, h = image.size
    band = image.crop((int(w*.06), int(h*.04), int(w*.56), int(h*.15)))
    return bool(re.search(rb'\bUnited\s+States\s+Patent\b', read_band(band, '6'), re.I))


def parse_label(text):
    old = re.search(rb'(\d+)\s*sheets\W+sheet\s*(\d+)', text, re.I)
    if old:
        return [int(old[2]), int(old[1])]
    match = re.search(rb'sheet\s*(\d+|l)\s*(?:o0?|0)f\s*(\d+)', text, re.I)
    return [int(match[1].replace(b'l', b'1').replace(b'L', b'1')), int(match[2])] if match else None


def density(image):
    """Count rows with ink spanning many blocks in the central page body."""
    w, h = image.size
    body = image.crop((w//10, h//6, w*9//10, h*9//10))
    blocks = body.convert('L').resize((32, 60), Image.Resampling.BOX).tobytes()
    return sum(sum(pixel < 238 for pixel in blocks[i:i+32]) >= 18
               for i in range(0, len(blocks), 32))


def barcode(image):
    w, h = image.size
    # Cover barcodes form a dense rectangle in the top right.
    zone = image.crop((w//2, h//50, w*9//10, h//20))
    return zone.histogram()[0] / (zone.width * zone.height) > .18


def classify(labels, densities, cover):
    """One-based PDF positions. No label is inferred from page order."""
    found = [(i, pair) for i, pair in enumerate(labels, 1) if pair]
    if found:
        first = found[0][0]
        count = found[0][1][1]
        if count == len(found) and all(
            page == first + i and pair == [i+1, count]
            for i, (page, pair) in enumerate(found)
        ):
            return [p for p, _ in found], ''
        pages = [p for p, _ in found]
        # Only include sparse gaps anchored by consistent positions. A candidate
        # remains unnumbered and always requires review.
        start = first - found[0][1][0] + 1
        if (start > int(cover) and first <= len(labels) and
                all(pair == [page-start+1, count] and 1 <= pair[0] <= count
                    for page, pair in found)):
            pages = [p for p in range(start, pages[-1]+1)
                     if labels[p-1] or densities[p-1] < 40]
        return pages, 'Incomplete or conflicting sheet sequence. Review entire PDF.'
    # Early grants may begin directly with unnumbered drawings.
    start = int(cover or densities[0] >= 30)
    candidates = []
    for i in range(start, len(labels)):
        if densities[i] >= 40:
            break
        candidates.append(i+1)
    return candidates, 'No verified label sequence. Check candidate pages and entire PDF for missing sheets.'
