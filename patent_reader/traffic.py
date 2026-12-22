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

    def take(self, owner: str = '', count: int = 1) -> None:
        """Reserve the entire batch or leave both rolling allowances untouched."""
        if count < 1:
            raise ValueError('Expected a positive reservation')
        with self.lock:
            now = monotonic()
            self._expire(now)
            if count > self.total or (owner and self.per_browser and count > self.per_browser):
                raise Limited(self.seconds)
            # Wait for enough events to expire in both windows, even when
            # the oldest event belongs to another browser.
            until = now
            needed = len(self.events) + count - self.total
            if needed > 0:
                until = self.events[needed - 1][0]
            if owner and self.per_browser:
                needed = self.counts[owner] + count - self.per_browser
                if needed > 0:
                    for expiry, key in self.events:
                        if key == owner:
                            needed -= 1
                            if needed == 0:
                                until = max(until, expiry)
                                break
            if until > now:
                raise Limited(ceil(until - now))
            self.events.extend([(now + self.seconds, owner)] * count)
            self.counts[owner] += count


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
