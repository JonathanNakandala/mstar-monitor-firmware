"""The offline fwtool commands never replace a file: not an earlier output, not an input, not through a link.

What the images hold is tested elsewhere, so the functions that make them are replaced here.
"""

import os
from types import SimpleNamespace

import pytest

from fwtool import builder, cli, codecopy, holes, ladder, module, outputs, slots

IMAGE = b"\xff" * 0x1000
SLOT_B = ("with-slot-b.bin", "programmer-only-sector-0x10000.bin", "programmer-only-armed-full.bin")

# name: (arguments, inputs, outputs); {d} is the output directory of the case
CASES = {
    "build": (["build", "--base", "base", "--patch", "patch", "--out", "{d}"], ("base", "patch"),
              ("made.bin", "made.json")),
    "scratch": (["scratch", "--base", "base", "--out", "{d}/out.bin"], ("base",), ("out.bin",)),
    "scratch-page": (["scratch", "--page", "--base", "base", "--out", "{d}/out.bin"], ("base",), ("out.bin",)),
    "copy": (["copy", "--base", "base", "--body", "body", "--info", "info", "--copy", "a", "--sequence", "1",
              "--out", "{d}/out.bin"], ("base", "body", "info"), ("out.bin",)),
    "module": (["module", "--base", "base", "--module", "packed", "--out", "{d}/out.bin"], ("base", "packed"),
               ("out.bin",)),
    "disarm": (["disarm", "--base", "base", "--out", "{d}/out.bin"], ("base",), ("out.bin",)),
    "slot-b": (["slot-b", "--current", "current", "--image", "image", "--out", "{d}"], ("current", "image"), SLOT_B),
    "slot-b-keep-header": (["slot-b", "--current", "current", "--image", "image", "--keep-header", "--out", "{d}"],
                           ("current", "image"), ("slot-b-update.bin",)),
}


@pytest.fixture(autouse=True)
def _stubbed(monkeypatch, tmp_path):
    report = SimpleNamespace(name="made", changed_sectors=(), model_dump_json=lambda indent: "{}")
    monkeypatch.setattr(builder, "build", lambda *_a, **_k: (IMAGE, report))
    monkeypatch.setattr(cli.PatchSet, "load_all", classmethod(lambda _cls, _paths: None))
    monkeypatch.setattr(codecopy, "install", lambda *_a: IMAGE)
    monkeypatch.setattr(ladder, "copy_digest", lambda _data: "digest")
    monkeypatch.setattr(ladder, "loader_app_id", lambda _base: 0)
    monkeypatch.setattr(module, "unpack", lambda *_a: None)
    monkeypatch.setattr(module, "install", lambda *_a: IMAGE)
    monkeypatch.setattr(holes, "image_refusal", lambda _images: None)
    for name in ("add_second_slot", "arm", "armed_descriptor_sector", "update_second_slot"):
        monkeypatch.setattr(slots, name, lambda *_a: IMAGE)
    monkeypatch.chdir(tmp_path)


def _arguments(case: str, directory) -> list[str]:
    argv, inputs, _ = CASES[case]
    for name in inputs:
        path = directory.parent / name
        if not path.exists():
            path.write_text(f"input {name}")
    return [a.replace("{d}", str(directory)) for a in argv]


def _snapshot(root) -> dict:
    return {str(p): (os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")}


def _refused(argv: list[str], root) -> None:
    before = _snapshot(root)
    assert cli.main(argv) == 1
    assert _snapshot(root) == before


@pytest.mark.parametrize("case", CASES)
def test_a_fresh_path_is_written(tmp_path, case):
    out = tmp_path / "d"
    out.mkdir()
    assert cli.main(_arguments(case, out)) == 0
    assert sorted(p.name for p in out.iterdir()) == sorted(CASES[case][2])


@pytest.mark.parametrize("case, name", [(c, n) for c, v in CASES.items() for n in v[2]])
def test_an_existing_output_is_left_alone_and_nothing_else_is_written(tmp_path, capsys, case, name):
    out = tmp_path / "d"
    out.mkdir()
    argv = _arguments(case, out)
    (out / name).write_bytes(b"earlier")
    _refused(argv, tmp_path)
    said = "".join(capsys.readouterr())
    assert "exists; never overwritten" in said and name in said


@pytest.mark.parametrize("link", [os.symlink, os.link])
@pytest.mark.parametrize("case", CASES)
def test_an_input_is_not_an_output(tmp_path, case, link):
    out = tmp_path / "d"
    out.mkdir()
    argv = _arguments(case, out)
    link(tmp_path / CASES[case][1][0], out / CASES[case][2][-1])
    _refused(argv, tmp_path)


@pytest.mark.parametrize("case", ["scratch", "scratch-page", "copy", "module", "disarm"])
def test_out_naming_an_input(tmp_path, case):
    argv = _arguments(case, tmp_path / "d")
    argv[argv.index("--out") + 1] = "base"
    _refused(argv, tmp_path)


def test_a_dangling_link_is_not_followed(tmp_path):
    out = tmp_path / "d"
    out.mkdir()
    argv = _arguments("disarm", out)
    os.symlink(tmp_path / "elsewhere", out / "out.bin")
    _refused(argv, tmp_path)


def test_a_file_that_appears_after_the_check_is_kept_and_the_rest_is_removed(tmp_path, monkeypatch):
    (tmp_path / "second").write_bytes(b"appeared")
    monkeypatch.setattr(outputs.os.path, "lexists", lambda _path: False)
    with pytest.raises(outputs.OutputExists):
        outputs.write_new({tmp_path / "first": IMAGE, tmp_path / "second": IMAGE})
    assert not (tmp_path / "first").exists() and (tmp_path / "second").read_bytes() == b"appeared"
