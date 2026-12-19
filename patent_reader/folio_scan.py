"""Folio build-scan-map.py, adapted for supported native-size USPTO scans.

Measure ink only. All words and UTF-16 offsets come from structured HTML.
See FOLIO.md for provenance, limitations and the coordinate conversion.
"""
from bisect import bisect_left
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import re

import numpy as np
from PIL import Image, ImageFont
from scipy.spatial import cKDTree

from .folio_fonts import italic_for
from .folio_layout import Layout, equation_matches, measure, numeric_table_ticks, table_matches
from .folio_headers import COLUMN_SHIFT, LEGACY_SIZE, Sheet
from .folio_verify import Band, Column, local_matches, verify


def region_tolerance(value: str, count: int, measured: float) -> int:
    """Pixel allowance only for complete, anchor-bounded interval plans."""
    # A long compound accumulates glyph rounding across both parts. A
    # letter with a numeric suffix may print with a smaller subscript.
    if count == 1 and measured >= 200 and re.search(r'[A-Za-z]-[A-Za-z]', value):
        return 6
    if count == 2 and re.search(r' [A-Za-z][0-9]$', value):
        return 7
    if count == 1 and len(value) >= 12 and value.isalpha():
        return 6
    return min(10, 4 + count + int(count >= 4))


def claim_windows(scan: np.ndarray, source: np.ndarray, compact: bool) -> list[tuple[int, int]]:
    """Unique long width runs inside a pair of established claim matches."""
    size = 14
    if min(len(scan),len(source)) < size:
        return []
    # Older paper type has variable stroke loss near word boundaries.
    offsets = (0, -3) if compact else (0,)
    candidates = set()
    windows = np.lib.stride_tricks.sliding_window_view(source, size)
    for i, row in enumerate(np.lib.stride_tricks.sliding_window_view(scan, size)):
        if np.ptp(row) < 65:
            continue
        for offset in offsets:
            delta = np.abs(windows - row + offset)
            for j in np.flatnonzero((delta.max(axis=1) <= 5) & (delta.mean(axis=1) <= 2.5)):
                candidates.add((i,int(j)))
    forward, reverse = {}, {}
    for i,j in candidates:
        for t in range(size):
            forward.setdefault(i+t,set()).add(j+t)
            reverse.setdefault(j+t,set()).add(i+t)
    pairs = sorted((i,j) for i,j in candidates
                   if all(len(forward[i+t]) == len(reverse[j+t]) == 1 for t in range(size)))
    result = sorted({(i+t,j+t) for i,j in pairs for t in range(size)})
    if any(b <= a for (_,a),(_,b) in zip(result,result[1:])):
        return []
    return result


def paper_grid(ticks: list[tuple[int, float]], origin: float) -> tuple[list[tuple[int, float]], float, float] | None:
    """Fit consecutive observed marks on a shifted paper page.

    A full-width listing can precede two-column text. In that case require
    a long uninterrupted suffix after a clear break, ending at marker 65.
    """
    if len(ticks) < 2:
        return None
    start = len(ticks)-1
    while start and ticks[start-1][0]+5 == ticks[start][0]:
        start -= 1
    if start or ticks[0][0] != 5:
        if (len(ticks)-start < 6 or ticks[-1][0] != 65 or
                (start and ticks[start][1]-ticks[start-1][1] < 400)):
            return None
        ticks = ticks[start:]
    pitch, zero = np.polyfit(*zip(*ticks), 1)
    if not (40.0 <= pitch <= 42.6 and -1 <= zero-origin <= 27):
        return None
    if pitch < 40.5 and (len(ticks) != 13 or max(abs(zero+pitch*n-m) for n,m in ticks) > 5):
        return None
    if max(abs(zero+pitch*n-m) for n,m in ticks) > 7:
        return None
    return ticks, float(pitch), float(zero)


def short_grid(ticks: list[tuple[int, float]], prior: Column, bottom: int) -> tuple[float, float] | None:
    """Validate a truncated gutter against the preceding full body sheet."""
    if not 1 <= len(ticks) < 5 or len(prior.ticks) < 5:
        return None
    if [n for n, _ in ticks] != list(range(5, 5*len(ticks)+1, 5)):
        return None
    if any(abs(y - (prior.zero + prior.pitch*n)) > 2 for n, y in ticks):
        return None
    # Reject a damaged gutter on a long page, or marks below the text.
    last = ticks[-1][1]
    if not last - prior.pitch <= bottom <= last + 6*prior.pitch:
        return None
    return prior.pitch, prior.zero


def straighten(image: Image.Image, centers: tuple[int, int, int, int]) -> np.ndarray:
    """Measure in a level frame, retaining the inverse for PDF overlays."""
    u, v, r, s = centers
    skew = (s-v)/(r-u)
    transform = (1, -skew, skew*(v+s)/2, skew, 1, -skew*(u+r)/2)
    level = image.transform(image.size, Image.Transform.AFFINE, transform, fillcolor=1)
    # Discard isolated specks in the measurement copy only.
    from scipy.ndimage import label
    components, _ = label(~np.asarray(level))
    sizes = np.bincount(components.ravel())
    sizes[0] = 0
    return sizes[components] >= 8


def restore_box(line: dict, centers: tuple[int, int, int, int]) -> None:
    u, v, r, s = centers
    skew = (s-v)/(r-u)
    line['x'] += round(-skew*(3408-line['y']-line['h']/2-(v+s)/2))
    line['y'] -= round(skew*(line['x']+line['w']/2-(u+r)/2))


# US7417077B2, PDF p. 7, right column. Visually checked against ticks
# 30–35, 45–50 and 55–60. Values are measured boxes and literal text
# offsets, including the break inside "substitute" between rows 58 and 59.
_REVIEWED_ROWS = {
    (7, 4, 32, 1301, 1625, 893, 34): (13471, 13527),
    (7, 4, 49, 1338, 923, 860, 34): (14339, 14392),
    (7, 4, 58, 1338, 547, 859, 34): (14700, 14756),
    (7, 4, 59, 1300, 505, 898, 34): (14756, 14813),
}


def reviewed_rows(edition: str, sheet: Sheet, image: Image.Image, text: str) -> dict:
    # Compare decoded page pixels so a regenerated PDF timestamp is immaterial.
    if (edition == 'US7417077B2' and sheet.page == 7 and sheet.left == 3
            and image.size == (2560, 3300) and image.mode == '1'
            and sha256(image.tobytes()).hexdigest() == '58e65006f4faecf1fc88da5773208f5c39ad73ddc600c952cac9cf8ddb49f154'
            and sha256(text.encode()).hexdigest() == 'a3193fec7b7cca0b98692ef35404dc21b89b9c2315c71fd4b5202c08d74dde7b'):
        return _REVIEWED_ROWS
    return {}


def align(sheets: list[Sheet], text: str, font_path: Path, layout: Layout | None = None,
          *, edition: str = '') -> dict | None:
    layout = layout or Layout()
    italic_path = italic_for(font_path)
    italic = measure(italic_path, 37) if layout.italics and italic_path.is_file() else None
    legacy = bool(sheets and sheets[0].size == LEGACY_SIZE)
    fine_font = ImageFont.truetype(str(font_path), 74) if legacy else None
    # A narrow column pair on paper scans uses wider printed letterforms.
    # Source offsets stay literal even when a claim clause follows a colon
    # without whitespace in the structured source.
    paper = bool(sheets and all(s.centers for s in sheets))
    spacing = np.median([s.centers[2]-s.centers[0] for s in sheets]) if paper else None
    compact = paper and spacing < 960
    scale = 1
    if compact:
        scale = 1.05 if spacing < 948 else 1.06
    tokens = list(re.finditer(r'\S+?(?<=:)(?=[a-z])|\S+' if paper else r'\S+', text))
    font = ImageFont.truetype(str(font_path), 37)
    @lru_cache(None)
    def width(word):
        # Straight apostrophes in external XML often print as typographic marks.
        word=word.replace("'", "’")
        box = font.getmask(word).getbbox()
        return round((box[2] - box[0])*scale) if box else 0

    def bands(profile, merge_gap):
        occupied = np.flatnonzero(profile)
        if not occupied.size:
            return []
        split = np.flatnonzero(np.diff(occupied) > merge_gap + 1)
        return list(zip(occupied[np.r_[0, split+1]], occupied[np.r_[split, len(occupied)-1]]+1))

    rows, widths, coords = [], [], {}
    blank_slots = set()
    reviewed = {}
    columns: dict[int, Column] = {}
    for sheet in sheets:
        pg = sheet.page
        shift = COLUMN_SHIFT[sheet.size]
        height = sheet.size[1]
        with Image.open(sheet.path) as image:
            if image.size != sheet.size or image.mode!='1':
                raise ValueError('Unreviewed scan geometry')
            reviewed.update(reviewed_rows(edition, sheet, image, text))
            ink = straighten(image, sheet.centers) if sheet.centers else ~np.asarray(image)
        if sheet.centers:
            u, v, r, s = sheet.centers
            gutter = (u+r)//2
            origin = (v+s)/2
            ticks = []
            for top, bottom in bands(ink[:,gutter-18:gutter+18].sum(axis=1)>1, 4):
                mid = float(top+bottom-1)/2
                number = round((mid-origin-10)/206)*5
                if 5 <= number <= 65 and 16 <= bottom-top <= 30 and abs(mid-origin-10-number*41.2)<82:
                    ticks.append((number, mid))
            grid = paper_grid(ticks, origin)
            if grid is None:
                continue
            ticks, pitch, zero = grid
            local_grid = (ticks[0][0] != 5 or pitch > 41.8 or
                          max(abs(zero+pitch*k-m) for k,m in ticks) > 5)
            if len(ticks)<5 and (sheet != sheets[-1] or sheet.left-1 not in columns
                                 or ink[round(ticks[-1][1]+6*pitch):3150, u-465:r+465].sum(axis=1).max()>12):
                continue
            windows = [(u-465,gutter-23), (gutter+23,r+465)]
            start = int(origin+25)
        else:
            # A five-line numeral is centered at y=534, repeating at 208 px.
            # Fit each page using observed gutter marks; reject inconsistent pages.
            ticks=[]
            for top, bottom in bands(ink[:,1240+shift:1290+shift].any(axis=1), 4):
                mid=(top+bottom-1)/2
                number=round((mid-326.5)/208)*5
                if 5<=number<=65 and 13<=bottom-top<=23 and abs(mid-(326.5+number*41.6))<3:
                    ticks.append((number,mid))
            if len(ticks) < 5:
                if sheet != sheets[-1] or sheet.left-1 not in columns:
                    continue
                occupied = np.flatnonzero(ink[343:3150,295+shift:2220+shift].any(axis=1))
                grid = short_grid(ticks, columns[sheet.left-1], int(occupied[-1])+343 if occupied.size else 0)
                if grid is None:
                    continue
                pitch, zero = grid
            else:
                pitch,zero=np.polyfit(*zip(*ticks),1)
            if abs(pitch-41.6)>.3 or max(abs(zero+pitch*n-m) for n,m in ticks)>2:
                continue
            windows = [(295+shift,1227+shift),(1295+shift,2220+shift)]
            start = 343
        for side,(x0,x1) in enumerate(windows):
            col=sheet.left+side
            body=ink[start:3150,x0:x1]
            for n in range(1,68):
                center=zero+pitch*n
                if not ink[round(center-pitch*.40):round(center+pitch*.40),x0:x1].any():
                    blank_slots.add((col,n))
            # Dots in an otherwise short lowercase row can form a detached band.
            # Rejoin only vertically adjoining components occupying the same x
            # coordinates with the following stem, inside normal row height.
            # Three clear pixel rows can separate consecutive lines on older sheets.
            groups=(bands(body.sum(axis=1)>3, 0) if sheet.centers else
                    bands(body.any(axis=1), 2 if legacy else 3))
            merged=[]
            for a,b in groups:
                if merged:
                    c,d=merged[-1]
                    if sheet.centers and a-d<=3 and b-c<=38:
                        merged[-1]=(c,b)
                        continue
                    if d-c<=9 and 0<a-d<=13 and b-c<=38 and (body[c:d].any(axis=0)&body[a:b].any(axis=0)).any():
                        merged[-1]=(c,b)
                        continue
                merged.append((a,b))
            physical = [Band(int(a+start), int(b+start)) for a,b in merged]
            columns[col] = Column(physical, dict(ticks), float(pitch), float(zero), height, bool(sheet.centers))
            local = local_matches(columns[col])
            for row_index, band in enumerate(physical):
                top,bottom=band.top,band.bottom
                position=(top+16-zero)/pitch
                if sheet.centers and local_grid:
                    # Use the nearest measured marker to handle paper stretch.
                    mark, y = min(ticks, key=lambda item: abs(item[1]-band.center))
                    position = mark+(band.center-y)/pitch
                    if position < ticks[0][0]-5:
                        continue
                n=round(position)
                if n<1 or n>67:continue
                profile=ink[top:bottom,x0:x1].sum(axis=0) >= (3 if sheet.centers else 1)
                pieces=bands(profile,7)
                # Tight justification can fuse most of a line. Split only
                # unusually wide clusters, still requiring the width solver.
                if any(b-a >= 400 for a,b in pieces):
                    pieces=bands(profile,5)
                if not pieces:continue
                x=x0+int(pieces[0][0])
                right=x0+int(pieces[-1][1])
                line=dict(page=pg,col=col,line=n,x=x,y=height-bottom,
                          w=right-x,h=bottom-top,status='unresolved')
                # Treat collisions, off-grid baselines, and non-body graphics as uncertain.
                # A second path accepts a consistent five-row run only if
                # both measured gutter markers support the same row number.
                reliable = band.regular and (abs(position-n)<.38 or local.get(row_index)==n)
                coords.setdefault((col,n),[]).append(line)
                begin=len(widths)
                widths.extend(int(b-a) for a,b in pieces)
                rows.append((line, begin, len(widths), reliable))

    src=np.asarray([width(t.group()) for t in tokens],dtype=float)
    scan=np.asarray(widths,dtype=float)
    k=7
    if min(len(src),len(scan)) < k+1: return None
    source_windows=np.lib.stride_tricks.sliding_window_view(src,k)
    scan_windows=np.lib.stride_tricks.sliding_window_view(scan,k)
    # Unique in both directions. Nearby but non-identical shape sequences must
    # also be well separated. Widths alone never identify an isolated word.
    source_tree=cKDTree(source_windows)
    scan_tree=cKDTree(scan_windows)
    d, candidates=source_tree.query(scan_windows, k=2, p=np.inf, workers=4)
    rd, reverse=scan_tree.query(source_windows, k=2, p=np.inf, workers=4)
    idx=np.arange(len(scan_windows))
    good=(d[:,0]<=4)&(d[:,1]>7)&(reverse[candidates[:,0],0]==idx)&(rd[candidates[:,0],1]>7)
    anchors=[(int(i),int(candidates[i,0])) for i in np.flatnonzero(good)]
    # A spurious isolated width match must not invalidate thousands of ordered
    # anchors. Select the longest increasing sequence, then require each anchor
    # to have nearby independent support with exactly the same word-index shift.
    tails, indices, previous = [], [], []
    for i,(p,s) in enumerate(anchors):
        j = bisect_left(tails,s)
        previous.append(indices[j-1] if j else -1)
        if j==len(tails):
            tails.append(s)
            indices.append(i)
        else:
            tails[j], indices[j] = s, i
    chain=[]
    if not indices: return None
    i=indices[-1]
    while i>=0:
        chain.append(anchors[i])
        i=previous[i]
    chain.reverse()
    anchors=[a for i,a in enumerate(chain)
             if any(abs(a[0]-b[0])<=16 and a[0]-b[0]==a[1]-b[1] and a!=b
                    for b in chain[max(0,i-12):i+13])]
    assign={}
    line_ends={b-1 for _,a,b,_ in rows}
    def bridge_break(left, ss, q, v):
        # One extra printed region can be a word split over two baselines.
        # Accept only a unique partition, with every other word in the interval
        # also fitting its expected width. Keep source-character split offsets.
        if q-left != v-ss+1 or q-left>64:
            return None
        solutions=[]
        for i in range(left,q-1):
            if i not in line_ends:continue
            j=ss+i-left
            if np.any(np.abs(scan[left:i]-src[ss:j])>4) or np.any(np.abs(scan[i+2:q]-src[j+1:v])>4):
                continue
            word=tokens[j].group()
            for cut in range(1,len(word)):
                first=word[:cut]
                printed=first if first.endswith('-') else first+'-'
                if abs(width(printed)-scan[i])<=4 and abs(width(word[cut:])-scan[i+1])<=4:
                    solutions.append((i,j,tokens[j].start()+cut))
        return solutions[0] if len(solutions)==1 else None
    def map_word(i,j):
        assign[i]=(tokens[j].start(),tokens[j].end())
    for p,s in anchors:
        for t in range(k):map_word(p+t,s+t)
    for (p,s),(q,v) in zip(anchors,anchors[1:]):
        left,ss=p+k,s+k
        if left>=q:continue
        if q-left==v-ss and np.all(np.abs(scan[left:q]-src[ss:v])<=5):
            for i in range(left,q):map_word(i,ss+i-left)
            continue
        split=bridge_break(left,ss,q,v)
        if split:
            i,j,cut=split
            for t in range(left,i):map_word(t,ss+t-left)
            assign[i]=(tokens[j].start(),cut)
            assign[i+1]=(cut,tokens[j].end())
            for t in range(i+2,q):map_word(t,j+t-i-1)
            continue
        # Anchor-bounded fragments at each edge, stopping before any mismatch.
        # Short isolated agreements could be coincidental; require at least k
        # overlapping known/verified word widths on the same side.
        for start,source,step,count in [(left,ss,1,min(q-left,v-ss)),(q-1,v-1,-1,min(q-left,v-ss))]:
            for t in range(count):
                i,j=start+step*t,source+step*t
                if abs(scan[i]-src[j]) > (5 if compact and src[j] >= 130 else 4):break
                if i in assign and assign[i]!=(tokens[j].start(),tokens[j].end()):
                    assign[i]=None
                    break
                assign[i]=(tokens[j].start(),tokens[j].end())
    # Align complete intervals between two independent surrounding text anchors.
    # A measured region may contain several tightly spaced words (notably "of the").
    # Keep every feasible partition, including discretionary word breaks across
    # consecutive printed lines. Assign a character span only when all complete
    # solutions give that region the same external offsets.
    token_begin={t.start():j for j,t in enumerate(tokens)}
    token_end={t.end():j+1 for j,t in enumerate(tokens)}
    row_for_region={}
    for row_id,(_,a,b,_) in enumerate(rows):
        for i in range(a,b):
            row_for_region[i]=row_id

    def adjacent_break(i):
        a=row_for_region[i]
        b=row_for_region.get(i+1)
        if b!=a+1:return False
        left,right=rows[a][0],rows[b][0]
        step = left['y']-right['y']
        return (left['col']==right['col'] and (right['line']==left['line']+1 or
                (right['line']==left['line']+2 and .85 <= step/columns[left['col']].pitch <= 1.15)) or
                right['col']==left['col']+1 and right['line']==1)

    @lru_cache(None)
    def print_widths(value):
        # Numeric figure labels can straddle XML inline style boundaries;
        # the external text inserts spaces where bold numbers and italic letter
        # suffixes touch in print. Retain the original offsets for both forms.
        compact=re.sub(r'(?<=\d)\s+(?=[a-z]\b|[.,)])','',value)
        options = [width(value)]
        if compact != value:
            options.append(width(compact))
        # Older typography can join ff or accumulate integer glyph rounding.
        # Try alternative measurements only within bounded interval plans.
        if paper and re.fullmatch(r'\d[+-]', value):
            # Mathematical signs in metal type can occupy a full em.
            options.append(width(value[0]) + round(30*scale))
        if legacy and 'ff' in value:
            options.append(width(value.replace('ff', 'ﬀ')))
        if fine_font and len(value) >= 10 and value.isalpha():
            box = fine_font.getmask(value).getbbox()
            options.append(scale*(box[2]-box[0])/2)
        return tuple(options)

    def fits(value,measured,tolerance):
        return any(abs(w-measured)<=tolerance for w in print_widths(value))

    def interval_plans(a,b,j0,j1,limit):
        if not (0 < b-a <= limit and 0 < j1-j0 <= limit+40): return ()
        @lru_cache(None)
        def walk(i,j):
            if i==b or j==j1:return [()] if (i,j)==(b,j1) else []
            choices=[]
            # Geometrically merged words. Check the full ink extent against
            # the joined, source-supplied words; interword gaps are included.
            for count in range(1,min(6,j1-j)+1):
                first,last=tokens[j].start(),tokens[j+count-1].end()
                value=' '.join(text[first:last].split())
                delta=min(print_widths(value))-scan[i]
                styled = count == 1 and italic and (first,last) in layout.italics and abs(italic(value)-scan[i])<=4
                if count == 2 and italic and (tokens[j+1].start(), last) in layout.italics:
                    # A short regular prefix may touch the first italic word.
                    joined = width(tokens[j].group()) + italic(tokens[j+1].group())
                    styled = 0 <= scan[i]-joined <= 7
                if not styled and delta>max(7,3*count):break
                if styled or fits(value,scan[i],region_tolerance(value, count, scan[i])):
                    choices.append((1,count,((first,last),)))
            # A list marker can split into the numeral and its period.
            marker = tokens[j]
            if (i+1 < b and i == rows[row_for_region[i]][1] and i not in line_ends
                    and re.fullmatch(r'\d{1,2}\.', marker.group())
                    and fits(marker.group()[:-1], scan[i], 3) and fits('.', scan[i+1], 1)):
                dot = marker.end()-1
                choices.append((2, 1, ((marker.start(), dot), (dot, marker.end()))))
            if i+1<b and adjacent_break(i):
                # A broken token can share a region with complete adjacent
                # words, e.g. a single measured "other meta-" then "data.".
                for h in range(j,min(j1,j+4)):
                    prefix_words=' '.join(t.group() for t in tokens[j:h])
                    if prefix_words and width(prefix_words)>=scan[i]:break
                    token=tokens[h]
                    word=token.group()
                    for cut in range(1,len(word)):
                        first=(prefix_words+' '+word[:cut]).strip()
                        printed=first if first.endswith('-') else first+'-'
                        if not fits(printed,scan[i],4) and not fits(first,scan[i],4):continue
                        for endword in range(h,min(j1,h+4)):
                            second=' '.join([word[cut:]]+[t.group() for t in tokens[h+1:endword+1]])
                            if fits(second,scan[i+1],4):
                                end=token.start()+cut
                                choices.append((2,endword-j+1,((tokens[j].start(),end),(end,tokens[endword].end()))))
                            if min(print_widths(second))-scan[i+1]>4:break
            solutions=[]
            for di,dj,matches in choices:
                for tail in walk(i+di,j+dj):
                    solutions.append(matches+tail)
                    if len(solutions)>32: raise OverflowError
            return solutions
        try:return walk(a,j0)
        except OverflowError:return ()

    def complete_interval(a,b,j0,j1,limit=180):
        plans=interval_plans(a,b,j0,j1,limit)
        if not plans:return False
        for offset,versions in enumerate(zip(*plans)):
            if len(set(versions))==1: assign[a+offset]=versions[0]
            else: assign.pop(a+offset,None)
        return True

    # Solve anchored gaps before relying on any short edge extension. Then
    # recover independently bounded subintervals within otherwise damaged runs.
    for (p,s),(q,v) in zip(anchors,anchors[1:]):
        if p+k<q:complete_interval(p+k,q,s+k,v)
    matched=sorted(i for i,span in assign.items() if span)
    for p,q in zip(matched,matched[1:]):
        if q<=p+1:continue
        j0,j1=token_end.get(assign[p][1]),token_begin.get(assign[q][0])
        if j0 is not None and j1 is not None:complete_interval(p+1,q,j0,j1)

    # A repeated final claim can leave no unique anchor on its far side.
    # Continue only from the last paired anchor, with two whole windows
    # of consecutive, tightly matching widths. Stop at the first mismatch.
    if (anchors and layout.claims_start is not None
            and tokens[anchors[-1][1]+k-1].start() >= layout.claims_start):
        p,s = anchors[-1]
        tail = []
        for i,j in zip(range(p+k,min(len(scan),p+k+64)),range(s+k,len(src))):
            if abs(scan[i]-src[j])>3 or rows[row_for_region[i]][0]['col'] != rows[row_for_region[p+k-1]][0]['col']:
                break
            tail.append((i,j))
        if len(tail) >= 2*k:
            for i,j in tail:
                map_word(i,j)

    # Repeated claims can be unique within an already bounded gap.
    if layout.claims_start is not None:
        matched = sorted(i for i,span in assign.items() if span)
        for p,q in zip(matched,matched[1:]):
            if not 14 <= q-p-1 <= 700 or assign[q][0] <= layout.claims_start:
                continue
            j0,j1 = token_end.get(assign[p][1]),token_begin.get(assign[q][0])
            if j0 is not None and assign[p][1] < layout.claims_start:
                j0 = max(j0, next((j for j,t in enumerate(tokens)
                                    if t.start() >= layout.claims_start), len(tokens)))
            if j0 is None or j1 is None or not 14 <= j1-j0 <= 850:
                continue
            local = claim_windows(scan[p+1:q], src[j0:j1], compact)
            if not local:
                continue
            for i,j in local:
                map_word(p+1+i,j0+j)
            edges = [(p+1+i,j0+j) for i,j in local] + [(q,j1)]
            if assign[p][1] >= layout.claims_start:
                edges.insert(0, (p,j0-1))
            for (left,start),(right,end) in zip(edges,edges[1:]):
                if right-left>1:
                    complete_interval(left+1,right,start+1,end)

        # A fused region in the middle of a matched row can keep its
        # prefix from aligning. Require a unique fit back to the row start.
        for line,a,b,_ in rows:
            if b-a < 8 or a in assign or not all(assign.get(i) for i in range(b-4,b)):
                continue
            mid = next(i for i in range(a,b) if assign.get(i))
            if mid-a < 4 or assign[mid][0] < layout.claims_start:
                continue
            j1 = token_begin.get(assign[mid][0])
            if j1 is None:
                continue
            prev = next((assign[i][1] for i in range(a-1,max(a-60,-1),-1) if assign.get(i)), None)
            if prev is None:
                continue
            choices = []
            for j0 in range(max(0,j1-(mid-a)-4),j1-(mid-a)+1):
                if tokens[j0].start() < max(prev, layout.claims_start):
                    continue
                choices.extend(interval_plans(a,mid,j0,j1,20))
            if len(choices) == 1:
                for i,span in enumerate(choices[0],a):
                    assign[i] = span

    small = measure(font_path, 28)
    special = {}
    for line,span in table_matches(text,layout,rows,widths,columns,small,assign):
        special[line['col'],line['line']] = ('table',span)
    tick_rows = {}
    for line,span in numeric_table_ticks(text,layout,rows,widths,columns,small,assign):
        key = (line['col'],line['line'])
        if key not in special:
            tick_rows[key] = line
            special[key] = ('table',span)

    def match_tail(a,b,start,end):
        j0 = token_begin.get(start + len(text[start:end])-len(text[start:end].lstrip()))
        j1 = token_begin.get(end)
        return (j0 is not None and j1 is not None and j1-j0 >= 3
                and len(interval_plans(a,b,j0,j1,12)) == 1)

    for line,span in equation_matches(text,rows,widths,assign,small,columns,match_tail):
        special[line['col'],line['line']] = ('equation',span)

    # Five small stars at the end of the final column provide a physical
    # boundary independent of word uniqueness in repeated claim language.
    if layout.claims_start is not None and len(rows) >= 2:
        end_row, stop, end, _ = rows[-1]
        if (end_row['page'] == sheets[-1].page and end_row['h'] <= 16
                and end-stop == 5 and all(11 <= w <= 15 for w in widths[stop:end])
                and rows[-2][0]['col'] == end_row['col']):
            suffix = []
            for i,j in zip(range(stop-1, max(-1,stop-221), -1), range(len(tokens)-1,-1,-1)):
                if (i in assign or tokens[j].start() < layout.claims_start or
                        rows[row_for_region[i]][0]['col'] != end_row['col'] or
                        abs(scan[i]-src[j]) > 4):
                    break
                suffix.append((i,j))
            # Solve the remaining interval only from an existing claim match.
            a = suffix[-1][0] if len(suffix) >= 2*k else stop
            j1 = suffix[-1][1] if a < stop else len(tokens)
            last = next((i for i in range(a-1,max(-1,a-241),-1) if i in assign), None)
            if last is not None and assign[last] and assign[last][0] >= layout.claims_start:
                j0 = token_end.get(assign[last][1])
                if (j0 is not None and a-last > 2*k
                        and complete_interval(last+1, a, j0, j1, limit=240) and a < stop):
                    for i,j in suffix:
                        map_word(i,j)

    # Mapping is accepted only for complete physical rows with a consecutive run
    # of source words. Offsets in the browser count UTF-16 code units.
    offsets=np.r_[0,np.cumsum([2 if ord(c)>65535 else 1 for c in text])]
    ranges=[]
    for line,a,b,reliable in rows:
        group=coords[line['col'],line['line']]
        if not 14 <= line["h"] <= 38:
            continue
        chosen = tick_rows.get((line['col'],line['line']))
        if chosen is not None and chosen is not line:
            continue
        if chosen is line and len(group) == 2:
            group[:] = [line]
        if len(group) != 1:
            # A horizontal rule can round to the same slot as the first
            # table row. Only discard the rule when the row is verified.
            if ((line['col'], line['line']) not in special or
                    special[line['col'], line['line']][0] != 'table' or len(group) != 2
                    or not any(r['h'] <= 7 and r['w'] >= 850 for r in group)):
                continue
            if any(assign.get(i) for i in range(a,b)):
                continue
            group[:] = [line]
        words=[assign.get(i) for i in range(a,b)]
        if (line['col'],line['line']) in special and not any(words):
            kind,span = special[line['col'],line['line']]
            words = [span]
            line.update(status='approximate',reason=kind)
        elif not all(words):
            # Never override competing word matches or bypass the grid,
            # overlap, blank-slot and margin checks below.
            span = reviewed.get(tuple(line[k] for k in ('page','col','line','x','y','w','h')))
            if not reliable or not span or any(w and not (span[0] <= w[0] < w[1] <= span[1]) for w in words):
                continue
            words = [span]
        if any(r[0]<l[1] or text[l[1]:r[0]].strip() for l,r in zip(words,words[1:])):continue
        if line['status'] != 'approximate':
            line['status']='mapped' if reliable else 'candidate'
        ranges.append(dict(start=int(offsets[words[0][0]]),end=int(offsets[words[-1][1]]),
                           page=line['page'],col=line['col'],line=line['line']))
    # Remove ranges that overlap or run backwards relative to any other range.
    if not ranges: return None
    ends=np.array([r['end'] for r in ranges])
    starts=np.array([r['start'] for r in ranges])
    good=(starts>=np.r_[0,np.maximum.accumulate(ends)[:-1]])&(ends<=np.r_[np.minimum.accumulate(starts[::-1])[::-1][1:],len(text.encode('utf-16-le'))//2])
    for r,ok in zip(ranges,good):
        if not ok:coords[(r['col'],r['line'])][0]['status']='unresolved'
    ranges=[r for r,ok in zip(ranges,good) if ok]
    lines=[]
    page_for = {col: sheet.page for sheet in sheets for col in (sheet.left, sheet.left+1)}
    for col, page in page_for.items():
        for n in range(1,68):
            row=coords.get((col,n))
            lines.append(row[0] if row else dict(page=page,col=col,line=n,status='unresolved'))
    text16=text.encode('utf-16-le')
    ranges = verify(lines, ranges, columns, text16)
    # A true geometric blank can participate in an inclusive range if both
    # bordering full rows agree there are no omitted substantive source characters.
    by_coordinate={(r['col'],r['line']):r for r in ranges}
    i=0
    while i<len(lines):
        if 'reason' in lines[i] or (lines[i]['col'],lines[i]['line']) not in blank_slots or lines[i].get('w') is not None:
            i+=1
            continue
        j=i
        while j<len(lines) and 'reason' not in lines[j] and lines[j]['col']==lines[i]['col'] and (lines[j]['col'],lines[j]['line']) in blank_slots and lines[j].get('w') is None:
            j+=1
        prev=by_coordinate.get((lines[i]['col'],lines[i]['line']-1))
        following=by_coordinate.get((lines[i]['col'],lines[j-1]['line']+1))
        if prev and following and not text16[2*prev['end']:2*following['start']].decode('utf-16-le').strip():
            for blank in lines[i:j]:blank['status']='blank'
        i=j
    transforms = {s.page:s.centers for s in sheets if s.centers}
    for line in lines:
        if line['page'] in transforms and 'y' in line:
            restore_box(line, transforms[line['page']])
    return dict(ranges=ranges, lines=lines)
