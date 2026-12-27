"""Signature-family detection in `mstarfw check` on synthetic images (no vendor image needed; the real Dell is optional)."""

import json
import re

import pytest
from typer.testing import CliRunner

from imagelib import real_image_paths
from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.image import sigfamily

runner = CliRunner()
HEX_RUN = re.compile(r"[0-9A-Fa-f]{33,}")  # 33+ hex characters; a 32-byte value is 64 of them
DELL_TEXT = b"UP2718Q\0M2T102\0" + b"2017-04-14 12:00\0D15E\0"
DELL_SIG = b"0123456789abcdef" * 16 + b"01234567"  # 264 hex characters, filler (not a real signature)


def dell_like() -> bytes:
    return synthetic.build_image(tail=0) + DELL_TEXT + DELL_SIG + bytes(8)


def hp_like() -> bytes:
    """The synthetic image plus a 256-byte signature filler and a 786-byte block shaped like the XORed key text (filler digits)."""
    base = bytearray(synthetic.build_image(tail=0))
    base[0x20020:0x20024] = (len(base) - 4).to_bytes(4, "little")
    n = b"A5" * 256
    text = b"N = " + n + b"\r\nE = " + b"010001" + b"\0" * (786 - 4 - 512 - 6 - 6)
    block = bytes(b ^ b"mstar"[i % 5] for i, b in enumerate(text))
    return bytes(base) + b"\x5a" * 256 + block


def write(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    return p


def check(p, *extra):
    return runner.invoke(app, ["check", str(p), *extra])


def test_dell_family(tmp_path):
    data = dell_like()
    s = sigfamily.detect(data, data.index(b"UP2718Q") - 4)
    assert s and s.family == "ecdsa-p521-132" and s.signature_len == 132
    assert s.signed_range == (0, data.index(b"UP2718Q")) and s.signature_at == data.index(DELL_SIG)
    r = check(write(tmp_path, "d.bin", data))
    assert "signature-family" in r.stdout and "ecdsa-p521-132" in r.stdout and "WARNING: any edit inside" in r.stdout
    assert r.exit_code in (0, 1)  # an INFO finding never changes the exit ladder


def test_hp_family(tmp_path):
    data = hp_like()
    s = sigfamily.detect(data, None)
    assert s and s.family == "rsa2048-786" and s.signature_len == 256 and s.block_len == 786
    assert s.signed_range == (0, len(data) - 1042 + 0) and s.tail_len == 1042 and s.block_at == len(data) - 786
    r = check(write(tmp_path, "h.bin", data))
    assert "rsa2048-786" in r.stdout and "WARNING: any edit inside" in r.stdout


def test_unsigned_is_none(tmp_path):
    data = synthetic.build_image()
    assert sigfamily.detect(data, None) is None
    r = check(write(tmp_path, "u.bin", data))
    assert "signature-family" not in r.stdout and json.loads(check(write(tmp_path, "u.bin", data), "--json").stdout)["data"]["signature"] is None


def test_hp_bad_block_is_not_detected():
    data = bytearray(hp_like())
    data[-700] ^= 0xFF
    data[-780] ^= 0xFF
    assert sigfamily.detect(bytes(data), None) is None


@pytest.mark.parametrize("make", [dell_like, hp_like])
@pytest.mark.parametrize("fmt", ["text", "json", "md", "html"])
def test_formats_have_no_long_hex(tmp_path, make, fmt):
    data = make()
    p = write(tmp_path, "x.bin", data)
    r = check(p, "--format", fmt)
    assert ("ecdsa-p521-132" if make is dell_like else "rsa2048-786") in r.stdout
    import hashlib
    body = r.stdout.replace(hashlib.sha256(data).hexdigest(), "<image-sha256>")
    assert not HEX_RUN.findall(body), "no 32+ byte hex run besides the image hash"
    assert DELL_SIG.decode() not in body


def test_json_fields(tmp_path):
    d = json.loads(check(write(tmp_path, "h.bin", hp_like()), "--format", "json").stdout)["data"]["signature"]
    assert d["family"] == "rsa2048-786" and len(d["tail_sha256_16"]) == 16 and d["block_len"] == 786


@pytest.mark.golden
def test_golden(golden, tmp_path):
    from test_golden import run
    for label, data in (("dell-like", dell_like()), ("hp-like", hp_like()), ("unsigned", synthetic.build_image())):
        p = write(tmp_path, f"{label}.bin", data)
        golden.compare(f"check-sig/{label}", run(["check", p]).replace(str(p), f"<{label}>"))
        golden.compare(f"check-sig/{label}-md", run(["check", p, "--format", "md"]).replace(str(p), f"<{label}>"))
    golden.assert_ok()


@pytest.mark.skipif(real_image_paths()["dell"] is None, reason="Dell flash dump absent")
def test_real_dell():
    p = real_image_paths()["dell"]
    r = check(p)
    assert "ecdsa-p521-132" in r.stdout
