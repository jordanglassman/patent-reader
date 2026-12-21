"""Match structured excerpts to printed geometry without reading PDF body text."""
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
import re

from PIL import ImageFont


@dataclass
class Layout:
    claims_start: int | None = None
    italics: set[tuple[int, int]] = field(default_factory=set)
    tables: list[list[tuple[int, int]]] = field(default_factory=list)
    cell_words: dict[tuple[int, int], list[str]] = field(default_factory=dict)

    def row_words(self, text: str, start: int, end: int) -> list[str]:
        return self.cell_words.get((start, end)) or text[start:end].split()


def structure(tree: dict, text: str) -> Layout:
    from .folio import literal

    layout = Layout()
    offset = 0

    def visit(node: dict, table=None) -> None:
        nonlocal offset
        kind = node['kind']
        start = offset
        if kind in ('text', 'math') or node['attributes'].get('operator'):
            offset += len(literal(node))
            return
        if kind == 'table':
            table = []
        cuts = [start] if kind == 'row' and table is not None else None
        for child in node['children']:
            visit(child, table)
            if cuts is not None:
                if child['kind'] in ('cell', 'header_cell'):
                    cuts.append(offset)
                elif text[cuts[-1]:offset].strip() or child['kind'] != 'text':
                    cuts = None
        if kind == 'italic':
            for word in re.finditer(r'\S+', text[start:offset]):
                layout.italics.add((start+word.start(), start+word.end()))
        if kind == 'row' and table is not None:
            value = text[start:offset]
            if value.strip():
                span = (offset-len(value.lstrip()), start+len(value.rstrip()))
                table.append(span)
                # XML cells can touch in the literal string. Measure each cell
                # separately without inserting characters into selectable text.
                if cuts and len(cuts) > 2:
                    layout.cell_words[span] = [word for a,b in zip(cuts,cuts[1:])
                                               for word in text[a:b].split()]
            else:
                if len(table) >= 5:
                    layout.tables.append(table.copy())
                table.clear()
        if kind == 'table' and len(table) >= 5:
            layout.tables.append(table)

    for section in tree['sections']:
        if section['kind'] == 'claims':
            layout.claims_start = offset
        if section['kind'] in ('description', 'claims'):
            visit(section)
    if offset != len(text):
        raise ValueError('Source layout offsets disagree with citation text')
    return layout


def measure(font_path: Path, size: int):
    font = ImageFont.truetype(str(font_path), size)

    @lru_cache(maxsize=4096)
    def width(value: str) -> int:
        box = font.getmask(value).getbbox()
        return box[2]-box[0] if box else 0
    return width


def _matching_tables(text, layout, body, widths, width, assign, *, prefix):
    """Check every measured word, bounded by ordered surrounding text."""
    left, right = body[0][1], body[-1][2]
    before = next((assign[i][1] for i in range(left-1, max(-1,left-256),-1) if assign.get(i)), None)
    after = next((assign[i][0] for i in range(right,right+256) if assign.get(i)), None)
    if before is None or after is None:
        return []
    matches = []
    tolerance = 5 if prefix else 4
    for table in layout.tables:
        if len(table) < len(body) or (not prefix and len(table) != len(body)):
            continue
        if table[0][0] < before or table[len(body)-1][1] > after:
            continue
        for (start,end),(_,a,b,_) in zip(table,body):
            words = layout.row_words(text, start, end)
            if len(words) != b-a or any(abs(width(w)-v) > max(tolerance, .04*v)
                                        for w,v in zip(words,widths[a:b])):
                break
        else:
            matches.append(table)
    return matches


def table_matches(text, layout, rows, widths, columns, width, assign):
    """Match a complete ruled table or a uniquely anchored first row."""
    rules = [i for i,(line,_,_,_) in enumerate(rows) if line['h'] <= 7 and line['w'] >= 850]
    if not layout.tables:
        return
    # A multi-line ingredient or a continuation sheet can prevent a full
    # table match. The first row alone may still be identifiable at a rule.
    yield from table_starts(text, layout, rows, widths, columns, width, assign, rules)
    candidates = []
    for first,last in zip(rules,rules[1:]):
        col = rows[first][0]['col']
        if rows[last][0]['col'] != col or last-first < 6:
            continue
        body = rows[first+1:last]
        if any(not 16 <= l['h'] <= 29 for l,_,_,_ in body):
            continue
        centers = [columns[col].height-l['y']-(l['h']+1)/2 for l,_,_,_ in body]
        if any(not 27 <= y-x <= 39 for x,y in zip(centers,centers[1:])):
            continue
        matches = _matching_tables(text, layout, body, widths, width, assign, prefix=False)
        if len(matches) == 1:
            candidates.append((matches[0],body,centers))
    for table,body,centers in candidates:
        if sum(t is table for t,_,_ in candidates) != 1:
            continue
        for (line,_,_,_),span,center in zip(body,table,centers):
            column = columns[line['col']]
            tick = column.ticks.get(line['line'])
            if tick is None or abs(center-tick) > .38*column.pitch:
                continue
            # Table rows have their own pitch. Only a distinct nearest
            # physical row at an observed numeral can support navigation.
            if any(abs(y-tick) < abs(center-tick)+3 for y in centers if y != center):
                continue
            yield line, span


def equation_matches(text, rows, widths, assign, width, columns, match_tail=None):
    """Require a complete labeled formula block between aligned prose."""
    pattern = re.compile(r'(?m)^\s*?([^\s\n][^\n]*?[=<>≤≥][^\n]*?)\s+(\(\d{1,6}\))[ \t]*$')

    def formula(row):
        line, a, b, _ = row
        return b-a == 2 and line['w'] >= 700 and 20 <= line['h'] <= 38

    for i in range(1, len(rows)-1):
        if not formula(rows[i]) or formula(rows[i-1]):
            continue
        stop = i+1
        while stop < len(rows) and formula(rows[stop]):
            stop += 1
        if stop == len(rows) or stop-i > 2:
            continue
        block = rows[i:stop]
        line, a, _, _ = block[0]
        b = block[-1][2]
        if any(l['col'] != line['col'] for l,_,_,_ in rows[i-1:stop+1]):
            continue
        before = assign.get(a-1)
        if not before or any(assign.get(j) for j in range(a,b)):
            continue
        # A following short "wherein" clause may have merged words. Verify
        # the entire intervening prose against the next independent match.
        bound = next((j for j in range(b, min(len(widths), b+13)) if assign.get(j)), None)
        if bound is None or (bound != b and (not match_tail or len(block) != 2)):
            continue
        start,end = before[1],assign[bound][0]
        if not 0 < end-start <= 500:
            continue
        source = text[start:end]
        parts = list(pattern.finditer(source))
        if (len(parts) != len(block) or source[:parts[0].start()].strip()
                or len(parts) == 2 and (source[parts[0].end():parts[1].start()].strip()
                    or int(parts[1][2][1:-1]) != int(parts[0][2][1:-1])+1)):
            continue
        if bound == b:
            if source[parts[-1].end():].strip():
                continue
        elif not match_tail(b, bound, start+parts[-1].end(), end):
            continue
        for part,(_,j,_,_) in zip(parts,block):
            compact = ''.join(part[1].split())
            if abs(width(part[2])-widths[j+1])>3 or abs(width(compact)-widths[j])>.08*widths[j]:
                break
        else:
            for part,(l,_,_,_) in zip(parts,block):
                column = columns[l['col']]
                center = column.height-l['y']-(l['h']+1)/2
                lower = l['line']//5*5
                if all(k in column.ticks and
                       abs(center-column.ticks[k]-(l['line']-k)*column.pitch) <= .4*column.pitch
                       for k in (lower,lower+5)):
                    yield l, (start+part.start(1),start+part.end(2))


def table_starts(text, layout, rows, widths, columns, width, assign, rules):
    """Require six ordered rows and an actual gutter mark at the first row."""
    candidates = []
    for rule in rules:
        body = rows[rule+1:rule+7]
        if len(body) != 6:
            continue
        first, left, _, _ = body[0]
        col = first['col']
        if (col != rows[rule][0]['col'] or
                any(l['col'] != col or not 16 <= l['h'] <= 29 or b-a < 4 for l,a,b,_ in body)):
            continue
        column = columns[col]
        tick = column.ticks.get(first['line'])
        centers = [column.height-l['y']-(l['h']+1)/2 for l,_,_,_ in body]
        if (tick is None or abs(centers[0]-tick) > .35*column.pitch
                or abs(centers[1]-tick) < abs(centers[0]-tick)+3
                or any(not 27 <= b-a <= 39 for a,b in zip(centers, centers[1:]))):
            continue
        right = body[-1][2]
        if right-left < 30:
            continue
        matches = _matching_tables(text, layout, body, widths, width, assign, prefix=True)
        if len(matches) == 1:
            candidates.append((first, matches[0][0]))
    for line, span in candidates:
        if sum(other == span for _,other in candidates) == 1:
            yield line, span

def numeric_table_ticks(text, layout, rows, widths, columns, width, assign):
    """Check a distinctive seven-row window in a dense or continued table."""
    if not layout.tables:
        return
    candidates = []
    for i in range(1,len(rows)-5):
        line, a, b, _ = rows[i]
        column = columns[line['col']]
        tick = column.ticks.get(line['line'])
        if tick is None or any(assign.get(j) for j in range(a,b)):
            continue
        body = rows[i-1:i+6]
        if any(l['col'] != line['col'] or not 16 <= l['h'] <= 29 or end-start < 3
               for l,start,end,_ in body):
            continue
        centers = [column.height-l['y']-(l['h']+1)/2 for l,_,_,_ in body]
        distance = abs(centers[1]-tick)
        if (distance > .35*column.pitch or
                any(not 27 <= y-x <= 39 for x,y in zip(centers,centers[1:])) or
                any(abs(y-tick) < distance+4 for y in (centers[0],centers[2]))):
            continue
        left,right = body[0][1],body[-1][2]
        if right-left < 26:
            continue
        before = next((assign[j][1] for j in range(left-1,max(-1,left-300),-1) if assign.get(j)), None)
        after = next((assign[j][0] for j in range(right,right+300) if assign.get(j)), None)
        if before is None or after is None:
            continue
        matches = []
        for table in layout.tables:
            for j in range(len(table)-6):
                window = table[j:j+7]
                if window[0][0] < before or window[-1][1] > after:
                    continue
                for (start,end),(_,x,y,_) in zip(window,body):
                    words = layout.row_words(text, start, end)
                    if (len(words) != y-x or not any(ch.isdigit() for ch in text[start:end])
                            or any(abs(width(w)-v) > max(5,.05*v) for w,v in zip(words,widths[x:y]))):
                        break
                else:
                    matches.append(window[1])
        if len(matches) == 1:
            candidates.append((line,matches[0]))
    for line, span in candidates:
        if sum(other == span for _,other in candidates) == 1:
            yield line, span
