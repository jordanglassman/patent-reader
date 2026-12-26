"""Recognize the saved 300 ppi scan layouts independently of provider URLs."""
import re


def scan_crop(info: str, inventory: str, size: tuple[int, int]) -> int | None:
    """Horizontal trim per edge in scan pixels. Require a uniform whole file.

    Poppler rounds resolution and page boxes. The reader must independently
    check the actual image matrix before using grant coordinates.
    """
    widths = {(2560, 3300): {'612.00': 5, '614.40': 0}, (2320, 3408): {'556.80': 0}}
    count = re.search(r'^Pages:\s+(\d+)', info, re.M)
    if size not in widths or not count or not 2 <= int(count[1]) <= 500:
        return None
    pages = list(range(1, int(count[1])+1))
    rows = [fields for fields in map(str.split, inventory.splitlines()) if fields and fields[0].isdigit()]
    if len(rows) != len(pages):
        return None
    for page, row in zip(pages, rows, strict=True):
        if (row[0] != str(page) or row[2:10] != ['image', *map(str, size), 'gray', '1', '1', 'ccitt', 'no']
                or row[12:14] != ['300', '300']):
            return None
    if [int(p) for p in re.findall(r'^Page\s+(\d+) rot:\s+0\s*$', info, re.M)] != pages:
        return None
    boxes = re.findall(r'^Page\s+(\d+) (MediaBox|CropBox):[ \t]+(.+)$', info, re.M)
    if len(boxes) != 2*len(pages):
        return None
    first_box = boxes[0][2].split()
    if len(first_box) != 4 or first_box[2] not in widths[size]:
        return None
    expected = ['0.00', '0.00', first_box[2], f'{size[1]*0.24:.2f}']
    if {(int(p), kind) for p, kind, box in boxes if box.split() == expected} != {
            (p, kind) for p in pages for kind in ('MediaBox', 'CropBox')}:
        return None
    return widths[size][first_box[2]]


def application_scan(info: str, inventory: str) -> bool:
    return any(scan_crop(info, inventory, size) is not None
               for size in ((2320, 3408), (2560, 3300)))
