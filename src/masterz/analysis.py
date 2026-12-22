"""Track analysis as one shared queue (owner, 2026-11-14).

Every request adds its tracks to the same queue: a crate opened, another one opened meanwhile, "analyse all". The
workers pick tracks at random, so every crate waiting moves forward together; each one's progress is read from
what's done. New measurements reach the cache every few seconds, not only at the end. While a mastering job runs,
nothing new starts (the tracks being measured finish), and it carries on after.
"""

import contextvars
import random
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path

from masterz.measure import measure
from masterz.report import WORKERS, cache_key, save_measurements, why_not_measured

SAVE_EVERY_S = 3


class Analysis:
    def __init__(self, paused=lambda: False):
        self.paused = paused  # True while a job (mastering, restoring, replacing) runs
        self.lock = threading.Lock()
        self.active = False
        self.run_id = 0
        self._reset()
        self.last_errors: list[str] = []  # the last finished run's failures, shown once

    def _reset(self):
        self.pending: list[Path] = []
        self.wanted: set[Path] = set()  # every track asked for in this run
        self.scopes: set[str] = set()  # what asked: the crates opened, "library" for "analyse all"
        self.finished: set[Path] = set()  # measured or failed
        self.current: set[Path] = set()  # being measured now
        self.errors: list[str] = []

    def add(self, paths: list[Path], scope: str) -> None:
        with self.lock:
            new = [p for p in paths if p not in self.wanted]
            if not new:
                if self.active:
                    self.scopes.add(scope)  # already queued by another crate: this one shows its progress too
                return
            if not self.active:
                self._reset()
                self.run_id += 1
                self.active = True
                # in the demo session of the request that started it (its measurements go to that session's cache)
                threading.Thread(target=contextvars.copy_context().run, args=(self._run,), daemon=True).start()
            self.scopes.add(scope)
            self.wanted.update(new)
            self.pending.extend(new)

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "running": self.active,
                "run": self.run_id,
                "wanted": set(self.wanted),
                "finished": set(self.finished),
                "current": set(self.current),
                "scopes": set(self.scopes),
                "errors": list(self.errors if self.active else self.last_errors),
            }

    def _run(self):
        futures: dict = {}
        new: dict[str, dict] = {}
        unsaved: list[Path] = []  # measured, counted as done once in the cache (a crate reloaded then sees it)
        last_save = time.monotonic()
        with ProcessPoolExecutor(WORKERS) as pool:
            while True:
                with self.lock:
                    while len(futures) < WORKERS and self.pending and not self.paused():
                        p = self.pending.pop(random.randrange(len(self.pending)))
                        futures[pool.submit(measure, p)] = p
                        self.current.add(p)
                    if not futures and not self.pending:
                        self.active = False  # an add() from now on starts a new run
                        self.last_errors = self.errors
                        break
                if not futures:  # paused
                    time.sleep(0.5)
                    continue
                done, _ = wait(futures, timeout=0.5, return_when=FIRST_COMPLETED)
                for f in done:
                    p = futures.pop(f)
                    try:
                        new[cache_key(p)] = f.result().to_dict()
                        unsaved.append(p)
                        failed = False
                    except Exception as e:  # one broken file must not stop the others
                        failed = True
                        with self.lock:
                            self.errors.append(f"{p}: {why_not_measured(e)}")
                    with self.lock:
                        self.current.discard(p)
                        if failed:
                            self.finished.add(p)
                if new and (time.monotonic() - last_save > SAVE_EVERY_S or not futures):
                    save_measurements(new)
                    with self.lock:
                        self.finished.update(unsaved)
                    new, unsaved = {}, []
                    last_save = time.monotonic()
