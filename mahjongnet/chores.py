"""What has to be done now and then, without anybody opening a page."""

from __future__ import annotations

import logging
import threading
import time

from . import backups, elsewhere, nights, partners, push
from .db import SessionLocal

log = logging.getLogger("uvicorn.error")
FIRST, REST = 60, 60                                                 # seconds. Nothing happens at once, as in tests
OFTEN, SELDOM = 60, 3600
CHORES = {push.remind: OFTEN, elsewhere.refresh_all: OFTEN, nights.extend_all: SELDOM, partners.refresh_all: SELDOM, backups.nightly: SELDOM}


class Chores:
    def __init__(self) -> None:
        self._stopping, self._thread = threading.Event(), None

    def start(self) -> None:
        if not self._thread:
            self._stopping.clear()
            self._thread = threading.Thread(target=self._run, name="mahjongnet-chores", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        if self._thread:
            self._thread.join(3)
            self._thread = None

    def _run(self) -> None:
        done = dict.fromkeys(CHORES, float("-inf"))
        wait = FIRST
        while not self._stopping.wait(wait):
            wait = REST
            for chore, every in CHORES.items():
                if time.monotonic() - done[chore] >= every - 1:
                    done[chore] = time.monotonic()
                    try:
                        with SessionLocal() as db:
                            chore(db)
                    except Exception:
                        log.exception("%s didn't work. It's tried again", chore.__name__)


chores = Chores()
