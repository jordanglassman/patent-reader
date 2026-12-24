"""Local and hosted publication routing. Keep US processing, streaming and source policy intact."""
from collections.abc import Callable
import re

from wo_live import InternationalReader
from . import sources, wo
from .cache import Cache
from .epo_transport import Budget, EpoClient
from .private import MemoryCache
from .service import Reader


class CombinedReader(Reader):
    wo_enabled = True

    def __init__(self, cache: Cache, *, offline: bool = False, fetch: Callable = sources.download,
                 us_reader: Reader | None = None):
        super().__init__(cache, fetch, offline)
        self.us_reader = us_reader
        folder = cache.index.parent
        self.international = InternationalReader(
            cache, EpoClient(Budget(folder / 'ep-traffic.sqlite3')),
            wo.Client(Budget(folder / 'wo-traffic.sqlite3', per_minute=12, allowance=1_000_000_000)))

    @staticmethod
    def foreign(value: str) -> bool:
        # Dispatch only. Each provider validates the complete input and builds its own URLs.
        return bool(re.match(r'(?:https://patents\.google\.com/patent/)?(?:EP|WO)', value.strip(), re.I))

    def open(self, value: str, mode: str = 'open', *, before_fetch: Callable | None = None) -> dict:
        if not self.foreign(value):
            if self.us_reader is not None:
                return self.us_reader.open(value, mode, before_fetch=before_fetch)
            return super().open(value, mode, before_fetch=before_fetch)
        with self.cache.guard():
            doc = self.international.open(value, 'cached' if self.offline else mode)
            self.cache.record_open(doc['edition'], None)
            return doc

    def open_related(self, active: Reader, requested: str, source: str, mode: str) -> dict:
        return self.international.open_related(active, requested, source, mode)

    def private_snapshot(self, cache: MemoryCache, value: str, mode: str) -> dict:
        if not self.foreign(value):
            if self.offline:
                return super().private_snapshot(cache, value, mode)
            return Reader(cache, self.fetch).open(value, mode)
        provider = self.international
        if self.offline:
            cache.seed(self.cache, provider.identifier(value))
        # Share only provider throttles. Private retrieval swaps in a fresh MemoryCache.
        return InternationalReader(cache, provider.client, provider.google).open(
            value, 'cached' if self.offline else mode)
