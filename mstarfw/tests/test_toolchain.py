"""`mstarfw toolchain`: synthetic bytes (no fixture files); real-library checks skip when the firmware files are absent."""

import json
from pathlib import Path

import pytest

from mstarfw import synthetic
from mstarfw.commands import toolchain as cmd
from mstarfw.image import toolchain as tc

LIB = Path(__file__).resolve().parents[2] / "firmware-library" / "mstar" / "mst9u4"
# A hand-written 8051 start-up sequence of the shape of the Keil C51 compiler idiom (our own bytes, no firmware excerpt):
# IDATA clear loop, XDATA clear loop, then a few setup instructions. `toolchain.IDIOMS` is the pattern under test.
KEIL_INIT = b"".join((
    b"\x78\xff", b"\xe4", b"\xf6", b"\xd8\xfd",                       # MOV R0,#0xff; CLR A; MOV @R0,A; DJNZ R0,loop
    b"\x90\x50\x00", b"\x7f\x00", b"\x7e\x30",                     # MOV DPTR,#0x5000; MOV R7,#0; MOV R6,#0x30
    b"\xe4", b"\xf0", b"\xa3", b"\xdf\xfc", b"\xde\xfa",             # CLR A; MOVX @DPTR,A; INC DPTR; DJNZ R7; DJNZ R6
    b"\x75\x1d\x28", b"\x75\x88\x02", b"\x01\x23\x45",             # MOV 0x1d,#0x28; MOV 0x88,#2; AJMP 0x123; ORL-like pad byte
))


def test_raw_scan_finds_gcc_comment_and_nothing_more_than_the_match():
    blob = b"\x00junk\x00GCC: (GNU) 4.1.2\x00after-text-not-reported\x00" + b"\xff" * 16
    res = tc.scan(blob)
    gcc = [f for f in res["findings"] if f.kind == "gcc"]
    assert [f.text for f in gcc] == ["GCC: (GNU) 4.1.2"]
    assert gcc[0].offset == blob.index(b"GCC:") and gcc[0].partition == "raw" and gcc[0].evidence == "[C]"
    assert not res["parsed"] and all(len(f.text) <= tc.MAXLEN for f in res["findings"])


def test_kinds_libs_dates_and_flags():
    blob = b"\x00".join([b"newlib 1.16.0", b"ThreadX 5.1", b"inflate 1.2.3 Copyright 1995", b"Mar 14 2023", b"clang version 14.0.0", b"-Os", b"C51 COMPILER V9.59"]) + b"\x00"
    kinds = {f.kind: f.text for f in tc.scan(blob)["findings"]}
    assert kinds["libc"].startswith("newlib 1.16.0") and kinds["rtos"].startswith("ThreadX") and kinds["zlib"].startswith("inflate 1.2.3")
    assert kinds["build-date"] == "Mar 14 2023" and kinds["clang"].startswith("clang version 14") and kinds["compiler-flag"] == "-Os" and kinds["keil-c51"].startswith("C51 COMPILER V9.59")


def test_pm_idiom_is_inferred_not_certain():
    res = tc.scan(b"\xff" * 64 + KEIL_INIT + b"\xff" * 64)
    hits = [f for f in res["findings"] if f.kind in ("keil-c51", "c51-family")]
    assert hits and all(f.evidence == "[I]" for f in hits)


def test_absent_toolchain_is_reported_as_absent():
    res = tc.scan(synthetic.build_image())
    assert res["parsed"] and not any(f.kind in ("gcc", "clang", "dwarf-producer") for f in res["findings"])
    assert tc.summary(res)["compiler"] == []


def test_secure_and_key_partitions_are_skipped():
    res = tc.scan(synthetic.build_image())
    names = {a.what[10:14] for a in res["left_out"] if a.what.startswith("partition ")}
    assert "0109" in names and names <= {"0109", "010f", "0817", "0827"}


def test_report_json_contract(tmp_path):
    rep = cmd.build_report(b"GCC: (GNU) 4.1.2\x00", "x", kind="gcc")
    assert rep.command == "toolchain" and rep.data["summary"]["compiler"] == ["GCC: (GNU) 4.1.2"]
    assert json.dumps(rep.data)  # serialisable
    assert all(f["kind"] == "gcc" for f in rep.data["findings"])


@pytest.mark.skipif(not (LIB / "dell-up2718q").is_dir(), reason="firmware library absent")
def test_real_dell_image_has_keil_style_pm_startup_and_no_gcc_string():
    files = sorted((LIB / "dell-up2718q").glob("*full-dump*.bin"))
    if not files:
        pytest.skip("Dell full dump absent")
    res = tc.scan(files[0].read_bytes())
    assert res["parsed"]
    assert not any(f.kind == "gcc" for f in res["findings"])
    assert any(f.kind == "keil-c51" and f.evidence == "[I]" for f in res["findings"])
