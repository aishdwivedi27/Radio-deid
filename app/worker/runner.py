"""The job worker: one background thread, one job and one study at a time (SPEC §1, §6.5, §8).
TR-ING-01, TR-REL-NF-01.

It holds a cross-process lock while it runs, so only one worker exists per data root. On start it recovers
(interrupted uploads failed, interrupted jobs queued to resume), then polls the jobs table. ``stop`` lets the
current study finish; the job then stays ``processing`` and resumes at the next start. Between jobs it
calls the daily housekeeping (``maintenance.retention.tick``) at most once a minute.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from filelock import Timeout

from app.services.context import ServiceContext
from app.services.jobs import create, run
from app.services.maintenance import retention

log = logging.getLogger(__name__)
POLL_S = 0.5
LOCK_RETRY_S = 5.0
HOUSEKEEPING_S = 60.0


class Worker:
    def __init__(self, ctx: ServiceContext, poll: float = POLL_S) -> None:
        self.ctx, self.poll = ctx, poll
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._main, name="deid-worker", daemon=True)
        self._next_housekeeping = 0.0

    def start(self) -> Worker:
        self._thread.start()
        return self

    def stop(self, timeout: float = 600.0) -> None:
        self._stop.set()
        self._thread.join(timeout)

    def run_pending(self) -> int:
        """Run every queued job now, in this thread (tests and the CLI). Returns the number run."""
        n = 0
        while not self._stop.is_set() and (job_id := create.claim_next(self.ctx)) is not None:
            run.run_job(self.ctx, job_id, self._stop.is_set)
            n += 1
        return n

    def _housekeeping(self) -> None:
        if time.monotonic() < self._next_housekeeping:
            return
        self._next_housekeeping = time.monotonic() + HOUSEKEEPING_S
        try:
            retention.tick(self.ctx)
        except Exception as exc:  # noqa: BLE001 - housekeeping never stops the worker; type name only
            log.error("retention purge error (%s)", type(exc).__name__)

    def _main(self) -> None:
        lock = create.worker_lock(self.ctx)
        while not self._stop.is_set():
            try:
                lock.acquire()
                break
            except Timeout:
                self._stop.wait(LOCK_RETRY_S)  # another instance holds the worker
        else:
            return
        try:
            create.recover(self.ctx)
            while not self._stop.is_set():
                try:
                    ran = self.run_pending()
                except Exception as exc:  # noqa: BLE001 - keep the worker alive; type name only
                    log.error("worker error (%s)", type(exc).__name__)
                    ran = 0
                self._housekeeping()
                if not ran:
                    self._stop.wait(self.poll)
        finally:
            lock.release()


def start_worker(ctx: ServiceContext) -> Callable[[], None]:
    worker = Worker(ctx).start()
    return worker.stop
