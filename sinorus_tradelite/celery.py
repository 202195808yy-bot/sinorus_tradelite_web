"""Celery application bootstrap (N5 — Async Task Queue over N7 Redis 7).

Provides a production Celery app when ``celery`` is installed (Docker / Cloud /
full virtualenv) and a transparent in-process fallback when running lightweight
local environments without the ``celery`` package installed.
"""
from __future__ import annotations

import logging
import os
from functools import wraps
from typing import Any, Callable

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sinorus_tradelite.settings")

logger = logging.getLogger(__name__)

try:
    from celery import Celery, shared_task as _celery_shared_task

    CELERY_AVAILABLE = True
    app = Celery("sinorus_tradelite")
    app.config_from_object("django.conf:settings", namespace="CELERY")
    app.autodiscover_tasks()

    def shared_task(*dargs: Any, **dkwargs: Any) -> Callable[..., Any]:
        return _celery_shared_task(*dargs, **dkwargs)

except ImportError:  # pragma: no cover - lightweight local venv without celery installed
    CELERY_AVAILABLE = False

    class _EagerAsyncResult:
        """Minimal AsyncResult-compatible wrapper for eager local execution."""

        def __init__(self, result: Any) -> None:
            self.result = result
            self.status = "SUCCESS"

        def get(self, timeout: float | None = None) -> Any:
            return self.result

        def successful(self) -> bool:
            return True

    class _FallbackTask:
        """Callable task wrapper exposing .delay() and .apply_async()."""

        def __init__(
            self,
            fn: Callable[..., Any],
            *,
            name: str | None = None,
            queue: str = "default",
            max_retries: int = 3,
            bind: bool = False,
        ) -> None:
            self._fn = fn
            self.name = name or f"{fn.__module__}.{fn.__name__}"
            self.queue = queue
            self.max_retries = max_retries
            self.bind = bind
            wraps(fn)(self)

        def __call__(self, *args: Any, **kwargs: Any) -> Any:
            if self.bind:
                return self._fn(self, *args, **kwargs)
            return self._fn(*args, **kwargs)

        def delay(self, *args: Any, **kwargs: Any) -> _EagerAsyncResult:
            return _EagerAsyncResult(self(*args, **kwargs))

        def apply_async(
            self,
            args: tuple[Any, ...] | list[Any] | None = None,
            kwargs: dict[str, Any] | None = None,
            **_options: Any,
        ) -> _EagerAsyncResult:
            return _EagerAsyncResult(self(*(args or ()), **(kwargs or {})))

        def retry(self, exc: Exception | None = None, **_kwargs: Any) -> None:
            if exc is not None:
                raise exc
            raise RuntimeError(f"Task {self.name} requested retry")

    class _FallbackCeleryApp:
        """Minimal Celery app stub used only when celery is not installed."""

        main = "sinorus_tradelite"

        def task(self, *dargs: Any, **dkwargs: Any) -> Callable[..., Any]:
            return shared_task(*dargs, **dkwargs)

    app = _FallbackCeleryApp()  # type: ignore[assignment]

    def shared_task(*dargs: Any, **dkwargs: Any) -> Callable[..., Any]:
        if len(dargs) == 1 and callable(dargs[0]) and not dkwargs:
            return _FallbackTask(dargs[0])

        def _decorator(fn: Callable[..., Any]) -> _FallbackTask:
            return _FallbackTask(
                fn,
                name=dkwargs.get("name"),
                queue=dkwargs.get("queue", "default"),
                max_retries=int(dkwargs.get("max_retries", 3)),
                bind=bool(dkwargs.get("bind", False)),
            )

        return _decorator


def enqueue_task(task: Any, *args: Any, **kwargs: Any) -> Any:
    """Dispatch a Celery task asynchronously with safe fallback to eager execution.

    If the broker (Redis 7) is unreachable in a local dev environment, logs a
    warning and executes synchronously so user-facing requests never fail.
    """
    from django.conf import settings

    if getattr(settings, "CELERY_TASK_ALWAYS_EAGER", True) or not CELERY_AVAILABLE:
        return task.delay(*args, **kwargs)

    try:
        return task.delay(*args, **kwargs)
    except Exception:
        logger.warning(
            "Celery broker unreachable for task %s; falling back to eager execution",
            getattr(task, "name", task),
            exc_info=True,
        )
        return task(*args, **kwargs)
