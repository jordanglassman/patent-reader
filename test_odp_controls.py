"""Offline controls with synthetic transport and isolated budgets only."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Event

import httpx
import pytest

import odp_controls as oc
from odp_admin import Operator
from odp_fallback import FallbackReader
from odp_local import Conflict, Missing, Unavailable
from odp_preview import Cache, ORIGIN, local_app
from test_odp_local import ED, KEY, transport


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setattr('odp_local.time.sleep', lambda _: None)

    def create(handler=transport, key=KEY):
        return oc.Controls(tmp_path/'limits.sqlite3', key, transport=httpx.MockTransport(handler))
    return create


def enable(c):
    c.change('enable', c.snapshot()['revision'])


def test_disabled_on_restart_and_forget(make):
    for c in (make(key=None), make()):
        with pytest.raises(oc.Denied):
            c.resolve(ED)
        assert not c.snapshot()['enabled']
    enable(c)
    assert c.resolve(ED).document.edition==ED
    state=c.snapshot()
    assert state['counts']==dict(denied=1, attempts=2, api=3, redirects=1, verified=1)
    assert state['limits']['hourly']==state['limits']['daily']==4
    c.change('disable')
    with pytest.raises(ValueError):
        c.change('enable',state['revision'])
    enable(c)
    c.change('forget')
    with pytest.raises(ValueError):
        enable(c)
    assert not c.snapshot()['loaded']
    restarted=make()
    assert not restarted.snapshot()['enabled'] and restarted.snapshot()['limits']['daily']==4


def test_budget_blocks_redirect_resets_and_counts_failures(make, monkeypatch):
    now=[100*86400+1]
    monkeypatch.setattr(oc.time,'time',lambda:now[0])
    c=make()
    c.change('limits',0,(3,4))
    enable(c)
    with pytest.raises(oc.Denied):
        c.resolve(ED)
    assert c.snapshot()['status']=='Hourly limit'
    assert c.snapshot()['counts']['api']==3 and 'redirects' not in c.snapshot()['counts']
    now[0]+=3600
    again=make(lambda r:httpx.Response(404))
    enable(again)
    with pytest.raises(Missing):
        again.resolve(ED)
    assert again.snapshot()['status']=='Daily limit'
    assert again.snapshot()['limits']['hourly']==1
    now[0]+=86400
    assert again.snapshot()['limits']['daily']==0
    with pytest.raises(Missing):
        again.resolve(ED)
    assert again.snapshot()['counts']['missing']==2
    now[0]-=86400
    assert 'error' in again.snapshot()['status']
    with pytest.raises(oc.Denied):
        again.resolve(ED)


@pytest.mark.parametrize('limits',[(0,5),(3,2),(1,301),(True,2),(1.1,2)])
def test_invalid_policy(make,limits):
    c=make()
    with pytest.raises(ValueError):
        c.change('limits',0,limits)
    assert c.snapshot()['limits']['hourLimit']==60


@pytest.mark.parametrize('stop_at',[1,4])
def test_emergency_stop_during_lookup(make,stop_at):
    started, resume = Event(), Event()
    calls=[]
    def slow(request):
        calls.append(request.url.host)
        if len(calls)==stop_at:
            started.set()
            assert resume.wait(5)
        return transport(request)
    c=make(slow)
    enable(c)
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending=pool.submit(c.resolve,ED)
        assert started.wait(5)
        assert c.snapshot()['active']
        c.change('disable')
        enable(c)
        resume.set()
        with pytest.raises(oc.Denied):
            pending.result(timeout=5)
    assert len(calls)==stop_at
    assert c.snapshot()['counts']['denied']==1
    assert not c.snapshot()['active']


def test_fail_closed_and_redacted(make,tmp_path):
    c=make(lambda r:httpx.Response(429,content=KEY.encode()))
    enable(c)
    with pytest.raises(Unavailable):
        c.resolve(ED)
    assert c.snapshot()['status']=='HTTP 429'
    assert c.snapshot()['counts']['errors']==1
    assert all(v not in json.dumps(c.snapshot()) for v in (ED,KEY,'https://'))
    assert all(KEY.encode() not in p.read_bytes() for p in tmp_path.iterdir() if p.is_file())
    other=make()
    enable(other)
    (tmp_path/'limits.sqlite3').write_bytes(b'corrupt fixture')
    with pytest.raises(oc.Denied):
        other.resolve(ED)
    assert not other.snapshot()['enabled']


def test_admin_guard_and_status(make,tmp_path):
    c=make()
    op=Operator(c)
    token=op.link(ORIGIN).split('#')[1]
    app=local_app(FallbackReader(Cache(tmp_path/'cache'),c),dist=tmp_path,operator=op)
    async def run():
        tr=httpx.ASGITransport(app=app,client=('127.0.0.1',12345))
        async with httpx.AsyncClient(transport=tr,base_url=ORIGIN) as client:
            page=await client.get('/admin/odp')
            assert 'no-store' in page.headers['cache-control'] and 'nonce-' in page.headers['content-security-policy']
            assert token not in page.text and KEY not in page.text
            url='/admin/odp/state'
            headers={'authorization':'Bearer '+token}
            assert (await client.get(url)).status_code==403
            assert (await client.post(url,headers=headers,json={'action':'disable'})).status_code==403
            for origin in ('https://elsewhere.invalid',ORIGIN):
                bad={'origin':origin,**headers,'sec-fetch-site':'cross-site'}
                assert (await client.post(url,headers=bad,json={'action':'disable'})).status_code==403
            headers['origin']=ORIGIN
            for data in ({'action':'enable','revision':False},{'action':'limits','revision':0,'hourly':-1,'daily':10},
                         {'action':'enable','revision':0,'key':KEY},{'action':'unexpected'}):
                res=await client.post(url,headers=headers,json=data)
                assert res.status_code==409 and KEY not in res.text
            assert (await client.post(url,headers=headers,json={'padding':'a'*512})).status_code==413
            res=await client.post(url,headers=headers,json={'action':'enable','revision':0})
            assert res.json()['enabled'] and token not in res.text and KEY not in res.text
            res=await client.post(url,headers=headers,json={'action':'disable'})
            assert not res.json()['enabled']
            assert (await client.post(url,headers=headers,json={'action':'enable','revision':0})).status_code==409
    asyncio.run(run())


def test_budget_damage_on_restart_cannot_restore_allowance(tmp_path,make):
    c=make()
    path=tmp_path/'limits.sqlite3'
    assert path.stat().st_mode & 0o077 == 0
    path.write_bytes(b'')
    restarted=make()
    assert restarted.snapshot()['limits'] is None
    with pytest.raises(ValueError):
        enable(restarted)
    assert path.read_bytes()==b''
    restarted.change('forget')
    assert not restarted.snapshot()['loaded']


def test_off_by_default_launcher_without_key(tmp_path, monkeypatch, capsys):
    import odp_fallback as fallback
    from unittest.mock import Mock, MagicMock
    web=tmp_path/'web'
    web.mkdir()
    (web/'index.html').write_text('test')
    monkeypatch.setattr(fallback,'HOME',tmp_path)
    monkeypatch.setattr(fallback,'WEB',web)
    monkeypatch.setattr(fallback.sys,'argv',['odp_fallback.py'])
    monkeypatch.setattr(fallback.sys.stdin,'isatty',lambda:True)
    monkeypatch.setattr(fallback.sys.stdout,'isatty',lambda:True)
    monkeypatch.setattr(fallback.resource,'setrlimit',Mock())
    monkeypatch.setattr(fallback.os,'umask',Mock())
    monkeypatch.setattr(fallback.getpass,'getpass',Mock(side_effect=AssertionError('Unexpected key prompt')))
    monkeypatch.setattr(fallback.socket,'socket',MagicMock())
    monkeypatch.setattr(fallback.uvicorn,'Server',Mock())
    # The real launcher refuses an offline environment. Mock both server and
    # socket before exercising the normal, no-credential startup branch.
    monkeypatch.setenv('PATENT_READER_OFFLINE','1')
    with pytest.raises(SystemExit):
        fallback.main()
    monkeypatch.delenv('PATENT_READER_OFFLINE')
    fallback.main()
    out=capsys.readouterr().out
    assert 'disabled' in out and '/admin/odp#' in out and KEY not in out
    monkeypatch.setattr(fallback.sys,'argv',['odp_fallback.py','--with-odp'])
    prompt=Mock(return_value=KEY)
    monkeypatch.setattr(fallback.getpass,'getpass',prompt)
    fallback.main()
    prompt.assert_called_once()
    out=capsys.readouterr().out
    assert KEY not in out and 'disabled' in out
    assert KEY.encode() not in (tmp_path/'limits.sqlite3').read_bytes()
