"""Golden traces of the Python flasher.

A trace is every call the engine makes on its transport and its clock, in order, plus the session
files each time they change (journal times removed). It is kept as a count and a SHA-256, with the
final chip and the outcome. Simulated chip and synthetic images only.

    poetry run python fwtool/tests/fwtool_trace.py          check the committed traces
    poetry run python fwtool/tests/fwtool_trace.py --write  record them again (only for a deliberate fix)
"""

import hashlib
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]

from fwtool import disarm, flasher, layout, module, protected_guard  # noqa: E402
from fwtool.fake import FakeBridge, Faults  # noqa: E402
from fwtool.isp import IspFlash  # noqa: E402
from test_fwtool import BASE, RESOURCE, _words, patched  # noqa: E402
from test_trailer_commit import TARGET as TRAILER_TARGET  # noqa: E402

GOLDEN = HERE / "data" / "traces.json"


class Trace:
    def __init__(self, session: Path | None = None) -> None:
        self.digest, self.calls, self.session = hashlib.sha256(), 0, session
        self.seen: dict[str, tuple[int, int]] = {}

    def add(self, *parts: object) -> None:
        self.calls += 1
        for part in parts:
            raw = part if isinstance(part, bytes) else repr(part).encode()
            self.digest.update(len(raw).to_bytes(4, "big") + raw)

    def files(self) -> None:
        """Add every session file that changed since the last look."""
        for name in ("backup.bin", "target.bin", "journal.json"):
            path = self.session / name if self.session else None
            if path is None or not path.exists():
                continue
            info = os.stat(path)
            if self.seen.get(name) == (info.st_ino, info.st_mtime_ns):
                continue
            self.seen[name] = (info.st_ino, info.st_mtime_ns)
            data = path.read_bytes()
            if name == "journal.json":
                doc = json.loads(data)
                doc.pop("created")
                for event in doc["events"]:
                    event.pop("time")
                data = json.dumps(doc, sort_keys=True).encode()
            self.add("file", name, hashlib.sha256(data).hexdigest())


class Recorder(FakeBridge):
    """The fake chip, recording what reaches it."""

    def __init__(self, image: bytes, trace: Trace, faults: Faults | None = None) -> None:
        self.trace = None
        super().__init__(image, faults)
        self.trace = trace

    def write(self, channel: int, data: bytes) -> None:
        self.trace.files()
        self.trace.add("write", channel, bytes(data))
        super().write(channel, data)

    def read(self, channel: int, length: int) -> bytes:
        self.trace.files()
        self.trace.add("read", channel, length)
        return super().read(channel, length)

    def set_speed(self, khz: int) -> None:
        self.trace.add("speed", khz)
        super().set_speed(khz)


def _isp(bridge: Recorder) -> IspFlash:
    return IspFlash(bridge, sleep=lambda seconds: bridge.trace.add("sleep", seconds))


def _engine(bridge: Recorder, **config) -> flasher.Flasher:
    return flasher.Flasher(_isp(bridge), flasher.Config(**{"link_frames": 3, **config}))


def _outcome(action) -> str:
    try:
        return f"done {action()}"
    except Exception as e:  # the class is part of the behaviour being recorded
        return type(e).__name__


def _upper(sector: int = 0xA10000) -> bytes:
    """BASE with data in a sector above 0x940000, far enough into its block for one command per page."""
    out = bytearray(BASE)
    out[sector + 0x3000 : sector + 0x4000] = (bytes(range(1, 251)) * 17)[: layout.SECTOR]
    return bytes(out)


FAST_TARGET = _upper()


@contextmanager
def _guard_data():
    """The synthetic protected-domains record tests/conftest.py files for the synthetic image, set here too so
    that a trace is the same from the command line and under pytest. Nothing but synthetic offsets."""
    record = {"family": "synthetic", "images": [{
        "image_sha256": None, "name": "synthetic", "table": "0x32080",
        "ranges": [{"domain": "hdcp", "kind": "partition", "space": "flash", "id": "0109", "start": "0x15e478",
                    "end": "0x17e480", "reason": "synthetic"}],
        "dangerous": [{"domain": "dangerous", "kind": "image", "space": "app-offset", "id": "synthetic-table",
                       "start": "0x30000", "end": "0x30040", "reason": "synthetic",
                       "sha256_16": hashlib.sha256(_words(2, 200_000)[0x30000:0x30040]).hexdigest()[:16]}]}]}
    real = protected_guard.load_data
    protected_guard.load_data = lambda directory=protected_guard.DATA_DIR: [record]
    try:
        yield
    finally:
        protected_guard.load_data = real


def _run(work: Path, target: bytes, *, then: str = "", faults: Faults | None = None, chip: bytes = BASE,
         boot: bool = False, **config) -> dict:
    session = work / "session"
    trace = Trace(session)
    bridge = Recorder(chip, trace, faults)
    steps = [_outcome(lambda: _engine(bridge, **config).apply(target, BASE, session, allow_boot_critical=boot))]
    if then:
        bridge.reconnect()
        steps.append(_outcome(lambda: getattr(_engine(bridge, **config), then)(session)))
    trace.files()
    return {"outcome": steps, "calls": trace.calls, "trace": trace.digest.hexdigest(),
            "chip": hashlib.sha256(bridge.memory).hexdigest()}


def _disarm(_work: Path) -> dict:
    image = bytearray(BASE)
    image[layout.MODULE_AREA : layout.MODULE_AREA + 4] = module.MAGIC
    trace = Trace()
    bridge = Recorder(bytes(image), trace)
    outcome = _outcome(lambda: disarm.run(lambda: (_isp(bridge), lambda: None), write=True, wait=0,
                                          clock=lambda: 0.0, sleep=lambda s: trace.add("sleep", s)).value)
    return {"outcome": [outcome], "calls": trace.calls, "trace": trace.digest.hexdigest(),
            "chip": hashlib.sha256(bridge.memory).hexdigest()}


SCENARIOS = {
    "rehearsal": lambda w: _run(w, BASE),
    "apply": lambda w: _run(w, RESOURCE),
    "apply-upper": lambda w: _run(w, FAST_TARGET),
    "apply-upper-fast-pages": lambda w: _run(w, FAST_TARGET, fast_pages=True),
    "apply-trailer-locked-span": lambda w: _run(w, TRAILER_TARGET, locked_span=True),
    "apply-refused-trailer": lambda w: _run(w, TRAILER_TARGET),
    "apply-boot-critical": lambda w: _run(w, patched("app"), boot=True),
    "apply-refused-boot-critical": lambda w: _run(w, patched("app")),
    "power-loss-resume": lambda w: _run(w, RESOURCE, faults=Faults(power_loss_at=3), then="resume"),
    "power-loss-restore": lambda w: _run(w, RESOURCE, faults=Faults(power_loss_at=3), then="restore"),
    "usb-drop-resume": lambda w: _run(w, RESOURCE, faults=Faults(usb_drop_at=2000), then="resume"),
    "stuck-erase": lambda w: _run(w, RESOURCE, faults=Faults(stuck_erase={0x1A2000, 0x2C2000, 0x2D0000})),
    "apply-then-restore": lambda w: _run(w, RESOURCE, then="restore"),
    "quick-disarm": _disarm,
}


def record(name: str) -> dict:
    with tempfile.TemporaryDirectory() as work, _guard_data():
        return SCENARIOS[name](Path(work))


def inputs() -> str:
    """The synthetic base depends on the zlib that built it; traces only compare on the same bytes."""
    return hashlib.sha256(BASE).hexdigest()


def main(argv: list[str]) -> int:
    import structlog

    structlog.configure(logger_factory=structlog.ReturnLoggerFactory(), processors=[lambda *_: ""])
    first = {name: record(name) for name in SCENARIOS}
    if "--write" in argv:
        if first != {name: record(name) for name in SCENARIOS}:
            print("the traces do not reproduce; nothing written")
            return 1
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text(json.dumps({"base_sha256": inputs(), "scenarios": first}, indent=1) + "\n")
        print(f"written {GOLDEN}")
        return 0
    held = json.loads(GOLDEN.read_text())
    bad = [name for name in SCENARIOS if held["scenarios"].get(name) != first[name]]
    print(f"differing: {bad}" if bad else f"{len(first)} traces match")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
