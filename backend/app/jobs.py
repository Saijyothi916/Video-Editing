"""A tiny background job runner with progress, used for every long operation."""
from __future__ import annotations

import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="job")
_jobs: dict[str, "Job"] = {}
_lock = threading.Lock()


class Cancelled(Exception):
    pass


class Job:
    def __init__(self, kind: str, project: str | None, label: str):
        self.id = "j_" + uuid.uuid4().hex[:10]
        self.kind = kind
        self.project = project
        self.label = label
        self.status = "queued"   # queued | running | done | error | cancelled
        self.progress = 0.0
        self.message = ""
        self.result: Any = None
        self.error: str | None = None
        self.created = time.time()
        self.finished: float | None = None
        self.cancel_requested = False

    def update(self, progress: float | None = None, message: str | None = None) -> None:
        if self.cancel_requested:
            raise Cancelled()
        if progress is not None:
            self.progress = max(0.0, min(1.0, float(progress)))
        if message is not None:
            self.message = message

    def to_dict(self) -> dict:
        return {"id": self.id, "kind": self.kind, "project": self.project, "label": self.label,
                "status": self.status, "progress": round(self.progress, 4), "message": self.message,
                "result": self.result, "error": self.error, "created": self.created,
                "finished": self.finished}


def submit(kind: str, fn: Callable[..., Any], *args, project: str | None = None,
           label: str = "", **kwargs) -> Job:
    job = Job(kind, project, label or kind)
    with _lock:
        _jobs[job.id] = job

    def run():
        job.status = "running"
        try:
            job.result = fn(job, *args, **kwargs)
            job.progress = 1.0
            job.status = "done"
        except Cancelled:
            job.status = "cancelled"
        except Exception as e:  # report, never crash the server
            job.status = "error"
            job.error = f"{type(e).__name__}: {e}"
            job.message = job.error
            traceback.print_exc()
        finally:
            job.finished = time.time()

    _pool.submit(run)
    return job


def run_inline(fn: Callable[..., Any], *args, **kwargs) -> Any:
    """Run a job function synchronously (tests, nested steps)."""
    return fn(Job("inline", None, "inline"), *args, **kwargs)


def get(job_id: str) -> Job | None:
    return _jobs.get(job_id)


def cancel(job_id: str) -> bool:
    j = _jobs.get(job_id)
    if j and j.status in ("queued", "running"):
        j.cancel_requested = True
        return True
    return False


def list_jobs(project: str | None = None) -> list[dict]:
    with _lock:
        js = [j for j in _jobs.values() if project is None or j.project == project]
    return [j.to_dict() for j in sorted(js, key=lambda j: j.created, reverse=True)[:50]]
