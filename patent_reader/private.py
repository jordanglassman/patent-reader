"""Tab-scoped readers. No document index, edition log or durable object store."""
from collections.abc import Callable
from contextlib import contextmanager, nullcontext
from copy import deepcopy
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic
from typing import Iterator

from .cache import Cache, digest, manifest_bytes
from .cache_stats import references
from .invitations import fingerprint
from .resources import jobs
from .service import Reader

IDLE = 30 * 60
MAX_BYTES = 192 * 1024**2


class Capacity(Exception):
    pass


class MemoryCache(Cache):
    def __init__(self):
        # Each derivative helper uses its own transient SQLite connection.
        self.index = ':memory:'
        self.objects: dict[str, bytes] = {}
        self.record: dict | None = None
        self.size = 0
        self.write_lock = Lock()

    def guard(self, *, cleanup: bool = False):
        return nullcontext()

    def put(self, data: bytes) -> str:
        key = digest(data)
        with self.write_lock:
            if key not in self.objects:
                if self.size + len(data) > MAX_BYTES:
                    raise Capacity
                self.objects[key] = data
                self.size += len(data)
        return key

    def read(self, key: str) -> bytes | None:
        return self.objects.get(key)

    def publish(self, record: dict, *, expected: str | None = None) -> str:
        revision = digest(manifest_bytes(record))
        self.record = dict(deepcopy(record), revision=revision)
        return revision

    def find(self, key: str, revision: str | None = None) -> dict | None:
        r = self.record
        if r and key in (r['edition'], r['number']) and revision in (None, r['revision']):
            return deepcopy(r)
        return None

    def record_open(self, edition: str, hit: bool | None) -> None:
        pass

    @contextmanager
    def pdf_path(self, key: str) -> Iterator[Path]:
        with TemporaryDirectory() as folder:
            path = Path(folder)/'source.pdf'
            path.write_bytes(self.objects[key])
            yield path

    def seed(self, cache: Cache, key: str) -> None:
        with cache.guard():
            saved = cache.find(key)
            if saved:
                for ref, _ in references(saved):
                    data = cache.read(ref)
                    if data is not None:
                        self.put(data)
                self.record = saved


class PrivateReader(Reader):
    def __init__(self, regular: Reader):
        super().__init__(MemoryCache(), fetch=regular.fetch, offline=regular.offline)
        self.regular = regular

    def open(self, value: str, mode: str = 'open', *, before_fetch: Callable[[int], None] | None = None) -> dict:
        # Swap only after success. An in-flight asset can finish using the old snapshot.
        with jobs.job(self):
            cache = MemoryCache()
            if (self.offline or self.regular.ep_preview or
                    (getattr(self.regular, 'wo_enabled', False) and self.regular.foreign(value))):
                doc = self.regular.private_snapshot(cache, value, mode)
            else:
                doc = Reader(cache, self.fetch, google_fetch=self.regular.google_transport()).open(
                    value, mode, before_fetch=before_fetch)
            self.cache = cache
            for ref in [doc.get(k) for k in ('text', 'pdf', 'preview')] + doc.get('drawings', {}).get('sheets', []):
                if ref:
                    ref['href'] = ref['href'].replace('/v1/', '/v1/private/', 1)
            return doc


class Sessions:
    TOTAL = 4
    PER_VISITOR = 2

    @classmethod
    def limit(cls, owner: str) -> int:
        return cls.PER_VISITOR if owner else cls.TOTAL

    def __init__(self, regular: Reader):
        self.regular = regular
        self.lock = Lock()
        self.tabs: dict[tuple[str, str], tuple[float, PrivateReader]] = {}

    def expire(self) -> None:
        with self.lock:
            now = monotonic()
            self.tabs = {key: pair for key, pair in self.tabs.items() if pair[0] > now}

    def start(self, owner: str) -> str:
        self.expire()
        token = secrets.token_urlsafe(32)
        with self.lock:
            if len(self.tabs) >= self.TOTAL or (owner and sum(key[0] == owner for key in self.tabs) >= self.limit(owner)):
                raise Capacity
            self.tabs[owner, fingerprint(token)] = monotonic() + IDLE, PrivateReader(self.regular)
        return token

    def get(self, owner: str, token: str, *, end: bool = False) -> PrivateReader | None:
        key = owner, fingerprint(token)
        with self.lock:
            pair = self.tabs.pop(key, None)
            if not pair or pair[0] <= monotonic():
                return None
            if not end:
                self.tabs[key] = monotonic() + IDLE, pair[1]
            return pair[1]
