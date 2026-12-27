import json

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.codecs.resources import BitmapContainer
from mstarfw.formats import images

runner = CliRunner()


def run(*a):
    return runner.invoke(app, [str(x) for x in a])


@pytest.fixture()
def cont(tmp_path):
    f = tmp_path / "0810.bin"
    f.write_bytes(synthetic.make_bitmaps())
    return f


def test_list(cont):
    r = run("bitmaps", "list", cont, "--json")
    d = json.loads(r.output)["data"]
    assert d["bitmaps"][0]["index"] == 0 and len(d["bitmaps"]) == len(BitmapContainer.parse(cont.read_bytes()).bitmaps)


def test_export_import_untouched_is_byte_identical(cont, tmp_path):
    folder, out = tmp_path / "png", tmp_path / "back.bin"
    assert run("bitmaps", "export", cont, "--out", folder).exit_code == 0
    man = json.loads((folder / "manifest.json").read_text())
    assert man["count"] == len(man["bitmaps"]) and all((folder / b["file"]).exists() for b in man["bitmaps"])
    r = run("bitmaps", "import", cont, folder, "--out", out)
    assert r.exit_code == 0, r.output
    assert out.read_bytes() == cont.read_bytes()
    assert run("bitmaps", "import", cont, folder, "--out", out).exit_code == 3  # no overwrite
    assert run("bitmaps", "export", cont, "--out", folder).exit_code == 3  # folder not empty


def test_import_changes_only_the_edited_picture(cont, tmp_path):
    src = BitmapContainer.parse(cont.read_bytes())
    folder, out, rep = tmp_path / "png", tmp_path / "back.bin", tmp_path / "rep.json"
    run("bitmaps", "export", cont, "--out", folder)
    man = json.loads((folder / "manifest.json").read_text())
    b = src.bitmaps[1]
    white = images.png_encode(b.width, b.height, b"\xff" * (b.width * b.height * 4))
    (folder / man["bitmaps"][1]["file"]).write_bytes(white)
    r = run("bitmaps", "import", cont, folder, "--out", out, "--report", rep)
    assert r.exit_code == 0, r.output
    new = BitmapContainer.parse(out.read_bytes())
    assert new.bitmaps[1].data != b.data and new.bitmaps[1].pixels_rgba()[:4] != b"\0\0\0\0"
    assert [x.data for i, x in enumerate(new.bitmaps) if i != 1] == [x.data for i, x in enumerate(src.bitmaps) if i != 1]
    assert [c["index"] for c in json.loads(rep.read_text())["changed"]] == [1]


def test_import_refuses_wrong_size_and_foreign_manifest(cont, tmp_path):
    folder = tmp_path / "png"
    run("bitmaps", "export", cont, "--out", folder)
    man = json.loads((folder / "manifest.json").read_text())
    (folder / man["bitmaps"][0]["file"]).write_bytes(images.png_encode(1, 1, b"\xff" * 4))
    out = tmp_path / "x.bin"
    r = run("bitmaps", "import", cont, folder, "--out", out)
    assert r.exit_code == 3 and not out.exists()
    man["bitmaps"][0]["width"] += 1
    (folder / "manifest.json").write_text(json.dumps(man))
    assert run("bitmaps", "import", cont, folder, "--out", out).exit_code == 3


def test_missing_picture_means_unchanged(cont, tmp_path):
    folder, out = tmp_path / "png", tmp_path / "x.bin"
    run("bitmaps", "export", cont, "--out", folder)
    man = json.loads((folder / "manifest.json").read_text())
    (folder / man["bitmaps"][2]["file"]).unlink()
    assert run("bitmaps", "import", cont, folder, "--out", out).exit_code == 0
    assert out.read_bytes() == cont.read_bytes()


def test_manifest_cannot_escape_the_folder(cont, tmp_path):
    folder, out = tmp_path / "png", tmp_path / "x.bin"
    run("bitmaps", "export", cont, "--out", folder)
    (tmp_path / "evil.png").write_bytes(images.png_encode(1, 1, b"\0" * 4))
    man = json.loads((folder / "manifest.json").read_text())
    man["bitmaps"][0]["file"] = "../evil.png"
    (folder / "manifest.json").write_text(json.dumps(man))
    r = run("bitmaps", "import", cont, folder, "--out", out)
    assert r.exit_code == 0 and json.loads(r.output.split("\nwrote")[0])["missing"] == 1


def test_bmp_and_indexed_png_accepted(cont, tmp_path):
    pytest.importorskip("PIL")
    import io

    from PIL import Image

    folder, out = tmp_path / "png", tmp_path / "x.bin"
    run("bitmaps", "export", cont, "--out", folder)
    man = json.loads((folder / "manifest.json").read_text())
    b = BitmapContainer.parse(cont.read_bytes()).bitmaps[0]
    im = Image.new("P", (b.width, b.height), 0)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    (folder / man["bitmaps"][0]["file"]).write_bytes(buf.getvalue())
    assert run("bitmaps", "import", cont, folder, "--out", out).exit_code == 0


@pytest.mark.needs_dump
@pytest.mark.slow
def test_dell_bitmaps_export_import_identity(dell_bytes, tmp_path):
    from mstarfw.core import containers

    part = containers.parse_image(dell_bytes).partitions[0x810].content
    f = tmp_path / "0810.bin"
    f.write_bytes(part)
    folder, out = tmp_path / "png", tmp_path / "back.bin"
    assert run("bitmaps", "export", f, "--out", folder).exit_code == 0
    assert run("bitmaps", "import", f, folder, "--out", out).exit_code == 0
    assert out.read_bytes() == part
