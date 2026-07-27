from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable


logger = logging.getLogger(__name__)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _serialize_result(result: Any) -> dict[str, Any]:
    if result is None:
        return {}
    if isinstance(result, dict):
        return result
    if hasattr(result, "model_dump"):
        return result.model_dump()
    if hasattr(result, "dict"):
        return result.dict()
    return {"value": result}


def _format_error(exc: Exception) -> str:
    detail = getattr(exc, "detail", None)
    if detail:
        return str(detail)
    return str(exc) or type(exc).__name__


@dataclass
class AsyncTask:
    task_id: str
    kind: str
    status: str = "queued"
    createdAt: str = field(default_factory=_utc_now)
    startedAt: str | None = None
    finishedAt: str | None = None
    result: dict[str, Any] | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "kind": self.kind,
            "status": self.status,
            "createdAt": self.createdAt,
            "startedAt": self.startedAt,
            "finishedAt": self.finishedAt,
            "result": self.result,
            "error": self.error,
        }


_tasks: dict[str, AsyncTask] = {}
_lock = threading.Lock()


def submit_async_task(kind: str, fn: Callable[[], Any]) -> dict[str, Any]:
    task = AsyncTask(task_id=str(uuid.uuid4()), kind=kind)
    with _lock:
        _tasks[task.task_id] = task

    thread = threading.Thread(
        target=_run_task,
        args=(task.task_id, fn),
        name=f"async-task-{kind}-{task.task_id[:8]}",
        daemon=True,
    )
    thread.start()
    return task.to_dict()


def get_async_task(task_id: str) -> dict[str, Any] | None:
    with _lock:
        task = _tasks.get(task_id)
        return task.to_dict() if task else None


def _run_task(task_id: str, fn: Callable[[], Any]) -> None:
    with _lock:
        task = _tasks[task_id]
        task.status = "running"
        task.startedAt = _utc_now()

    try:
        result = fn()
    except Exception as exc:
        logger.exception("Async task failed. task_id=%s kind=%s", task_id, task.kind)
        with _lock:
            task = _tasks[task_id]
            task.status = "failed"
            task.error = _format_error(exc)
            task.finishedAt = _utc_now()
        return

    with _lock:
        task = _tasks[task_id]
        task.status = "completed"
        task.result = _serialize_result(result)
        task.finishedAt = _utc_now()
