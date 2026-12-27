"""Storage fault injection around the flasher.

Every filesystem step of `journal.write_durably` (backup.bin, target.bin, journal.json) is numbered, recorded in the
trace and can be made to fail: once, or from there on (a disk that stays full). The engine is not changed: the
module's `open` and `os` are replaced while `Storage.installed()` is active. Simulated chip, synthetic images only.

    poetry run python fwtool/tests/fwtool_storage.py          check the committed fault matrix
    poetry run python fwtool/tests/fwtool_storage.py --write  record it again (only for a deliberate fix)
"""

import builtins
import errno
import hashlib
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import fwtool_trace as golden
from fwtool import journal
from fwtool.fake import Faults
from test_fwtool import BASE, RESOURCE

BASELINE = golden.GOLDEN.with_name("storage.json")
FILES = ("backup.bin", "target.bin", "journal.json")
# name: (bytes on the chip when the faulted stage starts is whatever the earlier stage left, stage run under faults)
SCENARIOS = ("apply", "resume", "restore")
MODES = ("once", "sticky")


class _File:
    def __init__(self, storage: "Storage", path: Path) -> None:
        self.storage, self.name = storage, path.name.removesuffix(".tmp")
        storage.step(self.name, "open")
        self.file = builtins.open(path, "wb")

    def __enter__(self) -> "_File":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.file.close()

    def write(self, data: bytes) -> int:
        self.storage.step(self.name, "write", partial=lambda: self.file.write(data[: len(data) // 2]))
        return self.file.write(data)

    def flush(self) -> None:
        self.file.flush()

    def fileno(self) -> int:
        self.storage.names[self.file.fileno()] = (self.name, "fsync")
        return self.file.fileno()


class _Os:
    """`os` as journal.py sees it while faults are installed."""

    def __init__(self, storage: "Storage") -> None:
        self.storage, self.O_RDONLY = storage, os.O_RDONLY

    def fsync(self, fd: int) -> None:
        self.storage.step(*self.storage.names[fd])
        os.fsync(fd)

    def replace(self, source: Path, target: Path) -> None:
        self.storage.step(Path(target).name, "replace", code=errno.EIO)
        os.replace(source, target)

    def open(self, path: Path, flags: int) -> int:
        self.storage.step(self.storage.last, "dir-open", code=errno.EIO)
        fd = os.open(path, flags)
        self.storage.names[fd] = (self.storage.last, "dir-fsync")
        return fd

    def close(self, fd: int) -> None:
        os.close(fd)


class Storage:
    def __init__(self, fail_at: int = 0, sticky: bool = False, trace: golden.Trace | None = None) -> None:
        self.fail_at, self.sticky, self.trace = fail_at, sticky, trace
        self.steps: list[str] = []
        self.names: dict[int, tuple[str, str]] = {}
        self.last = ""

    def step(self, name: str, kind: str, partial=None, code: int = errno.ENOSPC) -> None:
        self.last = name
        self.steps.append(f"{name}:{kind}")
        if self.trace is not None:
            self.trace.add("storage", name, kind)
        number = len(self.steps)
        if self.fail_at and (number == self.fail_at or (self.sticky and number > self.fail_at)):
            if partial and number == self.fail_at:
                partial()
            raise OSError(code, os.strerror(code))

    @contextmanager
    def installed(self):
        had = {name: journal.__dict__[name] for name in ("open", "os") if name in journal.__dict__}
        journal.open = lambda path, mode, opener=None: _File(self, path)
        journal.os = _Os(self)
        try:
            yield self
        finally:
            del journal.open
            journal.__dict__.update(had)


def files(session: Path) -> dict[str, str | None]:
    """What is under each final name: a digest (journal times removed), or None."""
    trace = golden.Trace(session)
    out = {}
    for name in FILES:
        path = session / name
        if not path.exists():
            out[name] = None
            continue
        data = path.read_bytes()
        if name == "journal.json":
            doc = json.loads(data)
            doc.pop("created")
            for event in doc["events"]:
                event.pop("time")
                event["detail"] = event["detail"].split(":")[0]  # library error wording
            data = json.dumps(doc, sort_keys=True).encode()
        out[name] = hashlib.sha256(data).hexdigest()
    del trace
    return out


class Run:
    """One faulted stage, keeping the chip and session so that a test can go on from them."""

    def __init__(self, work: Path, scenario: str, fail_at: int = 0, sticky: bool = False,
                 record_storage: bool = True) -> None:
        self.session = work / "session"
        self.trace = golden.Trace(self.session)
        faults = Faults(power_loss_at=3) if scenario != "apply" else None
        self.bridge = golden.Recorder(BASE, self.trace, faults)
        if scenario != "apply":
            golden._outcome(lambda: golden._engine(self.bridge).apply(RESOURCE, BASE, self.session))
            self.bridge.reconnect()
        self.start = bytes(self.bridge.memory)
        self.storage = Storage(fail_at, sticky, self.trace if record_storage else None)
        with self.storage.installed():
            self.outcome = golden._outcome(lambda: self.stage(scenario))
        self.trace.files()

    def stage(self, scenario: str) -> int:
        engine = golden._engine(self.bridge)
        if scenario == "apply":
            return engine.apply(RESOURCE, BASE, self.session)
        return getattr(engine, scenario)(self.session)

    def result(self) -> dict:
        return {"outcome": self.outcome, "calls": self.trace.calls, "trace": self.trace.digest.hexdigest(),
                "chip": hashlib.sha256(self.bridge.memory).hexdigest(), "files": files(self.session),
                "steps": len(self.storage.steps)}


def point(scenario: str, fail_at: int, sticky: bool) -> dict:
    with tempfile.TemporaryDirectory() as work, golden._guard_data():
        return Run(Path(work), scenario, fail_at, sticky).result()


def count(scenario: str) -> list[str]:
    """The storage steps of an unfaulted run."""
    with tempfile.TemporaryDirectory() as work, golden._guard_data():
        run = Run(Path(work), scenario)
        assert run.outcome.startswith("done"), run.outcome
        return run.storage.steps


def matrix() -> dict:
    out = {}
    for scenario in SCENARIOS:
        steps = count(scenario)
        points = [point(scenario, k, mode == "sticky") for mode in MODES for k in range(1, len(steps) + 1)]
        out[scenario] = {"steps": steps,
                         "matrix_sha256": hashlib.sha256(json.dumps(points, sort_keys=True).encode()).hexdigest()}
    return out


def main(argv: list[str]) -> int:
    import structlog

    structlog.configure(logger_factory=structlog.ReturnLoggerFactory(), processors=[lambda *_: ""])
    first = matrix()
    if "--write" in argv:
        if first != matrix():
            print("the matrix does not reproduce; nothing written")
            return 1
        BASELINE.write_text(json.dumps({"base_sha256": golden.inputs(), "scenarios": first}, indent=1) + "\n")
        print(f"written {BASELINE}")
        return 0
    held = json.loads(BASELINE.read_text())["scenarios"]
    bad = [name for name in SCENARIOS if held.get(name) != first[name]]
    print(f"differing: {bad}" if bad else f"{len(first)} storage fault matrices match")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
