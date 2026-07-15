import time

import pytest

from librarian.jobs import JobManager


def test_job_manager_runs_operation() -> None:
    manager = JobManager({"analyze": lambda: 0})
    state = manager.start("analyze")
    assert state["running"] is True

    for _ in range(100):
        snapshot = manager.snapshot()
        if not snapshot["running"]:
            break
        time.sleep(0.005)

    assert snapshot["exit_code"] == 0
    assert snapshot["operation"] == "analyze"


def test_job_manager_rejects_parallel_jobs() -> None:
    def slow() -> int:
        time.sleep(0.05)
        return 0

    manager = JobManager({"refresh": slow})
    manager.start("refresh")
    with pytest.raises(RuntimeError):
        manager.start("refresh")
