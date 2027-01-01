"""Counting things in memory. The server runs as one process; counts start over when it restarts."""

from __future__ import annotations

import math
import threading
import time
from collections import deque

from .lang import many


class Limiter:
    """Allows `limit` events per key within `window` seconds."""

    def __init__(self, limit: int, window: float):
        self.limit, self.window = limit, window
        self._events: dict[object, deque[float]] = {}
        self._lock = threading.Lock()

    def wait(self, key) -> int:
        """Seconds until another event is allowed; 0 if one is allowed now."""
        now = time.monotonic()
        with self._lock:
            q = self._events.get(key)
            while q and q[0] <= now - self.window:
                q.popleft()
            if not q:
                self._events.pop(key, None)
                return 0
            return 0 if len(q) < self.limit else max(1, math.ceil(q[0] + self.window - now))

    def count(self, key) -> None:
        now = time.monotonic()
        with self._lock:
            if len(self._events) > 50_000:                           # don't grow without bound under a flood of keys
                self._events = {k: q for k, q in self._events.items() if q[-1] > now - self.window}
            self._events.setdefault(key, deque()).append(now)

    def clear(self, key=None) -> None:
        with self._lock:
            self._events.clear() if key is None else self._events.pop(key, None)


wrong_passwords_account = Limiter(5, 15 * 60)                        # (username, address)
wrong_passwords_address = Limiter(20, 15 * 60)                       # address
signups = Limiter(10, 3600)                                          # address

joining_account = Limiter(10, 3600)                                  # user: signing up for tournaments
joining_address = Limiter(60, 3600)                                  # address: a whole club may be on the same Wi-Fi
applications = Limiter(10, 86400)                                    # user: asking to join clubs
invitations = Limiter(20, 86400)                                     # user: links from people who only have an account
casual_games = Limiter(20, 3600)                                     # user: opening tables
messages = Limiter(60, 3600)                                         # user
new_conversations = Limiter(20, 86400)                               # user: people they never wrote with
tries = Limiter(10, 3600)                                            # user: notifications to try whether they work
comments = Limiter(30, 3600)                                         # user
club_messages = Limiter(5, 86400)                                    # club: messages to everyone in it

look_ups = Limiter(30, 3600)                                         # user: people and clubs on other servers
inbox = Limiter(600, 60)                                             # address: what another server sends

api_key = Limiter(300, 60)                                           # key
api_address = Limiter(300, 60)                                       # address: requests to the API without a key
app_codes = Limiter(60, 600)                                         # address: apps that ask to sign somebody in. A game's server may ask for many people
wrong_app_codes = Limiter(10, 900)                                   # user


backups = Limiter(10, 3600)                                          # user: each is a copy of the whole database


def minutes(seconds: int) -> str:
    return many("{n} minute", "{n} minutes", max(1, math.ceil(seconds / 60)))
