// Coordinates use the original PDF coordinate system (origin at bottom left).
// Each item's y is the text baseline. Each external offset is a DOM UTF-16 offset.
const center = item => item.x + item.w / 2;
const median = numbers => {
  const values = numbers.slice().sort((a, b) => a - b);
  const i = Math.floor(values.length / 2);
  return values.length % 2 ? values[i] : (values[i - 1] + values[i]) / 2;
};

function gridFor(page) {
  const { width, height } = page;
  const items = page.items.filter(i => i.str?.trim() && Number.isFinite(i.x + i.y + i.w));
  const candidates = items.filter(i => {
    const x = center(i) / width;
    return x > .43 && x < .57 && /^\s*(?:[1-9]\d?|1\d\d)\s*$/.test(i.str) && +i.str % 5 === 0;
  });
  // A printed tick sequence has nearly constant pitch and a common horizontal
  // position. Body numerals and numbers in drawings cannot set the calibration.
  let best = [];
  if (candidates.length > 240) return null;
  for (const a of candidates) {
    for (const b of candidates) {
      if (+b.str <= +a.str || Math.abs(center(b) - center(a)) > width * .013) continue;
      const pitch = (a.y - b.y) / (+b.str - +a.str);
      if (pitch < height * .007 || pitch > height * .03) continue;
      const zero = a.y + +a.str * pitch;
      if (zero < height * .68 || zero > height * .98) continue;
      const inliers = new Map();
      for (const c of candidates) {
        if (Math.abs(center(c) - center(a)) > width * .013) continue;
        const error = Math.abs(c.y - (zero - pitch * +c.str));
        if (error < pitch * .39 && (!inliers.has(+c.str) || error < inliers.get(+c.str).error)) {
          inliers.set(+c.str, { item: c, error });
        }
      }
      if (inliers.size > best.length) best = Array.from(inliers.values(), v => v.item);
    }
  }
  if (best.length < 3) return null;
  const slopes = [];
  for (const a of best) for (const b of best) if (+b.str > +a.str) slopes.push((a.y-b.y)/(+b.str-+a.str));
  const pitch = median(slopes);
  const zero = median(best.map(i => i.y + pitch * +i.str));
  const gutter = median(best.map(center));
  const lastTick = Math.max(...best.map(i => +i.str));
  return { items, pitch, zero, gutter, lastTick, ticks: new Set(candidates.filter(i =>
    Math.abs(center(i) - gutter) < width * .014 && Math.abs(i.y - zero + pitch * +i.str) < pitch * .45)) };
}

function columnHeaders(page, grid) {
  if (page.printedColumns?.length === 2 && page.printedColumns.every(Number.isSafeInteger) &&
      page.printedColumns[0] > 0 && page.printedColumns[1] === page.printedColumns[0] + 1) return page.printedColumns;
  const header = grid.items.filter(i => i.y > grid.zero - grid.pitch * .38 &&
    i.y < grid.zero + grid.pitch * 1.8 && /^\s*\d{1,4}\s*$/.test(i.str));
  const left = header.filter(i => center(i) > page.width*.17 && center(i) < page.width*.38 && +i.str % 2 === 1);
  const right = header.filter(i => center(i) > page.width*.61 && center(i) < page.width*.83 && +i.str % 2 === 0 && +i.str > 0);
  if (left.length === 1 && right.length === 1 && +left[0].str + 1 === +right[0].str &&
      Math.abs(left[0].y - right[0].y) < grid.pitch*.4) return [+left[0].str, +right[0].str];
  // Some legacy text layers omit one of the two printed header numerals.
  // Require a lone, isolated digit group in the calibrated header band, with
  // the correct parity and the physical center of its column.
  const lone = [...left,...right];
  if (lone.length === 1 && grid.items.every(i => i===lone[0] || Math.abs(i.y-lone[0].y)>grid.pitch*.42)) {
    const number=+lone[0].str;
    return left.length ? [number,number+1] : [number-1,number];
  }
  return null;
}

function pageRows(page, grid, cols, num) {
  const { pitch, zero, gutter, lastTick, ticks } = grid;
  const sides = [new Map(),new Map()];
  function row(side,line) {
    const rows = sides[side];
    if (!rows.has(line)) rows.set(line, { parts: [], uncertain:false });
    return rows.get(line);
  }
  for (const item of grid.items) {
    if (ticks.has(item)) continue;
    const coordinate = (zero - item.y) / pitch;
    const n = Math.round(coordinate);
    if (n < 1 || n > lastTick + 4 || item.y < page.height*.018) continue;
    // A combined item that straddles the central gutter has no defensible
    // character boundary. The word-preserving PDF worker avoids most such runs.
    if (item.x < gutter - 1 && item.x + item.w > gutter + 1) {
      row(0,n).uncertain = row(1,n).uncertain = true;
      continue;
    }
    const side = center(item) < gutter ? 0 : 1;
    const r = row(side,n);
    if (Math.abs(coordinate - n) > .42) {
      r.uncertain = true;
      const neighbor = n + Math.sign(coordinate - n);
      if (neighbor > 0) row(side,neighbor).uncertain = true;
      continue;
    }
    r.parts.push(item);
  }
  return sides.flatMap((rows,side) => {
    if (!rows.size) return [];
    // Audit measured baselines before blank detection. A single physical
    // step across two numbered slots cannot establish an intervening blank.
    let prior;
    for(const [line,r] of [...rows].sort(([a],[b])=>a-b)){
      if(!r.parts.length)continue;
      const y=median(r.parts.map(i=>i.y));
      if(prior && line>prior.line+1 && (prior.y-y)/pitch<=1.25){
        for(let n=prior.line;n<=line;n++){
          const suspect=row(side,n);
          suspect.uncertain=true;
          suspect.reason='row_count';
        }
      }
      prior={line,y};
    }
    const last = Math.max(...rows.keys());
    const entries = [...rows.values()].flatMap(r => r.parts);
    const x = entries.length ? Math.min(...entries.map(i => i.x)) : gutter;
    const right = entries.length ? Math.max(...entries.map(i => i.x+i.w)) : gutter;
    return Array.from({length:last},(_,j) => {
      const line = j+1;
      const r = rows.get(line);
      const parts = (r?.parts || []).sort((a,b)=>a.x-b.x);
      let raw = parts.map(i => i.str.trim()).join(' ');
      if (raw && !raw.endsWith('-') && page.verifiedHyphens?.some(([col,n])=>col===cols[side] && n===line)) raw += '-';
      return {
        page:num, col:cols[side], line,
        x, y:zero-pitch*line-pitch*.22, w:right-x, h:pitch,
        raw,
        reason:r?.reason, uncertain:r?.uncertain || false, status:'unresolved'
      };
    });
  });
}

function normalize(ch) {
  return /\s|\u00ad/u.test(ch) ? '' : ch.normalize('NFKC').toLowerCase()
    .replace(/[\u2010\u2011]/g,'-').replace(/[\u2018\u2019]/g,"'").replace(/[\u201c\u201d]/g,'"');
}

function externalStream(text) {
  const chars = [], starts = [], ends = [];
  for (let i = 0; i < text.length;) {
    const ch = String.fromCodePoint(text.codePointAt(i));
    const normalized = normalize(ch);
    for (let j=0; j<normalized.length; j++) {
      chars.push(normalized[j]); starts.push(i); ends.push(i+ch.length);
    }
    i += ch.length;
  }
  return { value:chars.join(''), starts, ends };
}

// An anchor must occur exactly once in both documents. Exact extension connects
// repeated phrases to their surrounding text. Conflicting or out-of-order
// anchors are discarded. Matching works on character streams, including parts
// of a word straddling a printed line. Never write normalized text to the DOM.
function align(printed, source) {
  const k=19, stride=7;
  const unique = new Map();
  for (let i=0; i+k<=printed.length; i+=stride) {
    const key = printed.slice(i,i+k);
    if (!key.includes('\0')) unique.set(key,{p:-1,s:-1});
  }
  for (const [field, str] of [['p',printed],['s',source]]) {
    for (let i=0; i+k<=str.length; i++) {
      const hit=unique.get(str.slice(i,i+k));
      if (hit) hit[field] = hit[field] === -1 ? i : -2;
    }
  }
  const anchors = [...unique.values()].filter(a=>a.p>=0 && a.s>=0).sort((a,b)=>a.p-b.p);
  let next = Infinity;
  for (let i=anchors.length-1;i>=0;i--) {
    anchors[i].ordered = anchors[i].s < next;
    next = Math.min(next, anchors[i].s);
  }
  let prev=-1;
  const runs=[];
  for (const a of anchors) {
    const ordered = a.ordered && a.s>prev;
    prev=Math.max(prev,a.s);
    if (!ordered) continue;
    const last=runs.at(-1);
    if (last && a.p-last.p===a.s-last.s && a.p <= last.end) last.end=Math.max(last.end,a.p+k);
    else runs.push({p:a.p,s:a.s,end:a.p+k});
  }
  const mapped = new Int32Array(printed.length).fill(-1);
  for (let i=0;i<runs.length;i++) {
    const r=runs[i], delta=r.s-r.p;
    const earlier = runs[i-1], later=runs[i+1];
    let lo=r.p, hi=r.end;
    const minP=earlier ? Math.max(earlier.end, earlier.s+earlier.end-earlier.p-delta) : 0;
    const maxP=later ? Math.min(later.p,later.s-delta) : printed.length;
    while(lo>minP && lo+delta>0 && printed[lo-1]===source[lo+delta-1]) lo--;
    while(hi<maxP && hi+delta<source.length && printed[hi]===source[hi+delta]) hi++;
    // Hold the middle of a gap when two extensions agree with different
    // offsets. The characters at a repetition boundary have no unique owner.
    r.lo=lo; r.hi=hi;
  }
  for (let i=0;i<runs.length;i++) {
    const r=runs[i], delta=r.s-r.p;
    const prev=runs[i-1], next=runs[i+1];
    let lo=r.lo,hi=r.hi;
    if(prev && prev.s-prev.p!==delta) lo=Math.max(lo,prev.hi,prev.hi+prev.s-prev.p-delta);
    if(next && next.s-next.p!==delta) hi=Math.min(hi,next.lo,next.lo+next.s-next.p-delta);
    for(let p=lo;p<hi;p++) mapped[p]=p+delta;
  }
  return mapped;
}

function alignRows(rows,ext,joinHyphens,owners,conflicts,coverage) {
  const chunks=[], rowIndices=[];
  let prev=null;
  rows.forEach((r,ri) => {
    if (prev && (r.col>prev.col+1 || r.page>prev.page+1)) {
      chunks.push('\0'); rowIndices.push(-1);
    }
    prev=r;
    if(r.uncertain) { chunks.push('\0'); rowIndices.push(-1); return; }
    let raw=r.raw;
    if(joinHyphens) raw=raw.replace(/[-\u2010\u00ad]\s*$/u,'');
    const val=Array.from(raw,normalize).join('');
    chunks.push(val);
    for(let i=0;i<val.length;i++) rowIndices.push(ri);
  });
  const printed=chunks.join('');
  const map=align(printed,ext.value);
  const seen=new Uint32Array(rows.length);
  const total=new Uint32Array(rows.length);
  for(let i=0;i<map.length;i++) {
    const row=rowIndices[i];
    if(row<0) continue;
    total[row]++;
    const s=map[i];
    if(s<0) continue;
    seen[row]++;
    for(let j=ext.starts[s]; j<ext.ends[s];j++) {
      if(owners[j]>=0 && owners[j]!==row) conflicts.add(j);
      else owners[j]=row;
    }
  }
  for(let r=0;r<rows.length;r++) {
    if(total[r] && total[r]===seen[r]) coverage[r]=true;
  }
}

export function mapGrant(pages,text) {
  const grids=pages.map(gridFor);
  const cols=pages.map((p,i)=>grids[i] && columnHeaders(p,grids[i]));
  // Infer internal missing headers only when both independently read endpoints
  // agree on the uninterrupted count, and every page between has a calibrated grid.
  // When the first legible header is later in a run, the first numbered
  // column (1) provides a second bound only if the number of preceding
  // contiguous calibrated pages accounts for every earlier column.
  const firstAnchor=cols.findIndex(Boolean);
  if(firstAnchor>0) {
    let start=firstAnchor;
    while(start>0 && grids[start-1]) start--;
    if(cols[firstAnchor][0]===1+2*(firstAnchor-start)) {
      for(let i=start;i<firstAnchor;i++) cols[i]=[1+2*(i-start),2+2*(i-start)];
    }
  }
  let left=-1;
  for(let right=0; right<cols.length;right++) {
    if(!grids[right]) {left=-1;continue;}
    if(!cols[right]) continue;
    if(left>=0 && cols[right][0]-cols[left][0]===2*(right-left)) {
      for(let i=left+1;i<right;i++) cols[i]=cols[left].map(n=>n+2*(i-left));
    }
    left=right;
  }
  const counts = new Map();
  for(const pair of cols) for(const col of pair||[]) counts.set(col,(counts.get(col)||0)+1);
  const rows=pages.flatMap((p,i)=>cols[i]?.every(c=>counts.get(c)===1) ?
    pageRows(p,grids[i],cols[i],i+1) : []);
  const ext=externalStream(text);
  const owners=new Int32Array(text.length).fill(-1), conflicts=new Set(), coverage=[];
  alignRows(rows,ext,false,owners,conflicts,coverage);
  if(rows.some(r=>/[-\u2010]\s*$/.test(r.raw))) alignRows(rows,ext,true,owners,conflicts,coverage);
  for(const i of conflicts) owners[i]=-1;
  // If optional-hyphen and literal paths disagree on reading order, neither
  // endpoint of the conflict is a reliable correspondence.
  let highest=-1;
  const invalid=new Set();
  for(let i=0;i<owners.length;i++) if(owners[i]>=0) {
    if(owners[i]<highest) invalid.add(i);
    highest=Math.max(highest,owners[i]);
  }
  let lowest=Infinity;
  for(let i=owners.length-1;i>=0;i--) if(owners[i]>=0) {
    if(owners[i]>lowest) invalid.add(i);
    lowest=Math.min(lowest,owners[i]);
  }
  for(const i of invalid) owners[i]=-1;
  const ranges=[];
  const first=[],last=[];
  for(let i=0;i<owners.length;i++) {
    const row=owners[i]; if(row<0) continue;
    first[row]??=i; last[row]=i+1;
    const { page,col,line }=rows[row];
    const tail=ranges.at(-1);
    if(tail && tail.col===col && tail.line===line && /^\s*$/u.test(text.slice(tail.end,i))) tail.end=i+1;
    else ranges.push({start:i,end:i+1,page,col,line});
  }
  for(let r=0;r<rows.length;r++) {
    if(!coverage[r] || first[r]===undefined || rows[r].uncertain) continue;
    let full=true;
    for(let j=first[r];j<last[r];j++) if(owners[j]!==r && /\S/u.test(text[j])) {full=false; break;}
    if(full) rows[r].status='mapped';
  }
  // Missing text in an image layer is not proof of a blank line. Require
  // surrounding fully matched lines and no intervening external characters.
  for(let i=0;i<rows.length;) {
    if(rows[i].raw || rows[i].uncertain) { i++;continue; }
    let end=i+1;
    while(end<rows.length && rows[end].col===rows[i].col && !rows[end].raw && !rows[end].uncertain) end++;
    if(rows[i-1]?.col===rows[i].col && rows[end]?.col===rows[i].col &&
       rows[i-1].status==='mapped' && rows[end].status==='mapped' &&
       /^\s*$/u.test(text.slice(last[i-1],first[end]))) {
      for(let r=i;r<end;r++) rows[r].status='blank';
    }
    i=end;
  }
  // A lexical mark omitted by the PDF text layer can sit exactly between
  // rows. A reverse lookup must not silently drop it from either endpoint.
  for(let r=0, previous=-1;r<rows.length;r++) {
    if(first[r]===undefined) continue;
    if(previous>=0 && /\S/u.test(text.slice(last[previous],first[r]))) {
      rows[previous].status='unresolved';
      rows[r].status='unresolved';
    }
    previous=r;
  }
  const firstBody=cols.findIndex(Boolean);
  const unknownPages=pages.flatMap((p,i)=>!cols[i] && (grids[i] || firstBody<0 || i>firstBody) ? [i+1] : []);
  const lines=rows.map(({raw,uncertain,...line})=>line);
  return {ranges,lines,unknownPages};
}
