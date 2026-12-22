"""Check the actual release archive with a synthetic Vite output tree."""
from pathlib import Path
import tarfile

import pytest

from deploy.package import main
from deploy.verify_release import verify


def test_pdf_worker_is_required_and_packaged(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    worker = Path('web/dist/assets/pdf.worker.min-test.mjs')
    for name in ('requirements.txt', 'requirements-probe.txt', 'probe.py', 'detect.py',
                 'drawings.py', 'patent_reader/admin.html', 'patent_reader/admin_access.html',
                 'patent_reader/admission.html', 'deploy/check_reader.py', 'deploy/logging.json', 'deploy/requirements.lock', 'deploy/verify_release.py', 'patent_reader/api.py',
                 'web/dist/index.html', 'web/dist/assets/index-test.js'):
        path = Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    with pytest.raises(ValueError, match='Missing or ambiguous PDF.js worker'):
        main()
    worker.write_bytes(b'synthetic worker')
    dependency = Path('web/node_modules/pdfjs-dist')
    (dependency/'legacy/build').mkdir(parents=True)
    (dependency/'legacy/build/pdf.worker.min.mjs').write_bytes(worker.read_bytes())
    (dependency/'package.json').write_text('{"version":"6.2.108"}')
    Path('web/package-lock.json').write_text('{"packages":{"node_modules/pdfjs-dist":{"version":"6.2.108"}}}')
    with pytest.raises(ValueError, match='patched lock'):
        main()
    Path('web/dist/assets/index-test.js').write_text('6.2.108')
    main()
    with tarfile.open('runs/patent-reader.tar.gz') as archive:
        assert archive.extractfile(str(worker)).read() == worker.read_bytes()
        root = tmp_path/'release'
        archive.extractall(root, filter='data')
    verify(root)
    extra = root/'web/dist/assets/old.js'
    extra.write_text('synthetic stale bundle')
    with pytest.raises(ValueError, match='Unexpected release'):
        verify(root)
    extra.unlink()
    extra.symlink_to(root/worker)
    with pytest.raises(ValueError, match='Unexpected release'):
        verify(root)
    extra.unlink()
    (root/worker).write_bytes(b'changed')
    with pytest.raises(ValueError, match='file mismatch'):
        verify(root)
    (root/worker).unlink()
    with pytest.raises(ValueError, match='file mismatch'):
        verify(root)
