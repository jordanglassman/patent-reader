"""Rolling limits for a single hosted worker. No addresses or document identifiers."""
from collections import Counter, deque
from math import ceil
from threading import Lock
from time import monotonic


class Limited(Exception):
    def __init__(self, seconds: int):
        self.seconds = seconds


class Window:
    def __init__(self, seconds: int, total: int, per_browser: int | None = None):
        self.seconds = seconds
        self.total = total
        self.per_browser = per_browser
        self.events: deque[tuple[float, str]] = deque()
        self.counts: Counter[str] = Counter()
        self.lock = Lock()

    def _expire(self, now: float) -> None:
        while self.events and self.events[0][0] <= now:
            _, owner = self.events.popleft()
            self.counts[owner] -= 1
            if not self.counts[owner]:
                del self.counts[owner]

    def expire(self) -> None:
        with self.lock:
            self._expire(monotonic())

    def take(self, owner: str = '') -> None:
        with self.lock:
            now = monotonic()
            self._expire(now)
            if self.per_browser and owner and self.counts[owner] >= self.per_browser:
                until = next(t for t, key in self.events if key == owner)
                raise Limited(ceil(until - now))
            if len(self.events) >= self.total:
                raise Limited(ceil(self.events[0][0] - now))
            self.events.append((now + self.seconds, owner))
            self.counts[owner] += 1


class Traffic:
    def __init__(self):
        self.requests = Window(60, 2400, 300)
        self.entry = Window(60, 30)
        self.forget = Window(60, 60)
        self.admin = Window(60, 240)
        self.activation = Window(60, 10)
        self.opens = Window(60, 120, 15)
        self.fetches = Window(3600, 600, 60)

    def expire(self) -> None:
        for window in (self.requests, self.entry, self.forget, self.admin, self.activation,
                       self.opens, self.fetches):
            window.expire()
