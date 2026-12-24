"""Loopback-only EP and WO publications. No authenticated sources or hosted startup."""
from pathlib import Path
import re

import uvicorn
from fastapi import FastAPI

from epo_live import LiveReader
from patent_reader import wo
from patent_reader.api import create_app
from patent_reader.cache import Cache
from patent_reader.epo_transport import Budget, EpoClient
from patent_reader.private import MemoryCache
from patent_reader.service import Reader


class InternationalReader(LiveReader):
    wo_enabled = True

    def __init__(self, cache: Cache, client: EpoClient, google: wo.Client):
        super().__init__(cache, client)
        self.google = google

    def private_snapshot(self, cache: MemoryCache, value: str, mode: str) -> dict:
        return InternationalReader(cache, self.client, self.google).open(value)

    def open_related(self, active: Reader, requested: str, source: str, mode: str) -> dict:
        expected = wo.reference(active.cache, source, requested)
        token = wo.REFERENCE.set(expected)
        try:
            return active.open(requested, mode)
        finally:
            wo.REFERENCE.reset(token)

    def identifier(self, value: str) -> str:
        if re.match(r'(?:https://patents\.google\.com/patent/)?WO', value.strip(), re.I):
            return wo.key(value)
        return super().identifier(value)

    def processor(self, edition: str) -> str:
        return wo.VERSION if edition.startswith('WO') else super().processor(edition)

    def download(self, edition: str) -> dict:
        if edition.startswith('WO'):
            return wo.retrieve(self.cache, self.google, edition)
        return super().download(edition)

    def describe(self, record: dict, errors: dict) -> dict:
        wo.check_link(record)
        return super().describe(record, errors)


def local_app(folder: Path) -> FastAPI:
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    epo = EpoClient(Budget(folder/'ep-traffic.sqlite3'))
    google = wo.Client(Budget(folder/'wo-traffic.sqlite3', per_minute=12, allowance=1_000_000_000))
    reader = InternationalReader(Cache(folder/'library'), epo, google)
    return create_app(reader, session_tick=lambda: None)


if __name__ == '__main__':
    uvicorn.run(local_app(Path(__file__).parent/'runs'), host='127.0.0.1', port=18684, access_log=False)
