"""On-disk state of a write, so that an interrupted one is finished or undone, not forgotten."""

import os
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from . import private

NAME = "journal.json"
FORMAT_VERSION = 3  # v1 (no classes), v2 (reviewed-report hashes) and v3 (identity, events) all load
TOOL_VERSION = "fwtool-0"  # no packaged version yet: the journal format generation stands in for it
EVENT_KINDS = ("sector_start", "retry", "done", "warning", "stop")


class JournalError(Exception):
    pass


def _private(path: str, flags: int) -> int:
    """Sessions hold the whole chip: files for this user only."""
    return os.open(path, flags, 0o600)


def write_durably(path: Path, data: bytes) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with open(temporary, "wb", opener=_private) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temporary, path)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def refuse_repo_session(directory: Path) -> Path:
    """Resolve `directory` (symlinks included, existing or not) and refuse it where private files may not be
    (private.py: a git repository, a copy of this project, a cloud folder): a session holds a full chip backup.
    Returns the resolved path."""
    p = directory.expanduser().resolve()
    if reason := private.place_problem(p):
        raise JournalError(f"a session directory must live outside the repository: {reason}")
    return p


class Event(BaseModel):
    seq: int  # 1, 2, 3 ... with no gap; the list is append-only
    time: datetime = Field(default_factory=datetime.now)
    kind: Literal["sector_start", "retry", "done", "warning", "stop"]
    sector: int | None = None
    detail: str = ""


class Journal(BaseModel):
    format_version: int = FORMAT_VERSION
    created: datetime = Field(default_factory=datetime.now)
    backup_sha256: str
    target_sha256: str
    plan: list[int]
    done: list[int] = Field(default_factory=list)
    in_progress: int | None = None
    classes: dict[str, str] = Field(default_factory=dict)  # sector (hex) -> write class; v1 journals have none
    complete: bool = False
    restoring: bool = False  # the latest write of this session goes back to the backup: `resume` must not undo that
    # Sectors written with the bytes they already hold (`fwtool identity-rewrite`): backup and target are equal, so
    # nothing else says which sector a cut run was working on. Left out of the file when empty.
    rewrite: list[int] = Field(default_factory=list)
    # Sectors that were being written when a run stopped and have not been written and read back since:
    # `resume` and `restore` erase and write them again even if they read right. `in_progress` joins them when
    # the session is next opened. Left out of the file when empty.
    unsettled: list[int] = Field(default_factory=list)
    # A stray write was found and the chip is being put back to the backup (emergency.py): `resume` finishes that.
    # Left out of the file when false.
    emergency: bool = False
    # "no-programmer" when written on that route (noprog.py). Left out of the file otherwise. It never selects
    # the route: that is always the command's option.
    route: str | None = None
    # Hashes of the reviewed reports the write was started from ; None for a write without them.
    preflight_sha256: str | None = None
    plan_id: str | None = None
    build_report_sha256: str | None = None
    verify_report_sha256: str | None = None
    # v3
    policy_sha256: str | None = None
    tool_version: str | None = None
    family: str | None = None
    # Ledger evidence (fwtool record): whose chip, and whether any run of this session was on a simulated one.
    unit: str | None = None
    simulated: bool | None = None
    chip: dict[str, str | int] | None = None  # identity as read before the first erase, e.g. {"jedec": "c22018"}
    manifest_sha256: str | None = None
    # The backup was re-read from disk and hash-compared: {"reread_matches": bool, "boots": bool, "detail": str}
    backup_check: dict[str, bool | str] | None = None
    events: list[Event] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check(self) -> "Journal":
        if not 1 <= self.format_version <= FORMAT_VERSION:
            raise ValueError(f"journal format {self.format_version} is not known to this tool (knows 1..{FORMAT_VERSION})")
        if [e.seq for e in self.events] != list(range(1, len(self.events) + 1)):
            raise ValueError("journal events are not a gapless increasing sequence")
        return self

    def record(self, kind: str, sector: int | None = None, detail: str = "") -> Event:
        """Append an event (in memory; `save` makes it durable). The sequence number is the next one."""
        if kind not in EVENT_KINDS:
            raise JournalError(f"unknown event kind {kind!r}")
        event = Event(seq=len(self.events) + 1, kind=kind, sector=sector, detail=detail)
        self.events.append(event)
        return event

    def save(self, directory: Path) -> None:
        self.format_version = FORMAT_VERSION  # a resumed v1/v2 journal is written back as v3
        unused = {name for name, used in (("rewrite", self.rewrite), ("emergency", self.emergency),
                                         ("route", self.route), ("unsettled", self.unsettled)) if not used}
        write_durably(directory / NAME, self.model_dump_json(indent=2, exclude=unused or None).encode())

    @classmethod
    def load(cls, directory: Path) -> "Journal":
        try:
            return cls.model_validate_json((directory / NAME).read_text())
        except (OSError, ValueError, ValidationError) as e:
            raise JournalError(f"unusable journal in {directory}: {e}") from e
