from __future__ import annotations

import threading
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Callable


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class JobState:
    running: bool = False
    operation: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    exit_code: int | None = None
    error: str | None = None


class JobManager:
    def __init__(self, handlers: dict[str, Callable[[], int]]) -> None:
        self._handlers = handlers
        self._lock = threading.Lock()
        self._state = JobState()

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return asdict(self._state)

    def start(self, operation: str) -> dict[str, object]:
        if operation not in self._handlers:
            raise KeyError(operation)
        with self._lock:
            if self._state.running:
                raise RuntimeError(
                    f"{self._state.operation or 'another operation'} is already running"
                )
            self._state = JobState(
                running=True,
                operation=operation,
                started_at=_now(),
            )
            accepted = asdict(self._state)
        thread = threading.Thread(
            target=self._execute,
            args=(operation,),
            name=f"librarian-{operation}",
            daemon=True,
        )
        thread.start()
        return accepted

    def _execute(self, operation: str) -> None:
        exit_code = 1
        error: str | None = None
        try:
            exit_code = self._handlers[operation]()
        except Exception as exc:  # pragma: no cover - defensive boundary
            error = f"{type(exc).__name__}: {exc}"
        with self._lock:
            self._state.running = False
            self._state.finished_at = _now()
            self._state.exit_code = exit_code
            self._state.error = error
