import { parse } from './citationInput.mjs'
export { parse, CitationInputError } from './citationInput.mjs'
export const unavailable = 'Exact citation unavailable.';
export const navigable = l => l?.status==='mapped' || (l?.status==='approximate' && !l.between);
const before = (a,b) => a.col-b.col || a.line-b.line;
export function format(a,b){
  if(a.col!==b.col) return `col. ${a.col}, l. ${a.line}-col. ${b.col}, l. ${b.line}`;
  return a.line===b.line ? `col. ${a.col}, l. ${a.line}` : `col. ${a.col}, ll. ${a.line}-${b.line}`;
}
export function cite(text,map,start,end){
  const label=selectionLabel(text,map,start,end);
  if(!label || label===unavailable)return label;
  try {
    const span=locate(text,map,label);
    const left=Math.min(start,end), right=Math.max(start,end);
    if(/\S/.test(text.slice(left,span.start)) || /\S/.test(text.slice(span.end,right)))return unavailable;
    return span.approximate ? '≈ '+label : label;
  } catch {
    return unavailable;
  }
}
function selectionLabel(text,map,start,end){
  if(start>end) [start,end]=[end,start];
  while(start<end && /\s/.test(text[start])) start++;
  while(end>start && /\s/.test(text[end-1])) end--;
  if(start===end) return '';
  let pos=start, first,last;
  for(const r of map.ranges){
    if(r.end<=pos)continue;
    if(r.start>=end)break;
    if(/\S/.test(text.slice(pos,r.start))) return unavailable;
    if(!first)first=r;
    if(last && before(last,r)>0)return unavailable;
    last=r; pos=Math.min(end,r.end);
  }
  if(!first || /\S/.test(text.slice(pos,end)))return unavailable;
  const covered=map.lines.filter(l=>before(first,l)<=0 && before(l,last)<=0);
  if(!covered.length || before(first,covered[0]) || before(last,covered.at(-1)))return unavailable;
  for(const [i,l] of covered.entries()){
    if(l.status!=='mapped' && l.status!=='approximate' && !(l.status==='blank' && i>0 && i<covered.length-1))return unavailable;
    if(!i)continue;
    const prev=covered[i-1];
    if(l.col===prev.col ? l.line!==prev.line+1 : l.col!==prev.col+1 || l.line!==1)return unavailable;
    if(l.page!==prev.page && l.page!==prev.page+1)return unavailable;
  }
  return format(first,last);
}
export function locate(text,map,query){
  const [a,b]=parse(query);
  // A tick between physical rows has no invented rectangle. Show context
  // on both sides, then round-trip the actual highlighted boundaries.
  if(map.lines.some(l=>l.between && l.status==='approximate' && !before(a,l))) a.line--;
  if(map.lines.some(l=>l.between && l.status==='approximate' && !before(b,l))) b.line++;
  const included=map.lines.filter(l=>before(a,l)<=0&&before(l,b)<=0);
  const find=coord=>included.find(l=>!before(l,coord));
  const first=find(a),last=find(b);
  if(!first||!last){
    if(map.unknownPages?.length || map.unresolvedPages?.length)throw Error('Printed coordinates could not be verified.');
    throw Error('Printed coordinates do not exist.');
  }
  if(included.some(l=>l.status==='unresolved'))throw Error('Text at these coordinates could not be mapped reliably.');
  if(first.status==='blank'||last.status==='blank')throw Error('A cited endpoint contains no selectable text.');
  const rows=map.ranges.filter(l=>before(a,l)<=0&&before(l,b)<=0);
  const start=rows[0]?.start, end=rows.at(-1)?.end;
  if(start===undefined || selectionLabel(text,map,start,end)!==format(a,b))throw Error('Text at these coordinates could not be mapped reliably.');
  for(let c=a.col;c<=b.col;c++){if(!included.some(l=>l.col===c))throw Error('Text at these coordinates could not be mapped reliably.');}
  return {start,end,approximate:included.some(l=>l.status==='approximate'),bounds:format(a,b)};
}

// Join text ranges to their physical rows again on each open, including cache
// hits. Only one continuous span per complete line can round-trip. Discard
// partial electronic matches and quarantine inconsistent pairs locally.
export function verifyMap(text,map,pages){
  const key=r=>r.col+':'+r.line;
  const lines=new Map(), spans=new Map();
  let previous;
  for(const l of map.lines){
    if(![l.col,l.line,l.page].every(n=>Number.isSafeInteger(n)&&n>=1) ||
       (previous && before(previous,l)>=0)) throw Error('Invalid printed line order.');
    previous=l;
    lines.set(key(l),l);
  }
  const reject=l=>{ l.status='unresolved'; l.reason='verification'; };
  for(const r of map.ranges){
    const l=lines.get(key(r));
    if(!navigable(l)) continue;
    if(spans.has(key(r)) || r.page!==l.page || !Number.isSafeInteger(r.start) ||
       !Number.isSafeInteger(r.end) || r.start<0 || r.end>text.length ||
       r.start>=r.end || !/\S/.test(text.slice(r.start,r.end))) reject(l);
    else spans.set(key(r),r);
  }
  previous=undefined;
  for(const l of map.lines){
    if(!navigable(l)) continue;
    const r=spans.get(key(l)), p=pages[l.page-1];
    if(!r || !p || ![l.x,l.y,l.w,l.h].every(Number.isFinite) ||
       l.x<0 || l.y<0 || l.w<=0 || l.h<=0 || l.x+l.w>p.width || l.y+l.h>p.height){
      reject(l);
      continue;
    }
    if(previous){
      const a=previous.line;
      if(previous.end>r.start || a.page>l.page ||
         (a.col===l.col && (a.page!==l.page || a.y<=l.y))){
        reject(a);
        reject(l);
      }
    }
    if(!previous || previous.end<=r.end) previous={line:l,end:r.end};
  }
  for(const l of map.lines){
    if(!l.between)continue;
    const neighbors=[-1,1].map(d=>lines.get(l.col+':'+(l.line+d)));
    if(l.status!=='approximate' || neighbors.some(n=>!navigable(n) || n.page!==l.page) ||
       neighbors.every(n=>n.status==='mapped')) reject(l);
  }
  map.ranges=map.lines.filter(navigable).map(l=>spans.get(key(l)));
}
