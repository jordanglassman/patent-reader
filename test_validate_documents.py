"""Synthetic validation boundaries, plus opt-in checks of the frozen Phase B panel."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

import validate_documents as v


def test_freeze_read_only_and_refuse_overlap(tmp_path):
    source = tmp_path/'source'
    cache = v.Cache(source)
    key = cache.put(b'synthetic bytes')
    edition = 'US10000000B1'
    rev = cache.publish(dict(edition=edition,number='US10000000',html={'sha256':key}))
    before = cache.index.read_bytes()
    with pytest.raises(v.Problem, match='overlap'):
        v.freeze(source, source/'run', 1)
    with pytest.raises(v.Problem, match='unexpected_count'):
        v.freeze(source, tmp_path/'run', 2)
    run = tmp_path/'run'
    v.freeze(source, run, 1)
    assert v.safe_queue(run) == {edition:rev}
    assert not (cache.blobs/key).samefile(run/'objects'/key)
    with pytest.raises(v.Problem, match='run_exists'):
        v.freeze(source, run, 1)
    assert cache.index.read_bytes() == before


def test_broken_jobs_are_isolated_and_retry_is_selective(tmp_path):
    (tmp_path/'objects').mkdir()
    (tmp_path/'results').mkdir()
    keys = {'US10000000B1':'0'*64,'US10000001B1':'1'*64}
    (tmp_path/'objects'/('0'*64)).write_bytes(b'corrupt')
    v.save(tmp_path/'queue.json', keys)
    partial = v.execute(tmp_path, 1, 1, set())
    assert partial['pending'] == ['US10000001B1']
    full = v.execute(tmp_path, 2, None, set())
    assert full['processed'] == 1
    assert full['issues'] == {'inputs.corrupt_object':['US10000000B1'],
                              'inputs.missing_object':['US10000001B1']}
    assert v.execute(tmp_path, 1, None, set())['processed'] == 0
    assert v.execute(tmp_path, 1, None, {'US10000001B1'})['processed'] == 1
    with pytest.raises(v.Problem, match='unknown_retry'):
        v.execute(tmp_path, 1, None, {'US90000001B1'})


def test_network_guard_runs_before_fetch(tmp_path):
    # Exercise the audit hook in a child. No actual socket operation is attempted.
    code = """import sys
from pathlib import Path
import validate_documents as v
def probe(*args): sys.audit('socket.connect',None,None)
v.replay=probe
assert v.worker(Path('.'),'synthetic','',Path('.'))['issues']==['inputs.network_denied']
"""
    subprocess.run([sys.executable,'-B','-c',code],check=True,cwd=v.ROOT)


@pytest.mark.parametrize('pages,code', [([2,2],'sheet_order'),([3,2],'sheet_order'),
                                         ([0,1],'sheet_order'),([2,5],'sheet_order'),
                                         ([2,3],'sheet_labels')])
def test_synthetic_sheet_conflicts(pages,code):
    sheets = [dict(page=p,printed=[1,2]) for p in pages]
    with pytest.raises(v.Problem, match=code):
        v.validate_sheets(dict(drawings=dict(sheets=sheets,warning='')),4)


def test_synthetic_citation_bounds():
    tree = dict(sections=[dict(kind='description',attributes={},children=[dict(kind='text',text='X😀')])])
    record = dict(edition='synthetic',pdf={'sha256':'p'})
    data = dict(id='synthetic',pdfSha256='p',textSha256=v.digest('X😀'.encode()),
                width=50,height=50,headers=[dict(page=1,left=1,right=2)],unknownPages=[],
                lines=[dict(col=1,line=1,page=1,x=10,y=10,w=40,h=5)],
                ranges=[dict(col=1,line=1,page=1,start=0,end=3)])
    def check():
        return v.validate_map(json.dumps(data).encode(),record,tree,1)
    assert check()['ranges'] == 1
    data['ranges'][0]['end'] = 4
    with pytest.raises(v.Problem, match='map_span'):
        check()
    data['ranges'][0]['end'] = 3
    data['lines'][0]['x'] = 11
    with pytest.raises(v.Problem, match='map_geometry'):
        check()
    data['id'] = 'other'
    with pytest.raises(v.Problem, match='map_identity'):
        check()


@pytest.mark.skipif(not os.getenv('PHASE_B_RUN'),reason='Requires private offline replay')
def test_frozen_panel():
    run = Path(os.environ['PHASE_B_RUN'])
    batch = json.loads((run/'summary.json').read_text())
    assert batch['fingerprint'] == v.fingerprint()
    assert not batch['pending'] and len(batch['results']) == 66
    assert batch['counts'].get('failed',0) == 0
    assert all(row['regenerated'] == row['revision'] for row in batch['results'].values())
    flagged = {e for e,r in batch['results'].items() if 'review' in r['artifacts'].values()}
    assert flagged == {'US11597701B2','US20260382726A1','US20260386463A1','US2000000A'}
    assert sum(r['sheets'] for r in batch['results'].values()) == 695
    browser = json.loads((run/'browser.json').read_text())
    assert browser['fingerprint'] == batch['fingerprint']
    assert {r['edition']:r['revision'] for r in browser['results']} == v.safe_queue(run)
    assert all(r['status']=='passed' for r in browser['results'])
    assert sum(bool(r.get('excerpt')) for r in browser['results']) == 5
