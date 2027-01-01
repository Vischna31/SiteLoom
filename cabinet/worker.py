from __future__ import annotations

import threading
import time

from django.db import close_old_connections, transaction

_started = False
_lock = threading.Lock()


def process_one() -> bool:
    from cabinet.models import AuditJob
    from cabinet.services import run_job

    close_old_connections()
    with transaction.atomic():
        job = (
            AuditJob.objects.select_for_update()
            .filter(status="queued")
            .order_by("created_at")
            .first()
        )
        if not job:
            return False
        job.status = "running"
        job.save(update_fields=["status"])
        job_id = job.id
    run_job(job_id)
    return True


def loop(stop_flag=None):
    while stop_flag is None or not stop_flag.is_set():
        try:
            worked = process_one()
        except Exception:
            worked = False
        if not worked:
            time.sleep(0.4)


def start_inline_worker():
    global _started
    with _lock:
        if _started:
            return
        _started = True
        thread = threading.Thread(target=loop, name="siteloom-worker", daemon=True)
        thread.start()
