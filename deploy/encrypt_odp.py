"""Run with /usr/bin/python3 -IB as root. Input is a pipe, never an argument."""
import os
from pathlib import Path
import re
import resource
import subprocess
import sys
import tempfile


DESTINATION = Path('/etc/credstore.encrypted/patent-reader-odp.cred')


def install(key: bytes, target: Path) -> None:
    if not re.fullmatch(rb'[!-~]{12,256}', key):
        raise ValueError('Invalid credential')
    directory = target.parent
    directory.mkdir(mode=0o700, exist_ok=True)
    for path in directory, *directory.parents:
        if path.is_symlink() or path.stat().st_uid != 0 or path.stat().st_mode & 0o022:
            raise ValueError('Untrusted directory')
    if os.path.lexists(target):
        raise FileExistsError('Credential already installed')

    def creds(action: str, data: bytes) -> bytes:
        opts = ['--with-key=host'] if action == 'encrypt' else []
        return subprocess.run(['/usr/bin/systemd-creds', '--name=odp-key', *opts, action, '-', '-'],
                              env={'PATH': '/usr/bin:/bin'}, input=data, capture_output=True,
                              check=True, timeout=30).stdout

    encrypted = creds('encrypt', key)
    if not encrypted or key in encrypted or creds('decrypt', encrypted) != key:
        raise ValueError('Verification failed')
    with tempfile.NamedTemporaryFile(dir=directory) as tmp:
        os.fchmod(tmp.fileno(), 0o400)
        tmp.write(encrypted)
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, target)
    fd = os.open(directory, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


if __name__ == '__main__':
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    if os.geteuid() or sys.stdin.isatty() or len(sys.argv) != 1:
        sys.exit('Use a protected root input stream')
    try:
        install(sys.stdin.buffer.read(258).removesuffix(b'\n'), DESTINATION)
    except (ValueError, OSError, subprocess.SubprocessError):
        sys.exit('Could not install and verify the encrypted credential')
