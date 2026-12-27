"""Journal format 3 (identity, events), v1/v2 compatibility, crash safety of the writer, session hygiene.
Fake bridge only; nothing here touches a device."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fwtool import flasher, journal as journal_mod
from fwtool.fake import FakeBridge, Faults, PowerLost
from fwtool.isp import IspFlash
from fwtool.journal import Journal, JournalError, refuse_repo_session
from test_fwtool import BASE, RESOURCE, reconnect

REPO = Path(__file__).resolve().parents[1]


def machine(image=BASE, faults=None):
    bridge = FakeBridge(image, faults)
    return bridge, flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None))


def make(**kw) -> Journal:
    return Journal(backup_sha256="a" * 64, target_sha256="b" * 64, plan=[0x1000, 0x2000], **kw)


def test_v3_round_trip(tmp_path):
    j = make(plan_id="p", policy_sha256="c" * 64, tool_version="t", family="dell", chip={"jedec": "c22018"},
             manifest_sha256="d" * 64, backup_check={"reread_matches": True, "boots": True, "detail": ""})
    j.record("sector_start", 0x1000)
    j.record("done", 0x1000)
    j.save(tmp_path)
    back = Journal.load(tmp_path)
    assert back.format_version == 3 and back.family == "dell" and back.chip == {"jedec": "c22018"}
    assert [(e.seq, e.kind, e.sector) for e in back.events] == [(1, "sector_start", 0x1000), (2, "done", 0x1000)]
    back.record("warning", detail="x")
    assert back.events[-1].seq == 3
    with pytest.raises(JournalError):
        back.record("explode")


def test_event_sequence_must_be_gapless(tmp_path):
    j = make()
    j.record("done", 1)
    j.record("done", 2)
    doc = json.loads(j.model_dump_json())
    doc["events"][1]["seq"] = 5
    (tmp_path / "journal.json").write_text(json.dumps(doc))
    with pytest.raises(JournalError):
        Journal.load(tmp_path)


def test_unknown_future_format_is_refused(tmp_path):
    doc = json.loads(make().model_dump_json())
    doc["format_version"] = 4
    (tmp_path / "journal.json").write_text(json.dumps(doc))
    with pytest.raises(JournalError):
        Journal.load(tmp_path)


@pytest.mark.parametrize("version", [1, 2])
def test_old_journals_load(tmp_path, version):
    doc = {"format_version": version, "created": "2026-01-01T00:00:00", "backup_sha256": "a" * 64,
           "target_sha256": "b" * 64, "plan": [4096], "done": [], "in_progress": None, "complete": False}
    if version == 2:
        doc.update(classes={"0x1000": "open"}, preflight_sha256="e" * 64, plan_id="p")
    (tmp_path / "journal.json").write_text(json.dumps(doc))
    j = Journal.load(tmp_path)
    assert j.format_version == version and j.events == [] and j.family is None
    j.save(tmp_path)
    assert Journal.load(tmp_path).format_version == 3


def test_v2_session_resumes_and_is_upgraded(tmp_path):
    bridge, engine = machine(faults=Faults(power_loss_at=9))
    with pytest.raises(PowerLost):
        engine.apply(RESOURCE, BASE, tmp_path / "s")
    session = tmp_path / "s"
    doc = json.loads((session / "journal.json").read_text())
    for key in ("policy_sha256", "tool_version", "family", "chip", "manifest_sha256", "backup_check", "events"):
        doc.pop(key)
    doc["format_version"] = 2
    (session / "journal.json").write_text(json.dumps(doc))
    engine = reconnect(bridge)
    engine.resume(session)
    assert bytes(bridge.memory) == RESOURCE
    j = Journal.load(session)
    assert j.format_version == 3 and j.complete and j.events


def test_apply_records_identity_backup_check_and_events(tmp_path):
    bridge, engine = machine()
    n = engine.apply(RESOURCE, BASE, tmp_path / "s")
    j = Journal.load(tmp_path / "s")
    assert j.tool_version and j.chip == {"jedec": "c22018"}
    assert j.backup_check["reread_matches"] is True and j.backup_check["boots"] is True
    kinds = [e.kind for e in j.events]
    assert kinds.count("sector_start") == n == kinds.count("done")
    assert [e.seq for e in j.events] == list(range(1, len(j.events) + 1))


def test_stop_is_recorded(tmp_path):
    bridge, engine = machine(faults=Faults(power_loss_at=9))
    with pytest.raises(PowerLost):
        engine.apply(RESOURCE, BASE, tmp_path / "s")
    j = Journal.load(tmp_path / "s")
    assert j.events[-1].kind == "stop" and j.events[-1].sector == j.in_progress


def test_unbootable_backup_is_recorded_as_warning(tmp_path, monkeypatch):
    from fwtool import loader_emu

    real = loader_emu.boot

    def boot(image):
        if image == BASE:  # the chip as read; the target still boots
            raise loader_emu.WouldNotBoot("synthetic")
        return real(image)

    monkeypatch.setattr(loader_emu, "boot", boot)
    bridge, engine = machine()
    engine.apply(RESOURCE, BASE, tmp_path / "s")
    j = Journal.load(tmp_path / "s")
    assert j.backup_check["boots"] is False and "synthetic" in j.backup_check["detail"]
    assert j.events[0].kind == "warning"


# -- crash safety of the writer ---------------------------------------------------------------

BOUNDARIES = ["open_tmp", "write", "fsync_file", "replace", "fsync_dir"]


class Crash(Exception):
    pass


def crashing(monkeypatch, boundary: str):
    """Make the writer die at `boundary`: the fault fires before that step runs, the state is what was on disk."""
    real_fsync, real_replace, state = os.fsync, os.replace, {"fsyncs": 0}

    def fsync(fd):
        state["fsyncs"] += 1
        if (boundary, state["fsyncs"]) in (("fsync_file", 1), ("fsync_dir", 2)):
            raise Crash(boundary)
        real_fsync(fd)

    def replace(a, b):
        if boundary == "replace":
            raise Crash(boundary)
        real_replace(a, b)

    monkeypatch.setattr(journal_mod.os, "fsync", fsync)
    monkeypatch.setattr(journal_mod.os, "replace", replace)
    if boundary == "write":
        class Torn:
            def __init__(self, f): self.f = f
            def write(self, data): self.f.write(data[: len(data) // 2]); raise Crash("write")
            def __getattr__(self, n): return getattr(self.f, n)
            def __enter__(self): return self
            def __exit__(self, *a): self.f.close()
        real_open = open
        monkeypatch.setattr(journal_mod, "open", lambda *a, **k: Torn(real_open(*a, **k)), raising=False)
    if boundary == "open_tmp":
        def refuse(*a, **k):
            raise Crash("open_tmp")
        monkeypatch.setattr(journal_mod, "open", refuse, raising=False)


@pytest.mark.parametrize("boundary", BOUNDARIES)
def test_crash_at_every_fsync_boundary_leaves_a_loadable_journal(tmp_path, monkeypatch, boundary):
    old = make()
    old.record("sector_start", 0x1000)
    old.save(tmp_path)
    new = old.model_copy(deep=True)
    new.done.append(0x1000)
    new.record("done", 0x1000)
    with monkeypatch.context() as m:
        crashing(m, boundary)
        with pytest.raises(Crash):
            new.save(tmp_path)
    got = Journal.load(tmp_path)
    # Before the rename the old journal stands; after it the new one does. Never a torn mixture.
    assert got.done == ([0x1000] if boundary == "fsync_dir" else [])
    assert [e.seq for e in got.events] == list(range(1, len(got.events) + 1))
    got.record("warning", detail="after crash")  # and it can carry on
    got.save(tmp_path)
    assert Journal.load(tmp_path).events[-1].detail == "after crash"


@pytest.mark.parametrize("boundary", BOUNDARIES)
def test_first_save_crash_never_leaves_a_torn_journal(tmp_path, monkeypatch, boundary):
    with monkeypatch.context() as m:
        crashing(m, boundary)
        with pytest.raises(Crash):
            make().save(tmp_path)
    if (tmp_path / "journal.json").exists():
        Journal.load(tmp_path)
    else:  # nothing durable yet: apply() refuses to reuse a directory holding backup.bin, and the chip is untouched
        with pytest.raises(JournalError):
            Journal.load(tmp_path)


# -- session hygiene ---------------------------------------------------------------------------

def test_session_inside_the_repo_is_refused(tmp_path):
    for bad in (REPO / "x-session", REPO / "firmware-library" / "s"):
        with pytest.raises(JournalError):
            refuse_repo_session(bad)
    link = tmp_path / "link"
    link.symlink_to(REPO)
    with pytest.raises(JournalError):
        refuse_repo_session(link / "sub")
    fake = tmp_path / "work"
    (fake / ".git").mkdir(parents=True)
    with pytest.raises(JournalError):
        refuse_repo_session(fake / "s")
    assert refuse_repo_session(tmp_path / "ok") == (tmp_path / "ok").resolve()


def test_apply_refuses_a_repo_session_before_touching_the_chip(tmp_path):
    bridge, engine = machine()
    with pytest.raises(flasher.Refused, match="outside the repository"):
        engine.apply(RESOURCE, BASE, REPO / "x05-never-created")
    assert not bridge.operations and not (REPO / "x05-never-created").exists()
