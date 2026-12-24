"""Run with /usr/bin/python3 -IB as root. Use a protected terminal or a private pipe."""
import getpass
import json
import os
from pathlib import Path
import re
import resource
import subprocess
import sys
import tempfile
import warnings


DESTINATION = Path('/etc/credstore.encrypted/patent-reader-mail.cred')


def install(key: bytes, target: Path) -> None:
    if len(key) > 4096:
        raise ValueError('Credential too large')
    config = json.loads(key)
    if (not isinstance(config, dict) or set(config) != {'host', 'username', 'password', 'sender', 'recipient'}
            or not all(isinstance(v, str) for v in config.values())
            or config['host'] != 'email-smtp.us-east-2.amazonaws.com'
            or config['sender'] != 'reports@citedref.com'
            or not re.fullmatch(r'[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+', config['recipient'])
            or not re.fullmatch(r'[A-Z0-9]{16,32}', config['username'])
            or not re.fullmatch(r'[A-Za-z0-9+/=]{32,128}', config['password'])):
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
        return subprocess.run(['/usr/bin/systemd-creds', '--name=report-mail', *opts, action, '-', '-'],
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


def read_mail() -> bytes:
    if not sys.stdin.isatty():
        return sys.stdin.buffer.read(4098).removesuffix(b'\n')
    warnings.simplefilter('error', getpass.GetPassWarning)
    username = getpass.getpass('Dedicated SES SMTP username (hidden): ')
    password = getpass.getpass('SES SMTP password (hidden): ')
    recipient = getpass.getpass('Approved report recipient (hidden): ')
    if recipient != getpass.getpass('Repeat recipient (hidden): '):
        raise ValueError('Recipient mismatch')
    return json.dumps(dict(host='email-smtp.us-east-2.amazonaws.com', sender='reports@citedref.com',
                           username=username, password=password, recipient=recipient)).encode()


if __name__ == '__main__':
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    if os.geteuid() or len(sys.argv) != 1:
        sys.exit('Use a protected root input stream')
    try:
        install(read_mail(), DESTINATION)
    except (ValueError, EOFError, getpass.GetPassWarning, RecursionError, OSError, subprocess.SubprocessError):
        sys.exit('Could not install and verify the encrypted credential')
