"""Validate source numbering without expanding cancelled ranges."""
import re


def sequence_status(blocks: list[tuple[str, str]]) -> str:
    if not blocks:
        return 'no numbered blocks'
    expected = 1
    grouped = False
    for label, body in blocks:
        match = re.fullmatch(r'([0-9]{1,9})(?:[-–]([0-9]{1,9}))?', label)
        if not match or int(match[1]) != expected:
            return 'check sequence'
        last = int(match[2] or match[1])
        prefix = rf'0*{expected}'
        if match[2]:
            if last <= expected:
                return 'check range'
            grouped = True
            prefix += rf'\.?\s*[-–]\s*0*{last}'
        elif re.match(prefix + r'\.\s*[-–]\s*\d+\.', body):
            return 'check range'
        if not re.match(prefix + r'\s*[.)]\s*\S', body):
            return 'check visible label or body'
        expected = last + 1
    return 'ordered with grouped range' if grouped else 'ordered'
