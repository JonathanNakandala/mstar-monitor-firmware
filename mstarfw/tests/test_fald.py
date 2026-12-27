"""`mstarfw fald info`: FALD config struct finder. Own harness: the command is attached to a private Typer, so these
tests do not depend on the registry. Synthetic applications (one struct per layout
generation) need no vendor image; the Dell test is skipped when the update image is absent.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from imagelib import REPO
from mstarfw import synthetic
from mstarfw.commands import fald as cmd
from mstarfw.image import edit
from mstarfw.image import fald as lib
from mstarfw.image.model import FirmwareImage
from mstarfw.report import validate

app = typer.Typer()
cmd.register(app)
runner = CliRunner()

LIB = REPO / "firmware-library/mstar/mst9u4"


# ---------------------------------------------------------------------------------------------------------------
# Synthetic structs, one per generation (field values chosen to be distinguishable)
# ---------------------------------------------------------------------------------------------------------------

def struct_for(gen: str, *, led=(24, 16), stats=(24, 16), rise=246, fall=244, lo=20, hi=54, speed=3, boot=0, glob=255,
               style=0x40, weights=(92, 48, 34, 0, 0), clamp=7) -> bytes:
    sh = {"A": 0, "B": 0, "C4": 4, "C8": 8}[gen]
    s = bytearray(0x60 + sh)
    s[0:4] = b"\x03\x00\x00\x00"
    if gen in ("A", "B"):
        s[4:8] = bytes([stats[0], stats[1], led[0], led[1]])
        s[0x0a] = 0 if gen == "A" else 1
    elif gen == "C4":
        s[4:8] = bytes([led[0], led[1], led[0], led[1]])
        s[8:12] = stats[0].to_bytes(2, "little") + stats[1].to_bytes(2, "little")
    else:
        for o, v in ((4, led[0]), (6, led[1]), (8, led[0]), (10, led[1]), (12, stats[0]), (14, stats[1])):
            s[o:o + 2] = v.to_bytes(2, "little")
    a = 0x20 + sh
    s[a:a + 13] = bytes.fromhex("00000800" "00000800") + b"\x00\x10\x05\x05\xff"
    s[0x2c + sh], s[0x2d + sh] = glob, boot
    s[0x34 + sh:0x39 + sh] = bytes([rise, fall, lo, hi, speed])
    s[0x3c + sh] = style
    s[0x40 + sh:0x45 + sh] = bytes(weights)
    s[0x47 + sh] = clamp
    return bytes(s)


def application(gen: str, at: int = 0x400, **kw) -> bytes:
    out = bytearray(b"\x11" * 0x1000)
    s = struct_for(gen, **kw)
    out[at:at + len(s)] = s
    return bytes(out)


@pytest.mark.parametrize("gen,layout,shift,kw", [
    ("A", "A", 0, {}),
    ("B", "B", 0, dict(style=0x00, led=(8, 1), stats=(24, 40), boot=255, weights=(0, 255, 255, 255, 255), hi=160)),
    ("C4", "C", 4, dict(style=0x00, led=(32, 18), stats=(128, 72), rise=64, fall=246, boot=255)),
    ("C8", "C", 8, dict(style=0x00, led=(32, 18), stats=(128, 72), rise=64, fall=246, boot=255)),
])
def test_each_generation_is_decoded(gen, layout, shift, kw):
    cfgs = lib.find_configs(application(gen, **kw))
    assert len(cfgs) == 1
    c = cfgs[0]
    want = dict(led=(24, 16), stats=(24, 16), rise=246, fall=244, lo=20, hi=54, speed=3, boot=0, glob=255, style=0x40,
                weights=(92, 48, 34, 0, 0), clamp=7)
    want.update(kw)
    assert (c.layout, c.shift, c.start) == (layout, shift, 0x400)
    assert (c.led, c.stats, c.zones) == (want["led"], want["stats"], want["led"][0] * want["led"][1])
    assert (c.rise, c.fall, c.thr_lo, c.thr_hi, c.max_speed) == (want["rise"], want["fall"], want["lo"], want["hi"], want["speed"])
    assert (c.boot_strength, c.global_strength, c.style_byte, c.weights, c.min_clamp) == (
        want["boot"], want["glob"], want["style"], want["weights"], want["clamp"])
    assert c.rise_offset == 0x400 + 0x34 + shift and c.fall_offset == c.rise_offset + 1
    # the offsets address the real bytes
    d = application(gen, **kw)
    assert d[c.rise_offset] == c.rise and d[c.fall_offset] == c.fall and d[c.thr_offset:c.thr_offset + 2] == bytes([c.thr_lo, c.thr_hi])
    assert c.style == ("blur 5-tap (bit6 set)" if want["style"] & 0x40 else "ring/style 2 (bit6 clear)")


def test_no_config_and_anchor_without_struct_header():
    assert lib.find_configs(b"\x11" * 0x800) == []
    d = bytearray(application("A"))
    d[0x400:0x404] = b"\x00" * 4  # anchor present, struct header gone: not a config
    assert lib.find_configs(bytes(d)) == []


def test_two_structs_are_both_listed():
    d = bytearray(application("A", at=0x100))
    s = struct_for("B", style=0)
    d[0x800:0x800 + len(s)] = s
    assert [c.start for c in lib.find_configs(bytes(d))] == [0x100, 0x800]


def test_decode_refuses_struct_at_the_end_of_the_buffer():
    d = application("A")
    assert lib.decode(d[:0x420], 0x400, 0) is None


# ---------------------------------------------------------------------------------------------------------------
# Command: synthetic firmware image (config inside the gzip-compressed application) and raw application
# ---------------------------------------------------------------------------------------------------------------

@pytest.fixture()
def image_path(tmp_path):
    img = FirmwareImage.parse(synthetic.build_image())
    new = edit.replace_application(img, application("C4", at=0x600, style=0, led=(32, 18), stats=(128, 72), rise=64, boot=255)).image
    p = tmp_path / "synthetic.bin"
    p.write_bytes(new.to_bytes())
    return p


def test_command_reads_the_application_of_an_image(image_path):
    r = runner.invoke(app, ["fald", "info", str(image_path), "--json"])
    assert r.exit_code == 0, r.stdout
    doc = json.loads(r.stdout)
    assert validate(doc) == []
    c = doc["data"]["config"]
    assert (doc["data"]["source"], c["layout"], c["struct_offset"], c["led_grid"], c["zones"], c["stats_grid"]) == (
        "firmware image", "C", "0x600", "32x18", 576, "128x72")
    assert (c["rise"], c["rise_offset"], c["fall"], c["boot_strength"]) == (64, "0x638", 244, 255)
    assert doc["data"]["app_stream_offset"] is not None


def test_command_raw_application_and_text_output(tmp_path):
    p = tmp_path / "app.bin"
    p.write_bytes(application("A"))
    r = runner.invoke(app, ["fald", "info", str(p), "--raw", "--no-color"])
    assert r.exit_code == 0
    for want in ("layout A", "24x16 (384 zones)", "0x434", "20/54", "blur 5-tap"):
        assert want in r.stdout
    # without --raw a non-image that holds the anchor is still read as a raw application
    r2 = runner.invoke(app, ["fald", "info", str(p), "--json"])
    assert r2.exit_code == 0 and json.loads(r2.stdout)["data"]["source"] == "raw application"


def test_command_no_config_exits_1_and_garbage_exits_3(tmp_path):
    img = tmp_path / "noconfig.bin"
    img.write_bytes(synthetic.build_image())
    r = runner.invoke(app, ["fald", "info", str(img), "--json"])
    assert r.exit_code == 1 and json.loads(r.stdout)["data"]["found"] is False
    junk = tmp_path / "junk.bin"
    junk.write_bytes(b"\x00" * 100)
    assert runner.invoke(app, ["fald", "info", str(junk), "--json"]).exit_code == 3


@pytest.mark.golden
def test_golden_formats(tmp_path, golden):
    p = tmp_path / "app.bin"
    p.write_bytes(application("B", style=0, led=(8, 1), stats=(24, 40), boot=255, hi=160))
    for fmt in ("text", "md", "json"):
        r = runner.invoke(app, ["fald", "info", str(p), "--raw", "--format", fmt, "--no-color"])
        golden.compare(f"fald/info-{fmt}", f"exit={r.exit_code}\n{r.stdout}")
    golden.assert_ok()


# ---------------------------------------------------------------------------------------------------------------
# A real image (skipped when absent)
# ---------------------------------------------------------------------------------------------------------------

def _library_path(label: str) -> Path | None:
    if label == "dell":
        pats = ["dell-up2718q/*update-image*"]
    elif label.startswith("dough_"):
        pats = [f"dough-spectrum-one/*_{label[6:]}_update-image*"]
    else:
        folder = {"g5_1005": "samsung-odyssey-g5-lc34g55t/*_1005.3_", "g5_1012": "samsung-odyssey-g5-lc34g55t/*_1012.1_",
                  "gp27u": "cooler-master-gp27u/*_", "hp": "hp-u28-4k-hdr/*_", "ktc": "ktc-m27p20p/*_", "lg303": "lg-28mq780/*_"}[label]
        pats = [folder + "update-image*"]
    for pat in pats:
        hits = sorted(LIB.glob(pat))
        if hits:
            return hits[0]
    return None


@pytest.mark.skipif(_library_path("dell") is None, reason="Dell update image absent")
def test_dell_command_json_is_schema_valid():
    r = runner.invoke(app, ["fald", "info", str(_library_path("dell")), "--json"])
    assert r.exit_code == 0
    d = json.loads(r.stdout)
    assert validate(d) == []
    assert d["data"]["config"]["rise_offset"] == "0x1ba7a0" and d["data"]["config"]["layout"] == "A"
