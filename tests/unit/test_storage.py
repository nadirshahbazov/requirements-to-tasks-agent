"""Exercise private persistence and cross-process workspace locks."""

import os
import subprocess
import sys
import time

import pytest

from requirements_to_tasks_agent.ingestion import ingest
from requirements_to_tasks_agent.storage import Store


def test_read_renews_expiry_without_rewriting_json(tmp_path):
    store = Store(tmp_path, ttl=600)
    workspace = store.create("Source", ingest("Editors can archive drafts."), "demo")
    data = tmp_path / f"{workspace.id}.json"
    original = data.read_bytes()
    past = time.time() - 60
    os.utime(data, (past, past))
    previous_mtime = data.stat().st_mtime

    with store.access(workspace.id, write=False) as current:
        assert current.title == workspace.title
    assert data.read_bytes() == original
    assert data.stat().st_mtime > previous_mtime

    past = time.time() - 601
    os.utime(data, (past, past))
    store.expire()
    assert not list(tmp_path.iterdir())


def test_workspace_lock_serializes_another_process(tmp_path):
    store = Store(tmp_path)
    workspace = store.create("Uncommitted", ingest("Editors can archive drafts."), "demo")
    marker = tmp_path / "reader-started"
    script = """
import sys
from pathlib import Path
from requirements_to_tasks_agent.storage import Store
Path(sys.argv[3]).touch()
with Store(Path(sys.argv[1])).access(sys.argv[2], write=False) as workspace:
    print(workspace.title)
"""
    process = None
    try:
        with store.access(workspace.id) as editing:
            command = [sys.executable, "-c", script, str(tmp_path), workspace.id, str(marker)]
            process = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
            )
            deadline = time.monotonic() + 10
            while not marker.is_file() and process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.025)
            assert marker.is_file()
            with pytest.raises(subprocess.TimeoutExpired):
                process.communicate(timeout=0.2)
            editing.title = "Committed"

        stdout, stderr = process.communicate(timeout=10)
        assert process.returncode == 0, stderr
        assert stdout.strip() == "Committed"
    finally:
        if process and process.poll() is None:
            process.kill()
            process.communicate(timeout=10)
