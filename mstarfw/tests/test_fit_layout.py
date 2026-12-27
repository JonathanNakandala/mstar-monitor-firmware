"""Slot budgets, --fit, --keep-layout and the gap fill byte, on synthetic images (fast tier)."""

import random

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.codecs import deflate, gzip133
from mstarfw.core.errors import RefusedError
from mstarfw.image import fit, tree
from mstarfw.image.model import FirmwareImage

runner = CliRunner()


def cli(*args):
    return runner.invoke(app, [str(a) for a in args])


def unpacked(tmp_path, data):
    src = tmp_path / "in.bin"
    src.write_bytes(data)
    d = tmp_path / "tree"
    assert cli("unpack", src, d).exit_code == 0
    return src, d


def noise(n, seed=5):
    rnd = random.Random(seed)
    return bytes(rnd.randrange(256) for _ in range(n))


def test_fit_stream_prefers_the_stock_stream():
    content = synthetic._compressible(5000, 3)
    stock = gzip133.compress(content, 9)
    f = fit.fit_stream(content, len(stock) + 100)
    assert f.stream == stock and f.method == "gzip133-9" and f.fits and len(f.tried) == 1


def test_fit_stream_alternatives_inflate_to_the_content_and_report_failure():
    content = synthetic._compressible(5000, 4) + noise(300)
    f = fit.fit_stream(content, 10)  # nothing fits in 10 bytes: the smallest candidate is returned
    assert not f.fits and len(f.tried) > 5
    assert deflate.inflate(f.stream)[0] == content
    with pytest.raises(RefusedError, match="overflows its budget by .* after trying"):
        fit.require_fit(content, 10, "partition 0820")


def test_slot_budgets_arithmetic():
    img = FirmwareImage.parse(synthetic.build_image(gap=6))
    rows = {r["id"]: r for r in fit.slot_budgets(img)}
    assert rows["application"]["free"] == 6 and rows["application"]["slot"] == len(img.app.stream) + 6
    p = img.part(0x820)
    assert rows["0820"]["slot"] == p.slot and rows["0820"]["max_stream"] == p.slot - fit.OVERHEAD
    assert rows["0820"]["free"] == p.slot - fit.OVERHEAD - len(p.stream) >= 0
    assert rows["0109"]["kind"] == "opaque" and rows["0109"]["free"] == 0


def edit_app(d, fn):
    f = d / "application.bin"
    f.write_bytes(fn(f.read_bytes()))


def test_flash_dump_shrink_pads_with_zero_and_keeps_every_partition(tmp_path):
    data = synthetic.build_image(tail=2000)
    base = FirmwareImage.parse(data)
    assert base.package == "full-flash-dump"
    _, d = unpacked(tmp_path, data)
    edit_app(d, lambda a: a[:1000] + bytes(2000) + a[3000:])
    res = tree.pack(d, base)
    new = res.image
    assert len(new.app.stream) < len(base.app.stream) and set(new.gap[len(base.gap):]) == {0}
    assert new.layout_of() == base.layout_of() and len(new.to_bytes()) == len(data) and all(new.checks().values())
    assert new.part(0x109).blob() == base.part(0x109).blob() and new.rest == base.rest
    assert res.notes[0]["gap"] == len(new.gap)


def test_gap_absorbs_a_small_growth_in_place(tmp_path):
    data = synthetic.build_image(tail=2000, gap=40)
    base = FirmwareImage.parse(data)
    _, d = unpacked(tmp_path, data)
    orig = (d / "application.bin").read_bytes()
    for i in range(0, 4000, 37):
        mod = orig[:i] + bytes([orig[i] ^ 0x5A]) + orig[i + 1:]
        n = len(gzip133.compress(mod, 9)) - len(base.app.stream)
        if 0 < n <= 40:
            break
    else:
        pytest.skip("no single-byte edit grew the stream by 1..40 bytes")
    (d / "application.bin").write_bytes(mod)
    new = tree.pack(d, base).image
    assert len(new.gap) == 40 - n and new.layout_of() == base.layout_of() and len(new.to_bytes()) == len(data)


def test_flash_dump_growth_past_the_gap_is_refused_and_fit_cannot_help_noise(tmp_path):
    data = synthetic.build_image(tail=2000)
    _, d = unpacked(tmp_path, data)
    edit_app(d, lambda a: a[:100] + noise(3000) + a[3100:])
    r = cli("pack", d, tmp_path / "o.bin")
    assert r.exit_code == 3 and "application overflows its budget by" in r.stderr and "--fit" in r.stderr
    r = cli("pack", d, tmp_path / "o.bin", "--fit")
    assert r.exit_code == 3 and "application overflows" in r.stderr and not (tmp_path / "o.bin").exists()


def test_keep_layout_on_an_update_package(tmp_path):
    data = synthetic.build_image(tail=0)
    base = FirmwareImage.parse(data)
    assert base.package == "update-package"
    _, d = unpacked(tmp_path, data)
    edit_app(d, lambda a: a[:100] + noise(3000) + a[3100:])
    assert cli("pack", d, tmp_path / "grow.bin").exit_code == 0  # default: the writer repacks later partitions
    grown = FirmwareImage.parse((tmp_path / "grow.bin").read_bytes())
    assert grown.layout_of() != base.layout_of()
    r = cli("pack", d, tmp_path / "k.bin", "--keep-layout")
    assert r.exit_code == 3 and "overflows" in r.stderr and not (tmp_path / "k.bin").exists()
    edit_app(d, lambda a: a[:100] + bytes(3000) + a[3100:])  # shrinks: allowed, gap grows
    assert cli("pack", d, tmp_path / "k2.bin", "--keep-layout").exit_code == 0
    kept = FirmwareImage.parse((tmp_path / "k2.bin").read_bytes())
    assert kept.layout_of() == base.layout_of() and len(kept.to_bytes()) == len(data) and all(kept.checks().values())


def test_keep_layout_json_notes(tmp_path):
    import json

    data = synthetic.build_image(tail=2000)
    _, d = unpacked(tmp_path, data)
    edit_app(d, lambda a: a[:100] + bytes(1500) + a[1600:])
    r = cli("pack", d, tmp_path / "o.bin", "--json")
    note = json.loads(r.stdout)["data"]["notes"][0]
    assert r.exit_code == 0 and note["target"] == "application" and note["stream"] <= note["slot"]
