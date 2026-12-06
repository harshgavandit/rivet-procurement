import os
import time

from backend import workflow


def test_worker_is_healthy_only_with_a_recent_heartbeat(tmp_path, monkeypatch):
    heartbeat = tmp_path / "worker.heartbeat"
    monkeypatch.setattr(workflow, "WORKER_HEARTBEAT", heartbeat)
    assert not workflow.worker_healthy()
    heartbeat.touch()
    assert workflow.worker_healthy()
    stale = time.time() - 241
    os.utime(heartbeat, (stale, stale))
    assert not workflow.worker_healthy()
