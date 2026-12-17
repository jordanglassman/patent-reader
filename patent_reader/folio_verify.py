"""Local scan calibration and a separate audit of finished line assignments.

All y coordinates below are distances from the top in source pixels. The
calibration proposes additional matches. The audit can only remove matches.
"""
from dataclasses import dataclass
from statistics import median


@dataclass(frozen=True)
class Band:
    top: int
    bottom: int

    @property
    def center(self) -> float:
        return (self.top + self.bottom - 1) / 2

    @property
    def regular(self) -> bool:
        return 14 <= self.bottom - self.top <= 38


@dataclass(frozen=True)
class Column:
    bands: list[Band]
    ticks: dict[int, float]
    pitch: float
    zero: float
    height: int = 3300
    shifted: bool = False


def local_matches(column: Column) -> dict[int, int]:
    """Index physical rows between consecutive, individually observed ticks.

    A tick must have a unique nearest row. Require all intervening baselines
    at the local pitch, and no missing, merged or extra physical rows.
    """
    rows, pitch = column.bands, column.pitch
    anchors: dict[int, int] = {}
    for number, y in column.ticks.items():
        distances = sorted((abs(row.center - y), i) for i, row in enumerate(rows))
        if len(distances) < 2:
            continue
        (distance, i), (second, _) = distances[:2]
        if rows[i].regular and distance < .47 * pitch and second - distance >= .10 * pitch:
            anchors[number] = i

    matches: dict[int, int] = {}
    for number, i in anchors.items():
        if anchors.get(number + 5) != i + 5:
            continue
        segment = rows[i:i+6]
        if not all(row.regular for row in segment):
            continue
        steps = [b.top - a.top for a, b in zip(segment, segment[1:])]
        local = median(steps)
        if abs(local - pitch) > .10 * pitch or max(abs(s - local) for s in steps) > .10 * pitch:
            continue
        if any(abs(row.top - segment[0].top - j * local) > .12 * pitch
               for j, row in enumerate(segment)):
            continue
        for j in range(6):
            matches[i+j] = number+j
    return matches


def audit_column(column: Column, candidates: dict[int, dict]) -> dict[int, str]:
    """Audit against measured rows, including those without a text match.

    Walk the physical rows independently of the matcher. A one-row step
    cannot skip a printed number. After a contradiction do not allow grid
    rounding to silently resume at a shifted number. A close observed tick
    or a distinct layout break is needed to establish a new run.
    """
    pitch = column.pitch
    blocked: dict[int, str] = {}
    previous: Band | None = None
    previous_number = 0
    conflict = False
    for row in column.bands:
        position = (row.center - column.zero) / pitch
        number = round(position)
        if not row.regular or not 1 <= number <= 67:
            previous = None
            continue
        if previous is not None:
            step = (row.center - previous.center) / pitch
            if .80 <= step <= 1.20 and number != previous_number + 1:
                conflict = True
                for missing in range(previous_number + 1, number):
                    blocked[missing] = 'row_count'
                if number <= previous_number:
                    blocked[previous_number] = 'row_count'
            elif step >= 1.75:
                conflict = False
        tick = column.ticks.get(number)
        if tick is not None and abs(tick - row.center) <= .20 * pitch:
            conflict = False
        if conflict:
            blocked[number] = 'row_count'
        previous, previous_number = row, number

    # Cross-check actual ink bounds rather than trusting fitted row IDs.
    physical = {row.top: row for row in column.bands if row.regular}
    prior: tuple[int, Band] | None = None
    for n, line in sorted(candidates.items()):
        row = physical.get(column.height - line['y'] - line['h'])
        if not row or row.bottom != column.height - line['y']:
            blocked[n] = 'row_bounds'
            continue
        if prior:
            last, band = prior
            step = (row.center - band.center) / pitch
            if step <= 0 or (.80 <= step <= 1.20 and n != last + 1):
                blocked[last] = blocked[n] = 'row_count'
        prior = n, row
        # Test against the nearest observed tick on each side independently.
        below = [k for k in column.ticks if k >= n]
        above = [k for k in column.ticks if k <= n]
        neighbors = ([max(above)] if above else []) + ([min(below)] if below else [])
        if not neighbors or min(abs(k - n) for k in neighbors) > 5 or any(
            abs(row.center - column.ticks[k] - (n - k)*pitch) >= .48*pitch for k in neighbors
        ):
            blocked.setdefault(n, 'tick_disagreement')
    return blocked


def approximate_runs(column: Column, group: dict[int, dict], spans: dict[int, dict],
                     text16: bytes) -> None:
    """Keep a bounded text match for navigation despite one slot of drift.

    A skipped slot has no box or offsets. Its lookup must include both
    neighboring rows. Never interpolate across an unmatched physical row.
    """
    indices = {(column.height-b.bottom, b.bottom-b.top): i for i, b in enumerate(column.bands)
               if b.regular}
    anchors = [n for n in sorted(group) if group[n]['status'] == 'mapped']
    for left, right in zip(anchors, anchors[1:]):
        if not 2 <= right-left <= 10:
            continue
        numbers = list(range(left, right+1))
        inside = numbers[1:-1]
        if any(group[n].get('reason') not in ('row_count', 'tick_disagreement', 'off_grid')
               for n in inside):
            continue
        missing = [n for n in inside if n not in spans]
        if len(missing) > 1 or any('y' in group[n] for n in missing):
            continue
        matched = [n for n in numbers if n in spans]
        if len(matched) < 3:
            continue
        rows = [indices.get((group[n]['y'], group[n]['h']), -1) for n in matched]
        if rows[0] < 0 or rows != list(range(rows[0], rows[0]+len(rows))):
            continue
        bands = [column.bands[i] for i in rows]
        if any(not .80 <= (b.center-a.center)/column.pitch <= 1.20
               for a,b in zip(bands, bands[1:])):
            continue
        if any(abs((b.center-column.zero)/column.pitch-n) > .60
               for n,b in zip(matched,bands)):
            continue
        if any(text16[2*spans[a]['end']:2*spans[b]['start']].decode('utf-16-le').strip()
               for a,b in zip(matched, matched[1:])):
            continue
        for n in inside:
            group[n]['status'] = 'approximate'
        for n in missing:
            group[n]['between'] = True


def recover_local_runs(column: Column, group: dict[int, dict], spans: dict[int, dict],
                       text16: bytes) -> None:
    """A prior row conflict can persist even when two later marks agree.

    Require six consecutive measured rows and complete text across the
    interval. Retain the qualifier because the global count disagreed.
    """
    if not any(l.get('reason') == 'row_count' and l['status'] == 'unresolved'
               for l in group.values()):
        return
    matches = local_matches(column)
    for i, n in matches.items():
        if n not in column.ticks or n+5 not in column.ticks:
            continue
        numbers = range(n, n+6)
        if any(matches.get(i+j) != k or k not in spans for j, k in enumerate(numbers)):
            continue
        for j, k in enumerate(numbers):
            row, line = column.bands[i+j], group[k]
            if (line['status'] != 'mapped' and line.get('reason') != 'row_count'
                    or line.get('y') != column.height-row.bottom
                    or line.get('h') != row.bottom-row.top):
                break
            if j:
                end, start = spans[k-1]['end'], spans[k]['start']
                if end > start or text16[2*end:2*start].decode('utf-16-le').strip():
                    break
        else:
            for k in numbers:
                if group[k]['status'] == 'unresolved':
                    group[k]['status'] = 'approximate'


def recover_tick_neighbors(column: Column, group: dict[int, dict], spans: dict[int, dict],
                           text16: bytes) -> None:
    """Qualify a local run when the printed mark resolves a global count conflict."""
    indices = {column.height-b.bottom: i for i,b in enumerate(column.bands)}
    for n, tick in column.ticks.items():
        run = [n-1, n, n+1]
        # At a pitch boundary a physical step can straddle two rounded
        # slots. Require either a fully calibrated compressed sheet or a
        # word broken across that step, with no omitted source character.
        drift = (column.shifted and column.pitch < 40.5 or
                 group.get(n+1, {}).get('reason') == 'row_count' and
                 n+1 in spans and n+3 in spans and n+2 not in spans and
                 spans[n+1]['end'] == spans[n+3]['start'] and
                 'y' not in group.get(n+2, {}))
        if not column.shifted and not drift:
            # A paragraph break can leave an empty slot beside the mark.
            # Only recover a one-sided run with three off-grid text matches.
            options = [list(range(n,n+3)), list(range(n-2,n+1))]
            valid = [r for r in options if all(group.get(i, {}).get('reason') == 'off_grid'
                                               and group[i]['status'] == 'unresolved' for i in r)]
            if len(valid) != 1:
                continue
            run = valid[0]
        if any(i not in spans or i not in group for i in run):
            continue
        if any(group[i]['status'] == 'unresolved' and
               group[i].get('reason') not in ('row_count', 'off_grid') for i in run):
            continue
        rows = [indices.get(group[i].get('y'), -1) for i in run]
        if rows[0] < 0 or rows != list(range(rows[0], rows[0]+3)):
            continue
        bands = [column.bands[j] for j in rows]
        tolerance = .55 if drift else .48
        if any(not b.regular or b.bottom-b.top != group[i]['h']
               or abs(b.center-tick-(i-n)*column.pitch) > tolerance*column.pitch
               for i,b in zip(run,bands)):
            continue
        center = bands[run.index(n)]
        distance = abs(center.center-tick)
        if distance >= .48*column.pitch:
            continue
        if any(abs(b.center-tick) < distance + .075*column.pitch for b in column.bands if b is not center):
            continue
        if any(not .80 <= (b.center-a.center)/column.pitch <= 1.30
               for a,b in zip(bands,bands[1:])):
            continue
        for i in run[:-1]:
            end, start = spans[i]['end'], spans[i+1]['start']
            if end > start or text16[2*end:2*start].decode('utf-16-le').strip():
                break
        else:
            for i in run:
                if group[i]['status'] == 'unresolved':
                    group[i]['status'] = 'approximate'
                elif drift and group[i]['status'] == 'mapped' and i == n and distance > .38*column.pitch:
                    group[i].update(status='approximate', reason='off_grid')


def paper_neighbors(column: Column, group: dict[int, dict], spans: dict[int, dict],
                    text16: bytes) -> None:
    """Allow one approximate step past an observed mark in a verified run."""
    indices = {column.height-b.bottom:i for i,b in enumerate(column.bands)}
    for n in column.ticks:
        target = group.get(n+1, {})
        if target.get('reason') != 'off_grid' or target.get('status') != 'unresolved':
            continue
        run = range(n-2, n+2)
        if any(i not in spans or (i <= n and group[i]['status'] != 'mapped') for i in run):
            continue
        rows = [indices.get(group[i].get('y'), -1) for i in run]
        if rows[0] < 0 or rows != list(range(rows[0], rows[0]+4)):
            continue
        bands = [column.bands[j] for j in rows]
        if any(not b.regular or abs(b.center-column.ticks[n]-(i-n)*column.pitch) > .55*column.pitch
               for i,b in zip(run,bands)):
            continue
        if any(not .75 <= (b.center-a.center)/column.pitch <= 1.3 for a,b in zip(bands,bands[1:])):
            continue
        if any(text16[2*spans[i]['end']:2*spans[i+1]['start']].decode('utf-16-le').strip()
               for i in range(n-2,n+1)):
            continue
        target['status'] = 'approximate'


def verified_table_tick(column: Column, line: dict) -> bool:
    """Audit a dense table against the numeral directly, without prose pitch."""
    tick = column.ticks.get(line['line'])
    if tick is None or line.get('reason') != 'table' or line['status'] != 'approximate':
        return False
    distances = sorted((abs(b.center-tick),i) for i,b in enumerate(column.bands))
    if len(distances) < 3:
        return False
    distance, index = distances[0]
    if (not 0 < index < len(distances)-1 or distance > .35*column.pitch
            or distances[1][0]-distance < 4):
        return False
    before, row, after = column.bands[index-1:index+2]
    return (column.height-row.bottom == line.get('y') and row.bottom-row.top == line.get('h')
            and all(16 <= b.bottom-b.top <= 29 for b in (before,row,after))
            and 27 <= row.center-before.center <= 39 and 27 <= after.center-row.center <= 39)


def verify(lines: list[dict], ranges: list[dict], columns: dict[int, Column],
           text16: bytes) -> list[dict]:
    """Audit exact matches before considering lower-confidence navigation."""
    by_col: dict[int, dict[int, dict]] = {}
    spans: dict[int, dict[int, dict]] = {}
    for row in ranges:
        spans.setdefault(row['col'], {})[row['line']] = row
    for line in lines:
        by_col.setdefault(line['col'], {})[line['line']] = line
        if line['status'] == 'candidate':
            line.update(status='unresolved', reason='off_grid')
    for col, group in by_col.items():
        if col not in columns:
            for line in group.values():
                line.update(status='unresolved', reason='missing_grid')
            continue
        mapped = {n: line for n, line in group.items() if line['status'] == 'mapped'}
        for n, reason in audit_column(columns[col], mapped).items():
            if n in group:
                if reason == 'row_count' and verified_table_tick(columns[col], group[n]):
                    continue
                group[n].update(status='unresolved', reason=reason)
        column = columns[col]
        if len(column.ticks) == 1:
            # A lone 5 cannot establish the pitch. Restrict the inherited
            # grid to the top run independently confirmed by the body origin.
            confirmed = 0
            source = spans.get(col, {})
            for i, row in enumerate(column.bands[:5], 1):
                line = group.get(i, {})
                if (not row.regular or line.get('status') != 'mapped' or i not in source
                        or line.get('y') != column.height-row.bottom
                        or abs(row.center-column.zero-i*column.pitch) > .25*column.pitch):
                    break
                if i > 1:
                    end, start = source[i-1]['end'], source[i]['start']
                    if end > start or text16[2*end:2*start].decode('utf-16-le').strip():
                        break
                confirmed = i
            for n, line in group.items():
                if confirmed < 3 or n > confirmed:
                    line.update(status='unresolved', reason='short_grid')
        else:
            approximate_runs(column, group, spans.get(col, {}), text16)
            recover_local_runs(column, group, spans.get(col, {}), text16)
            recover_tick_neighbors(column, group, spans.get(col, {}), text16)
            if column.shifted:
                paper_neighbors(column, group, spans.get(col, {}), text16)
                for line in group.values():
                    if line['status'] == 'mapped':
                        center = column.height-line['y']-(line['h']+1)/2
                        if abs((center-column.zero)/column.pitch-line['line']) > .38:
                            line.update(status='approximate', reason='off_grid')
    return [row for row in ranges
            if by_col[row['col']][row['line']]['status'] in ('mapped', 'approximate')]
