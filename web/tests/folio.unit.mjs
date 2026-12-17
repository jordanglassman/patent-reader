import assert from 'node:assert/strict';
import test from 'node:test';
import { mapGrant } from '../src/folio/mapping.mjs';
import { cite, locate, unavailable, verifyMap } from '../src/folio/citations.mjs';

const data=[
  [9,1,'The opening paragraph contains an interleaved con-'],
  [9,2,'troller and its feedback signal.'],
  [9,4,'The concluding paragraph describes ﬁeld coupling.'],
  [10,1,'A second column starts with this distinct sentence.']
];
const text=data.map(r=>r[2]).join(' ').replace('con- troller','controller').replace('ﬁeld','field');
function page(header=true) {
  const item=(str,x,y,w=200)=>({str,x,y,w,h:10});
  const items=[5,10,15].map(n=>item(String(n),300,710-10*n,7));
  if(header) items.push(item('9',179,712,7),item('10',419,712,9));
  for(const [col,line,str] of data) items.push(item(str,col===9?72:320,710-10*line));
  return {width:612,height:792,items};
}
test('independent tick grid preserves blank positions and part-word offsets',()=>{
  const m=mapGrant([page()],text), i=text.indexOf('controller');
  assert.equal(cite(text,m,i,i+3),'col. 9, l. 1');
  assert.equal(cite(text,m,i+3,i+10),'col. 9, l. 2');
  assert.equal(m.lines.find(l=>l.col===9 && l.line===3).status,'blank');
  const {start,end}=locate(text,m,'col.9,ll.2–4');
  assert.equal(cite(text,m,start,end),'col. 9, ll. 2-4');
  const f=text.indexOf('field');
  assert.equal(cite(text,m,f+1,f+3),'col. 9, l. 4');
});
test('ambiguous image regions and headerless unanchored pages remain unresolved',()=>{
  for(const p of [page(false), {width:612,height:792,items:[]}]) {
    const m=mapGrant([p],text);
    assert.equal(cite(text,m,0,8),unavailable);
    assert.deepEqual(m.unknownPages,[1]);
  }
});
test('a missing substantive term withholds the selection and incomplete reverse endpoints',()=>{
  const altered=text.replace('feedback signal','feedback amplified signal'),m=mapGrant([page()],altered);
  const i=altered.indexOf('feedback');
  assert.equal(cite(altered,m,i,i+'feedback amplified signal'.length),unavailable);
  assert.throws(()=>locate(altered,m,'col.9,l.2'),/reliably/);
});
test('cached map audit quarantines broken spans while retaining unrelated matches',()=>{
  for(const patch of [{page:2},{end:text.length+1},{start:-1},{start:1,end:1}]){
    const p=page(), m=mapGrant([p],text);
    Object.assign(m.ranges[0],patch);
    verifyMap(text,m,[p]);
    assert.equal(cite(text,m,0,3),unavailable);
    assert.throws(()=>locate(text,m,'col.9,l.1'),/reliably/);
    assert.equal(cite(text,m,text.indexOf('field'),text.indexOf('field')+5),'col. 9, l. 4');
  }
});
test('a missing slot or overlapping spans cannot be bridged',()=>{
  const p=page(),m=mapGrant([p],text);
  m.lines=m.lines.filter(l=>l.line!==3);
  assert.throws(()=>locate(text,m,'col.9,ll.2-4'),/reliably/);
  m.ranges[1].start--;
  verifyMap(text,m,[p]);
  assert.equal(m.lines[0].status,'unresolved');
  assert.equal(m.lines[1].status,'unresolved');
});
test('one physical step across two slots cannot certify a blank',()=>{
  const p=page();
  p.items.find(i=>i.str===data[1][2]).y-=4;
  p.items.find(i=>i.str===data[2][2]).y+=4;
  const m=mapGrant([p],text);
  assert.equal(m.lines.find(l=>l.col===9 && l.line===3).reason,'row_count');
  assert.throws(()=>locate(text,m,'col.9,ll.2-4'),/reliably/);
});
test('approximate navigation preserves its qualifier and never bridges an invalid neighbor',()=>{
  const p=page(), m=mapGrant([p],text);
  m.lines[1].status='approximate';
  Object.assign(m.lines[2],{status:'approximate',between:true});
  verifyMap(text,m,[p]);
  const label=cite(text,m,0,text.indexOf('field')+3);
  assert.equal(label,'≈ col. 9, ll. 1-4');
  assert.equal(locate(text,m,label).approximate,true);
  const near=locate(text,m,'col. 9, l. 3');
  assert.equal(near.bounds,'col. 9, ll. 2-4');
  assert.equal(near.approximate,true);
  m.ranges.find(r=>r.line===2).start=-1;
  verifyMap(text,m,[p]);
  assert.equal(m.lines[2].status,'unresolved');
  assert.throws(()=>locate(text,m,'col. 9, l. 3'),/reliably/);
  assert.equal(cite(text,m,0,5),'col. 9, l. 1');
});
