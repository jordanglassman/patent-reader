"""Select one installed family at startup. Never substitute a default font."""
from functools import lru_cache
from hashlib import sha256
import os
from pathlib import Path

MAC = Path('/System/Library/Fonts/Supplemental')
LINUX = Path('/usr/share/fonts/truetype')


def select(directory: str | None, mac: Path = MAC, linux: Path = LINUX) -> tuple[Path, Path]:
    if not directory and (mac / 'Times New Roman.ttf').is_file():
        return mac / 'Times New Roman.ttf', mac / 'Times New Roman Bold.ttf'
    roots = [Path(directory)] if directory else [linux / 'liberation2', linux / 'liberation']
    for root in roots:
        regular = root / 'LiberationSerif-Regular.ttf'
        bold = root / 'LiberationSerif-Bold.ttf'
        if regular.is_file() and bold.is_file():
            return regular, bold
    return roots[0] / 'LiberationSerif-Regular.ttf', roots[0] / 'LiberationSerif-Bold.ttf'


def italic_for(regular: Path) -> Path:
    return regular.with_name('LiberationSerif-Italic.ttf' if regular.name == 'LiberationSerif-Regular.ttf'
                             else 'Times New Roman Italic.ttf')


@lru_cache
def digit_version(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest() if path.is_file() else 'absent'


FONT, HEADER_FONT = select(os.getenv('PATENT_READER_FONT_DIR'))
