"""Local workspaces with atomic private writes, locks and inactivity expiry."""

import fcntl
import os
import re
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from pydantic import Field, ValidationError

from .errors import AppError
from .schemas import Mode, Plan, Record, ShortText, Source, WorkspaceStatus

WORKSPACE = re.compile(r"^w-[0-9a-f]{32}$")
DEFAULT_TTL = 24 * 60 * 60


class Workspace(Record):
    id: str
    title: ShortText
    mode: Mode
    status: WorkspaceStatus = "imported"
    revisions: list[Source] = Field(min_length=1, max_length=50)
    plans: list[Plan] = Field(default_factory=list, max_length=100)
    marked: dict[str, list[tuple[int, int]]] = Field(default_factory=dict, max_length=50)
    touched: float

    @property
    def source(self) -> Source:
        return self.revisions[-1]

    @property
    def plan(self) -> Plan | None:
        return self.plans[-1] if self.plans else None


class Store:
    def __init__(self, directory: Path | None = None, ttl: int = DEFAULT_TTL):
        self.directory = directory or Path(
            os.environ.get(
                "REQUIREMENTS_DATA_DIR",
                str(
                    Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
                    / "requirements-to-tasks-agent"
                ),
            )
        )
        self.ttl = ttl

    def create(self, title: str, source: Source, mode: Mode) -> Workspace:
        self.expire()
        workspace = Workspace(
            id=f"w-{uuid4().hex}",
            title=title,
            mode=mode,
            revisions=[source],
            touched=time.time(),
        )
        self.save(workspace)
        return workspace

    def _data(self, identity: str) -> Path:
        if not WORKSPACE.fullmatch(identity):
            raise _unavailable()
        return self.directory / f"{identity}.json"

    def save(self, workspace: Workspace) -> None:
        workspace.touched = time.time()
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        target = self._data(workspace.id)
        pending = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                prefix=".workspace-",
                dir=self.directory,
                delete=False,
            ) as stream:
                pending = Path(stream.name)
                stream.write(workspace.model_dump_json())
                stream.flush()
                os.fsync(stream.fileno())
            pending.replace(target)
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)

    @contextmanager
    def _lock(self, identity: str) -> Iterator[Path]:
        data = self._data(identity)
        if not data.is_file():
            raise _unavailable()
        lock_name = self.directory / f"{identity}.lock"
        descriptor = os.open(lock_name, os.O_CREAT | os.O_RDWR, 0o600)
        with os.fdopen(descriptor, "rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not data.is_file():
                raise _unavailable()
            yield data

    @contextmanager
    def access(self, identity: str) -> Iterator[Workspace]:
        with self._lock(identity) as data:
            try:
                workspace = Workspace.model_validate_json(data.read_bytes())
            except ValidationError as error:
                raise AppError(
                    "WORKSPACE_INVALID", "The stored workspace could not be read.", 500
                ) from error
            if time.time() - workspace.touched >= self.ttl:
                data.unlink(missing_ok=True)
                raise _unavailable()
            # On successful read-only access, update the last-activity time.
            yield workspace
            if data.is_file():
                self.save(workspace)

    def delete(self, identity: str) -> None:
        with self._lock(identity) as data:
            data.unlink()

    def expire(self) -> None:
        for path in self.directory.glob("w-*.json"):
            try:
                if time.time() - path.stat().st_mtime < self.ttl:
                    continue
                with self._lock(path.stem):
                    if time.time() - path.stat().st_mtime >= self.ttl:
                        path.unlink()
            except (AppError, FileNotFoundError):
                continue


def _unavailable() -> AppError:
    return AppError(
        "WORKSPACE_EXPIRED", "This workspace expired, was deleted, or does not exist.", 410
    )
