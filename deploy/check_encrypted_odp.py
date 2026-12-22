"""Offline smoke test inside a disposable root Linux container, using a synthetic key only."""
import os
from pathlib import Path
import secrets
import subprocess
import tempfile

from encrypt_odp import install


def main() -> None:
    if os.getuid() or not Path('/.dockerenv').exists():
        raise SystemExit('Use a disposable Linux test container as root')
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir='/root') as tmp:
        target = Path(tmp)/'test.cred'
        key = secrets.token_urlsafe(32).encode('ascii')
        try:
            install(b'invalid key', target)
        except ValueError:
            assert not target.exists()
        else:
            raise AssertionError('Invalid credential accepted')
        install(key, target)
        try:
            install(secrets.token_urlsafe(32).encode('ascii'), target)
        except FileExistsError:
            pass
        else:
            raise AssertionError('Credential overwritten')
        assert key not in target.read_bytes() and target.stat().st_mode & 0o777 == 0o400
        cmd = ['/usr/bin/systemd-creds', '--name=odp-key', 'decrypt', str(target), '-']
        assert subprocess.run(cmd, capture_output=True, check=True).stdout == key
        data = bytearray(target.read_bytes())
        data[44] = 65 if data[44] != 65 else 66
        target.write_bytes(data)
        assert subprocess.run(cmd, capture_output=True).returncode != 0
    print('Synthetic encryption, permissions, overwrite protection and tamper checks passed')


if __name__ == '__main__':
    main()
