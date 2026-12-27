"""Run the local reader from one checkout. Never fall back to a stale build."""
from pathlib import Path
import os
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
WEB = ROOT / 'web'


def stamps(paths):
    return sorted((str(p), p.stat().st_mtime_ns, p.stat().st_size)
                  for p in paths if p.is_file())


def deployed():
    # Optional shared local marker for developers maintaining multiple worktrees.
    marker = os.getenv('CITEDREF_DEPLOYED_COMMIT_FILE')
    return Path(marker).read_text().strip() if marker else None


def includes_release(commit):
    if commit is None:
        return True
    if len(commit) != 40 or any(c not in '0123456789abcdef' for c in commit):
        return False
    return subprocess.run(['git', 'merge-base', '--is-ancestor', commit, 'HEAD'],
                          cwd=ROOT).returncode == 0


def inputs():
    paths = list((WEB / 'src').rglob('*'))
    paths.extend(WEB / f for f in ('index.html', 'vite.config.ts', 'tsconfig.json',
                                   'package.json', 'package-lock.json'))
    paths.extend((ROOT / 'patent_reader').rglob('*.py'))
    paths.extend((ROOT / 'patent_reader').glob('*.html'))
    paths.extend((ROOT / 'evidence').glob('*.json'))
    paths.extend(ROOT.glob('*.py'))
    return deployed(), stamps(paths)


def main():
    os.chdir(ROOT)
    launcher = stamps([Path(__file__)])
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    while True:
        if stamps([Path(__file__)]) != launcher:
            os.execv(sys.executable, [sys.executable, '-Bu', str(Path(__file__).resolve())])
        before = inputs()
        if not includes_release(before[0]):
            print('Local checkout is behind the deployment marker. Waiting for integration.', flush=True)
            time.sleep(3)
            continue
        result = subprocess.run(['npm', 'run', 'build'], cwd=WEB)
        if result.returncode:
            print('Build failed. Port 8000 stays offline until the next edit.', flush=True)
            while inputs() == before:
                time.sleep(1)
            continue
        if inputs() != before:
            continue
        built = stamps((WEB / 'dist').rglob('*'))
        if not built or not (WEB / 'dist/index.html').is_file():
            raise RuntimeError('No reader build')
        env = os.environ.copy()
        env.update(OMP_THREAD_LIMIT='1', OPENBLAS_NUM_THREADS='1')
        child = subprocess.Popen([sys.executable, '-B', '-m', 'uvicorn',
                                  'patent_reader.api:create_app', '--factory',
                                  '--host', '127.0.0.1', '--port', '8000', '--no-access-log'], env=env)
        try:
            while child.poll() is None:
                time.sleep(1)
                if inputs() != before or built != stamps((WEB / 'dist').rglob('*')):
                    print('Reader changed. Restarting from source.', flush=True)
                    break
            else:
                sys.exit(child.returncode)
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait()


if __name__ == '__main__':
    main()
