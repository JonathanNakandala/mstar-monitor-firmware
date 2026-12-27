"""Reading a running monitor: the fence that lets only reads through, the way out, and the backup made with it."""

import hashlib
import json
import signal

import pytest
from fwtool import backup, flashcopy, health, look, model, private, readonly, usb_bridge
from fwtool.fake import FakeBridge, SimMonitor
from fwtool.isp import DEBUG_CHANNEL, ISP_CHANNEL, HidTransport, IspFlash
from madeup import WHOLE, whole

QUIET = {"sleep": lambda _s: None, "read_timeout_ms": 5}


def rig(image=WHOLE, **kw):
    return SimMonitor(FakeBridge(image), **kw)


def untouched(bridge, image=WHOLE):
    return not (bridge.erased or bridge.programmed or bridge.hazards or bridge.wel) and bytes(bridge.memory) == image


@pytest.fixture
def place(tmp_path, monkeypatch):
    monkeypatch.setenv(private.ENV, str(tmp_path / "private"))
    return private.of("desk")


@pytest.fixture
def connected(monkeypatch):
    """`plug(monitor)`: that made-up monitor is the one on USB."""
    monkeypatch.setattr(readonly.time, "sleep", lambda _s: None)
    monkeypatch.setattr(model.time, "sleep", lambda _s: None)

    def plug(dev):
        monkeypatch.setattr(usb_bridge, "open_device", lambda: dev)
        monkeypatch.setattr(model, "open_confirmed", lambda: (model.confirm(dev, sleep=lambda _s: None), dev)[1])
        return dev

    return plug


# -- the fence --------------------------------------------------------------------------------------


def test_every_other_flash_command_and_length_is_refused():
    for opcode in range(256):
        for extra in range(6):
            frame = bytes([0x10, opcode]) + bytes(extra)
            if frame in (b"\x10\x9f", b"\x10\x05") or (opcode == 0x03 and extra >= 3):
                readonly.check_payload(frame)
            else:
                with pytest.raises(readonly.ForbiddenCommand):
                    readonly.check_payload(frame)


@pytest.mark.parametrize("payload", [
    b"\x10\x06", b"\x10\x20\x03\x30\x00", b"\x10\xd8\x00\x00\x00", b"\x10\x60", b"\x10\x02\x03\x30\x00\x55", b"SERDB",
    b"MSTAR\x10\x06", b"\x12\x10\x06", b"", b"\x10", b"\x10\x03\x00\x00\x00\x06", b"\x10\x03\x00\x00\x00" + bytes(257)])
def test_a_write_command_never_reaches_the_device(payload):
    dev = rig()
    with pytest.raises(readonly.ForbiddenCommand):
        usb_bridge.report_write(readonly.ReadOnlyDevice(dev), ISP_CHANNEL, payload)
    assert dev.sent == [] and not dev.payload


def test_erase_program_and_halt_are_refused_through_the_session():
    dev = rig()
    for attempt in (lambda f: f.erase_sector(0x33000), lambda f: f.program_page(0x33000, b"\0"), lambda f: f._command(b"\x06"),
                    lambda f: f.transport.write(DEBUG_CHANNEL, b"SERDB"), lambda f: f.transport.write(1, b"\x10\x06"),
                    lambda f: IspFlash(HidTransport(f.transport.device)).prepare_write()):
        with pytest.raises(readonly.ForbiddenCommand), readonly.session(dev, **QUIET) as reading:
            attempt(reading.flash)
    assert untouched(dev.bridge)


# -- the way out ------------------------------------------------------------------------------------


@pytest.mark.parametrize("error", [None, ValueError, KeyboardInterrupt, readonly.ForbiddenCommand])
def test_the_monitor_leaves_programming_mode_whatever_happens(error):
    dev = rig()
    try:
        with readonly.session(dev, **QUIET):
            assert dev.bridge.in_isp
            if error:
                raise error
    except BaseException as e:
        assert type(e) is error
    assert dev.bridge.resets == 1 and not dev.bridge.in_isp and dev.sent[-2:] == [b"\x12", b"\x24"] and dev.closed


def test_a_signal_ends_it_like_ctrl_c():
    dev = rig()
    with pytest.raises(KeyboardInterrupt, match="SIGTERM"), readonly.session(dev, **QUIET):
        signal.raise_signal(signal.SIGTERM)
    assert dev.bridge.resets == 1 and signal.getsignal(signal.SIGTERM) is signal.SIG_DFL


def test_a_lost_cable_is_reopened_for_the_reset(capsys):
    dev, gone = rig(), [2]
    real = dev.write

    def write(data):
        if data[1] == 0x92 and data[5] == 0x24 and gone[0]:
            gone[0] -= 1
            raise OSError("gone")
        return real(data)

    dev.write = write
    with readonly.session(dev, reopen=lambda: dev, **QUIET):
        pass
    assert dev.bridge.resets == 1 and "PROGRAMMING MODE" not in capsys.readouterr().err
    gone[0] = 99
    with readonly.session(dev, reopen=lambda: dev, **QUIET):
        pass
    assert "MAY STILL BE IN PROGRAMMING MODE" in capsys.readouterr().err


def test_a_wrong_or_busy_chip_is_not_read_but_reset():
    for change in ({"jedec": b"\xc2\x20\x19"}, {"status_register": 1}):
        dev = rig()
        for name, value in change.items():
            setattr(dev.bridge, name, value)
        with pytest.raises(readonly.NotReadable), readonly.session(dev, **QUIET):
            pytest.fail("the session was given out")
        assert dev.bridge.resets == 1


# -- the backup -------------------------------------------------------------------------------------


def test_a_backup_is_two_reads_with_a_manifest_and_writes_no_flash(place, connected, capsys):
    dev = connected(rig())
    assert backup.run(["flash", "--unit", "desk"]) == 0
    (out,) = place.kind("flash").iterdir()
    doc = json.loads((out / "manifest.json").read_text())
    assert doc["complete"] is True and doc["firmware"] == "M2T102" and doc["model"] == "Dell UP2718Q"
    assert (doc["route"], doc["chip_id"], doc["label"]) == ("usb", "c22018", "desk")
    assert set(doc["files"].values()) == {hashlib.sha256(WHOLE).hexdigest()}
    assert all((out / n).read_bytes() == WHOLE for n in flashcopy.READS) and not list(out.glob("*.partial"))
    assert untouched(dev.bridge) and dev.bridge.resets == 1
    shown = capsys.readouterr()
    assert hashlib.sha256(WHOLE).hexdigest() not in shown.out + shown.err and "record two-reads" in shown.out
    assert backup.run(["verify", str(out)]) == 0


def test_the_shown_record_command_works(place, connected, capsys):
    from fwtool import record

    connected(rig())
    assert backup.run(["flash", "--unit", "desk"]) == 0
    line = next(l for l in capsys.readouterr().out.splitlines() if "fwtool record" in l)
    import shlex

    assert record.run(shlex.split(line)[2:]) == 0
    assert (place.records / "ledger.json").is_file()


def test_two_reads_that_differ_are_no_backup(place, connected):
    dev = connected(rig())
    dev.bridge.faults.corrupt_read[0x500000] = 1
    assert backup.run(["flash", "--unit", "desk"]) == 1
    (out,) = place.kind("flash").iterdir()
    assert sorted(p.name for p in out.iterdir()) == ["manifest.json", "read-1.bin.partial", "read-2.bin.partial"]
    assert flashcopy.manifest(out)["complete"] is False and backup.run(["verify", str(out)]) == 1
    assert dev.bridge.resets == 1


def test_an_interrupted_backup_stays_partial(place, connected):
    seen = []

    def answer(data):
        seen.append(1)
        if len(seen) == 200:
            raise KeyboardInterrupt
        return data

    dev = connected(rig(answer=answer))
    assert backup.run(["flash", "--unit", "desk"]) == 130
    (out,) = place.kind("flash").iterdir()
    assert flashcopy.problems(out) and not list(out.glob("*.bin")) and dev.bridge.resets == 1


@pytest.mark.parametrize("image, why", [(whole(b"M2T1XX"), "firmware version"),
                                        (WHOLE[:0x2C2000] + bytes([WHOLE[0x2C2000] ^ 1]) + WHOLE[0x2C2001:], "trailer")])
def test_an_unsound_image_is_no_backup(place, connected, capsys, image, why):
    connected(rig(image))
    assert backup.run(["flash", "--unit", "desk"]) == 1
    assert why in capsys.readouterr().err


def test_a_monitor_whose_flash_would_not_start_is_left_running(place, connected, capsys):
    dead = WHOLE[:0x33800] + bytes(256) + WHOLE[0x33900:]
    dev = connected(rig(dead))
    assert backup.run(["flash", "--unit", "desk"]) == 1
    assert dev.bridge.resets == 0 and "NOT restarted" in capsys.readouterr().err


def test_nothing_is_opened_while_a_write_is_unfinished(place, connected, capsys):
    dev = connected(rig())
    session = place.create("sessions") / "one"
    session.mkdir()
    (session / "journal.json").write_text(json.dumps(journal(done=[4096])))
    for run in (lambda: backup.run(["flash", "--unit", "desk"]), lambda: look.run(["wake", "--unit", "desk"]),
                lambda: look.run(["status", "--unit", "desk"])):
        assert run() == 1 and "Do NOT reset" in capsys.readouterr().err
    assert dev.sent == []


def test_another_monitor_gets_no_programming_mode(place, connected):
    dev = connected(rig(capabilities=b"model(UP3218K)"))
    assert backup.run(["flash", "--unit", "desk"]) == 1
    assert b"MSTAR" not in dev.sent


# -- verify and info --------------------------------------------------------------------------------


@pytest.fixture
def made(place):
    return flashcopy.take(place, lambda at, n: WHOLE[at : at + n], route="usb", chunk=0x100000, chip_id="c22018",
                          say=lambda _t: None)


def test_a_changed_or_missing_file_is_found(made):
    assert flashcopy.problems(made) == []
    second = made / flashcopy.READS[1]
    data = bytearray(second.read_bytes())
    data[-1] ^= 1
    second.write_bytes(data)
    assert "changed" in flashcopy.problems(made)[0]
    second.rename(made / "x")
    assert "missing" in flashcopy.problems(made)[0]


def test_a_manifest_that_says_complete_is_not_believed(made):
    doc = json.loads((made / "manifest.json").read_text())
    dead = bytes(flashcopy.SIZE)
    for name in flashcopy.READS:
        (made / name).write_bytes(dead)
        doc["files"][name] = hashlib.sha256(dead).hexdigest()
    (made / "manifest.json").write_text(json.dumps(doc))
    assert flashcopy.problems(made)


def test_info_says_nothing_of_the_unit(made, capsys):
    assert backup.run(["info", str(made)]) == 0
    text = capsys.readouterr().out
    assert "private" in text and hashlib.sha256(WHOLE).hexdigest()[:8] not in text


def test_comparing_with_the_chip(made, place, connected, capsys):
    dev = connected(rig())
    command = ["verify", str(made), "--compare-chip", "--unit", "desk"]
    assert backup.run(command) == 0
    dev.bridge.memory[0x900000] ^= 1
    dev.bridge.resets = 0
    assert backup.run(command) == 3
    assert "1 sectors, from 0x900000" in capsys.readouterr().out and dev.bridge.resets == 1
    assert backup.run([*command[:-1], "other"]) == 1


# -- what counts as unfinished ----------------------------------------------------------------------


def journal(**kw):
    base = {"format_version": 3, "created": "2026-01-02T10:00:00", "complete": False, "in_progress": None, "done": [],
            "unsettled": [], "events": [], "simulated": None}
    return {**base, **kw}


def _write(place, name, doc):
    folder = place.create("sessions") / name
    folder.mkdir()
    (folder / "journal.json").write_text(json.dumps(doc))


START = [{"seq": 1, "time": "2026-01-02T10:05:00", "kind": "sector_start", "sector": 4096, "detail": ""}]


@pytest.mark.parametrize("doc, unfinished", [
    (journal(complete=True, done=[4096], events=START), False),
    (journal(events=START), True),
    (journal(in_progress=4096), True),
    (journal(unsettled=[4096], complete=True), True),
    (journal(format_version=2), True),
    (journal(), False),  # stopped before the first erase
    (journal(events=START, simulated=True), False),
])
def test_sessions(place, doc, unfinished):
    _write(place, "one", doc)
    assert bool(health.problems(place)) is unfinished


def test_a_later_whole_chip_match_settles_an_old_cut_session(place):
    _write(place, "one", journal(events=START))
    _write(place, "two", journal(complete=True, created="2026-01-03T10:00:00"))
    assert health.problems(place) == []


def test_a_repair_over_hdmi_and_unreadable_files_count_as_unfinished(place):
    folder = place.create("flash")
    (folder / "good.bin.recover.json").write_text(json.dumps({"plan": [4096], "writing": [], "baseline": True}))
    assert "HDMI" in health.problems(place)[0]
    _write(place, "bad", [])
    assert len(health.problems(place)) == 2


# -- wake -------------------------------------------------------------------------------------------


def test_wake_restarts_a_healthy_monitor_in_programming_mode(place, connected):
    dev = connected(rig())
    dev.bridge.in_isp = True
    assert look.run(["wake", "--unit", "desk"]) == 0
    assert dev.bridge.resets == 1 and untouched(dev.bridge)


def test_wake_leaves_a_running_monitor_alone(place, connected):
    dev = connected(rig(capabilities=b"model(OTHER)", number=1))
    assert look.run(["wake", "--unit", "desk"]) == 0
    assert b"MSTAR" not in dev.sent and dev.bridge.resets == 0


@pytest.mark.parametrize("image", [WHOLE[:0x33800] + bytes(256) + WHOLE[0x33900:], bytes(len(WHOLE))])
def test_wake_does_not_restart_what_would_not_start(place, connected, image):
    dev = connected(rig(image))
    dev.bridge.in_isp = True
    assert look.run(["wake", "--unit", "desk"]) != 0
    assert dev.bridge.resets == 0


def test_wake_does_not_reset_a_chip_that_does_not_answer(place, connected):
    dev = connected(rig())
    dev.bridge.in_isp, dev.bridge.jedec = True, b"\xff\xff\xff"
    assert look.run(["wake", "--unit", "desk"]) == 1
    assert dev.bridge.resets == 0


def test_identify_sends_questions_only(connected, capsys):
    dev = connected(rig())
    assert look.run(["identify"]) == 0 and "UP2718Q" in capsys.readouterr().out
    assert b"MSTAR" not in dev.sent
    connected(rig(capabilities=b"(model(UP3218K))"))
    assert look.run(["identify"]) == 1 and "UP3218K" in capsys.readouterr().out
