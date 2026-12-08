"""Fixed-window limits (E4, E9; C10, C27; T-25, T-26, T-28), kept in the web process's memory.

Sign-in attempts are counted before the password or code is checked and given back on success, so
parallel guesses can't all slip in before the first failure is recorded. Counters reset when
the web process restarts, and `web` must run as one process.
"""

from collections.abc import Callable
from threading import Lock
from time import monotonic

from backend.common import settings

WINDOW_SECONDS = 15 * 60
ACCOUNT_FAILURES = 5
# Docker Desktop can show every browser as one address, so this is well above the account limit.
IP_FAILURES = 30


class FixedWindow:
    def __init__(
        self, limit: int, seconds: float = WINDOW_SECONDS, clock: Callable[[], float] = monotonic
    ) -> None:
        self.limit = limit
        self._seconds = seconds
        self._clock = clock
        self._lock = Lock()
        self._windows: dict[str, tuple[float, int]] = {}  # key -> (window end, attempts)

    def take(self, key: str) -> int:
        """Count one attempt and return how many this window has had. Over `limit`: refuse."""
        now = self._clock()
        with self._lock:
            self._windows = {k: w for k, w in self._windows.items() if w[0] > now}
            end, used = self._windows.get(key, (now + self._seconds, 0))
            self._windows[key] = (end, used + 1)
            return used + 1

    def give_back(self, key: str) -> None:
        with self._lock:
            if key in self._windows:
                end, used = self._windows[key]
                self._windows[key] = (end, max(0, used - 1))

    def clear(self, key: str) -> None:
        with self._lock:
            self._windows.pop(key, None)


passwords_by_account = FixedWindow(ACCOUNT_FAILURES)
codes_by_account = FixedWindow(ACCOUNT_FAILURES)
by_ip = FixedWindow(IP_FAILURES)

messages_per_minute = FixedWindow(settings.AGENT_MESSAGES_PER_MINUTE, 60)
messages_per_day = FixedWindow(settings.AGENT_MESSAGES_PER_DAY, 24 * 60 * 60)
uploads_per_hour = FixedWindow(settings.UPLOADS_PER_HOUR, 60 * 60)
