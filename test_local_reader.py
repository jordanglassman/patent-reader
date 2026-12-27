"""Local build freshness checks. No listening ports or live requests."""
import local_reader as runner


def test_missing_or_unrelated_deployment_never_served(monkeypatch, tmp_path):
    marker = tmp_path / 'production.commit'
    marker.write_text('not a git commit')
    monkeypatch.setenv('CITEDREF_DEPLOYED_COMMIT_FILE', str(marker))
    assert not runner.includes_release(runner.deployed())
    monkeypatch.setattr(runner.subprocess, 'run', lambda *a, **kw: runner.subprocess.CompletedProcess([], 1))
    marker.write_text('f'*40)
    assert not runner.includes_release(runner.deployed())


def test_monitor_includes_code_and_release(monkeypatch, tmp_path):
    marker = tmp_path / 'production.commit'
    marker.write_text('a'*40)
    monkeypatch.setenv('CITEDREF_DEPLOYED_COMMIT_FILE', str(marker))
    monkeypatch.setattr(runner, 'ROOT', tmp_path)
    monkeypatch.setattr(runner, 'WEB', tmp_path / 'web')
    previous = runner.inputs()
    for name in ('web/src/component.tsx', 'patent_reader/service.py', 'web/package-lock.json'):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('example')
        assert runner.inputs() != previous
        previous = runner.inputs()
    marker.write_text('b'*40)
    assert runner.inputs() != previous
