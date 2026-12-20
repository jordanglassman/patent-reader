"""One process-wide budget. Only aggregate counters survive completion."""
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Condition, local
from time import monotonic


class Busy(Exception):
    """The bounded queue is full or its waiting deadline expired."""


class Budget:
    def __init__(self, slots: int = 2, waiting: int = 10, timeout: float = 15):
        self.slots = slots
        self.waiting = waiting
        self.timeout = timeout
        self.condition = Condition()
        self.running: set[object] = set()
        self.queue: list[tuple[object, object]] = []
        self.thread = local()
        self.rejected = 0
        self.opens = 0
        self.seconds = 0.0
        self.slowest = 0.0

    @contextmanager
    def job(self, lane: object, *, background: bool = False) -> Iterator[None]:
        # A rebuild may call several processors on the same worker thread.
        if getattr(self.thread, 'active', False):
            yield
            return
        ticket = (object(), lane)
        with self.condition:
            # Admit in arrival order among runnable jobs. Repeated requests for
            # one edition cannot occupy both slots or block unrelated work.
            def ready() -> bool:
                return (len(self.running) < self.slots and
                        next((t for t in self.queue if t[1] not in self.running), None) == ticket)

            if background and (self.queue or self.running):
                raise Busy
            self.queue.append(ticket)
            try:
                if not ready() and (len(self.queue) > self.waiting or
                                    not self.condition.wait_for(ready, self.timeout)):
                    self.rejected += 1
                    raise Busy
                self.running.add(lane)
            finally:
                self.queue.remove(ticket)
                self.condition.notify_all()
        self.thread.active = True
        try:
            yield
        finally:
            self.thread.active = False
            with self.condition:
                self.running.remove(lane)
                self.condition.notify_all()

    @contextmanager
    def measure_open(self) -> Iterator[None]:
        start = monotonic()
        try:
            yield
        finally:
            duration = monotonic() - start
            with self.condition:
                self.opens += 1
                self.seconds += duration
                self.slowest = max(self.slowest, duration)

    def snapshot(self) -> dict:
        with self.condition:
            return dict(active=len(self.running), queued=len(self.queue), slots=self.slots,
                        queueLimit=self.waiting, rejected=self.rejected, opens=self.opens,
                        meanMs=round(self.seconds * 1000 / self.opens) if self.opens else None,
                        maxMs=round(self.slowest * 1000) if self.opens else None)


jobs = Budget()


def cpu_sample() -> tuple[int, int] | None:
    try:
        with Path('/proc/stat').open() as stream:
            ticks = list(map(int, stream.readline().split()[1:9]))
        return sum(ticks), ticks[3] + ticks[4]
    except (OSError, IndexError, ValueError):
        return None


_previous = cpu_sample()


def overview() -> dict:
    """Host utilization on Linux. Tests and local previews can run on macOS."""
    global _previous
    data = jobs.snapshot()
    data.update(cpuPercent=None, memoryUsed=None, memoryTotal=None)
    with jobs.condition:
        before, _previous = _previous, cpu_sample()
        if before and _previous and _previous[0] > before[0]:
            idle = (_previous[1] - before[1]) / (_previous[0] - before[0])
            data['cpuPercent'] = round(100 * min(1., max(0., 1 - idle)), 1)
    try:
        mem = {line.split(':')[0]: int(line.split()[1]) * 1024
               for line in Path('/proc/meminfo').read_text().splitlines()
               if line.startswith(('MemAvailable:', 'MemTotal:'))}
        data.update(memoryUsed=mem['MemTotal'] - mem['MemAvailable'], memoryTotal=mem['MemTotal'])
    except (OSError, IndexError, ValueError, KeyError):
        pass
    return data
