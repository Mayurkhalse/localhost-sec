"""
Distributed Background Worker Runner (Sprint 12).
Standalone entrypoint (`python -m backend.app.distributed.worker`) that processes
PostgreSQL-claimed distributed jobs and dispatches transactional outbox events with
graceful SIGTERM/SIGINT shutdown.
"""

import logging
import os
import signal
import socket
import time

from backend.app.distributed.jobs import distributed_job_service
from backend.app.distributed.outbox import outbox_service
from backend.db.postgres import get_db, init_db

logger = logging.getLogger("bastionx.worker")


class DistributedWorkerRunner:
    def __init__(self, worker_id: str | None = None, poll_interval_s: float = 0.5) -> None:
        self.worker_id = worker_id or os.getenv("BASTIONX_WORKER_ID") or f"{socket.gethostname()}-{os.getpid()}"
        self.poll_interval_s = max(0.1, poll_interval_s)
        self.running = True
        self.processed_jobs = 0

    def stop(self, *_args: object) -> None:
        logger.info("Worker %s received shutdown signal; draining current job...", self.worker_id)
        self.running = False

    def run_once(self) -> bool:
        """Processes at most one claimed job and dispatches pending outbox events."""
        did_work = False
        db_gen = get_db()
        db = next(db_gen)
        try:
            job = distributed_job_service.claim_next_job(db, worker_id=self.worker_id, lease_seconds=60)
            if job is not None:
                distributed_job_service.execute_claimed_job(db, job, worker_id=self.worker_id)
                self.processed_jobs += 1
                did_work = True
            outbox_res = outbox_service.dispatch_pending(db, limit=50)
            if outbox_res.get("dispatched", 0) > 0:
                did_work = True
        finally:
            db_gen.close()
        return did_work

    def run_forever(self) -> None:
        init_db()
        signal.signal(signal.SIGTERM, self.stop)
        signal.signal(signal.SIGINT, self.stop)
        logger.info("BastionX Distributed Worker %s started", self.worker_id)
        while self.running:
            try:
                did_work = self.run_once()
                if not did_work and self.running:
                    time.sleep(self.poll_interval_s)
            except Exception as exc:
                logger.warning("Worker %s loop error: %s", self.worker_id, exc)
                if self.running:
                    time.sleep(self.poll_interval_s)
        logger.info("Worker %s stopped cleanly (processed=%d)", self.worker_id, self.processed_jobs)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    DistributedWorkerRunner().run_forever()
