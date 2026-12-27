"""The verdicts and the build guards of compare.py (no emulator run). `poetry run pytest firmware/recipes/tests/test_compare.py`"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import compare  # noqa: E402
import gate  # noqa: E402
import image  # noqa: E402

needs_dump = pytest.mark.skipif(not (image.source.DUMP.is_file() or image.source.UPDATE.is_file()),
                                reason="needs your own dump or Dell's update file in firmware-library/")


@pytest.fixture
def firmware():
    compare.prepare()


def run(obs=None, errors=None):
    return SimpleNamespace(obs=obs or {}, errors=errors or {})


EXPECT = {"differ": [{"key": "a/x", "stock": 1, "patched": 2}], "require": [{"key": "a/reached", "equals": 1}]}
BASE = {"a/x": 1, "a/y": 5, "a/reached": 1}


@pytest.mark.parametrize(("patched", "result"), [
    ({**BASE, "a/x": 2}, "expected_difference"),
    (BASE, "no_difference"),
    ({**BASE, "a/x": 3}, "unexpected_difference"),  # the right key, the wrong value
    ({**BASE, "a/x": 2, "a/y": 6}, "unexpected_difference"),
    ({**BASE, "a/x": 2, "a/reached": 0}, "unexpected_difference"),
    ({k: v for k, v in BASE.items() if k != "a/y"} | {"a/x": 2}, "unexpected_difference"),  # an observation gone
])
def test_verdicts(patched, result):
    assert compare.judge(EXPECT, run(BASE), run(patched))["result"] == result


def test_missing_expected_and_invalid_run():
    two = {"differ": [{"key": "a/x"}, {"key": "a/y"}]}
    assert compare.judge(two, run(BASE), run({**BASE, "a/x": 2}))["result"] == "missing_expected_difference"
    assert compare.judge(EXPECT, run({**BASE, "a/reached": 0}), run(BASE))["result"] == "invalid_run"
    assert compare.judge(EXPECT, run(BASE, {"a": "stopped"}), run(BASE))["result"] == "invalid_run"
    assert compare.judge(EXPECT, run(BASE), run(BASE, {"a": "stopped"}))["result"] == "unexpected_difference"


def test_field_and_may_differ():
    expect = {"differ": [{"key": "r", "field": "last", "stock": 0, "patched": 7}], "may_differ": ["n*"]}
    got = compare.judge(expect, run({"r": {"last": 0}, "noise": 1}), run({"r": {"last": 7}, "noise": 2}))
    assert got["result"] == "expected_difference"


# The branch that uniformity_in_hdr changes, used here for the guards.
AT, OLD, NEW = 0x2B631D, "d0e01306", "80018001"


@needs_dump
def test_blob_hooks_and_pokes_give_the_same_change(tmp_path, firmware):
    (tmp_path / "blob.bin").write_bytes(bytes.fromhex(NEW))
    (tmp_path / "pokes.json").write_text(json.dumps([{"addr": AT, "old": OLD, "new": NEW}]))
    forms = [
        {"edits": [{"addr": hex(AT), "old": OLD, "new": NEW}]},
        {"hooks": [{"addr": hex(AT), "old": OLD, "new": NEW}]},
        {"pokes_file": str(tmp_path / "pokes.json")},
        {"code": [{"blob": str(tmp_path / "blob.bin"), "addr": hex(AT), "old_sha256": hashlib.sha256(bytes.fromhex(OLD)).hexdigest()}]},
    ]
    built = [[e[:3] for e in compare.edit_list(f)] for f in forms]
    assert all(b == built[0] for b in built)


@pytest.mark.parametrize("recipe", [
    {"edits": [{"addr": hex(AT), "old": "00000000", "new": NEW}]},  # wrong guard
    {"edits": [{"addr": hex(AT), "old": OLD, "new": "8001"}]},  # length
    {"edits": [{"addr": hex(AT), "old": OLD, "new": NEW}], "hooks": [{"addr": hex(AT), "old": OLD, "new": NEW}]},  # overlap
])
@needs_dump
def test_guards(recipe, firmware):
    with pytest.raises(compare.RecipeError):
        compare.edit_list(recipe)


@needs_dump
def test_code_needs_a_guard(tmp_path, firmware):
    (tmp_path / "blob.bin").write_bytes(b"\x80\x01")
    with pytest.raises(compare.RecipeError, match="old or old_sha256"):
        compare.edit_list({"code": [{"blob": str(tmp_path / "blob.bin"), "addr": hex(AT)}]})


def test_register_rows_inside_a_refused_span(tmp_path):
    (tmp_path / "rows.json").write_text(json.dumps({"0xa0206600": {"access": "rw"}}))
    with pytest.raises(compare.RecipeError, match="refused"):
        compare.register_table(tmp_path, tmp_path / "rows.json")


@needs_dump
def test_the_recipes_that_need_no_build_fit_the_stock_program(firmware):
    checked = 0
    for path in [*compare.HERE.glob("*/recipe.json"), *compare.HERE.glob("gate_controls/*.json")]:
        data = json.loads(path.read_text())
        if "pokes_file" not in data:
            assert compare.edit_list(data), path
            checked += 1
    assert checked >= 3


def test_every_file_a_recipe_names_is_there():
    for path in compare.HERE.glob("*/recipe.json"):
        for s in json.loads(path.read_text())["scenarios"]:
            for file in (s.get("file"), s.get("writes_as")):
                assert file is None or compare.repo(file).is_file(), (path, file)
            assert "module" not in s or (compare.HERE / s["module"]).is_file(), (path, s["module"])


def test_the_image_files_never_go_where_git_would_take_them(tmp_path):
    root = tmp_path / "repo"
    (root / "sub").mkdir(parents=True)
    image.not_tracked(root / "sub/x.bin", root)  # no git repository: nothing can be committed
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".gitignore").write_text("/ignored/\n")
    image.not_tracked(root / "ignored/x.bin", root)
    with pytest.raises(compare.RecipeError, match="not git-ignored"):
        image.not_tracked(root / "sub/x.bin", root)


@pytest.mark.parametrize("name", ["", "../x", "a/b", "A", "x.y"])
def test_a_recipe_name_cannot_leave_its_folder(name):
    with pytest.raises(compare.RecipeError):
        compare.out_dir(name)


@needs_dump
def test_the_images_have_no_bytes_from_the_places_that_are_never_read(firmware):
    stock = compare.STOCK.read_bytes()
    assert image.source.flashfit.HOLES
    for start, end in image.source.flashfit.HOLES:
        filled = sum(b != 0xFF for b in stock[start:end])  # a count only: never show what is there
        assert filled <= 7, "more than the one routine that read_dump() fills in from its twin"


class FakeServer:
    """Stands for `emu serve`: keeps what it was sent; a `ddc` reply carries the checks of the request's `expect` list."""

    sent: list = []

    def __init__(self, argv, log, env=None):
        pass

    def ask(self, request):
        type(self).sent.append(request)
        if request["op"] == "expect":
            return {"ok": True, "result": {"actual": 7}}
        checks = [{"name": "eeprom", "pass": True, "actual": False} for _ in request.get("expect", [])]
        return {"ok": True, "result": {"reply": "80be", "checks": checks}}

    def close(self):
        pass


def test_serve_tells_a_ddc_expect_list_from_an_expect_line(tmp_path):
    ddc = {"op": "ddc", "message": "get:10", "expect_reply": "80 be", "expect": [{"eeprom": "unchanged"}]}
    line = {"expect": "memory", "address": 1, "size": 1, "equals": 7, "name": "byte"}
    FakeServer.sent = []
    r = compare.Run("stock", tmp_path / "i.bin", tmp_path, tmp_path)
    r.server_class = FakeServer
    r.serve({"name": "s", "requests": [ddc, line]})
    assert FakeServer.sent[0] == ddc
    assert FakeServer.sent[1] == {"op": "expect", "kind": "memory", "address": 1, "size": 1, "equals": 7, "name": "byte"}
    assert r.obs["s/001:ddc"]["checks"] == [{"name": "eeprom", "pass": True, "actual": False}]
    assert r.obs["s/002:byte"] == 7


def test_may_differ_one_member_among_measured_values():
    expect = {"may_differ": [{"key": "a/*:state", "only": "osd_records", "among": [43, 82]}]}
    stock = {"a/1:state": {"ui": 16, "osd_records": 82}}

    def verdict(patched):
        return compare.judge(expect, run(stock), run({"a/1:state": patched}))["result"]

    assert verdict({"ui": 16, "osd_records": 43}) == "expected_difference"
    assert verdict({"ui": 16, "osd_records": 44}) == "unexpected_difference"
    assert verdict({"ui": 17, "osd_records": 43}) == "unexpected_difference"
    assert verdict({"ui": 16}) == "unexpected_difference"


@pytest.mark.parametrize("main", [compare.main, gate.main], ids=["compare", "gate"])
def test_no_file_and_a_wrong_file_are_said_in_plain_words(tmp_path, monkeypatch, capsys, main):
    """Before anything asks for the emulator, which is not there either."""
    monkeypatch.setattr(image.source, "DUMP", tmp_path / "UP2718Q-full-1.bin")
    monkeypatch.setattr(image.source, "UPDATE", tmp_path / "up2718q.dat")
    monkeypatch.setattr(compare, "BIN", tmp_path)
    monkeypatch.setattr(compare, "setup", lambda *_: pytest.fail("asked for the emulator first"))
    assert main([str(tmp_path / "recipe.json")]) == 2
    assert "Dell's update file as firmware-library/up2718q.dat, or a full dump" in capsys.readouterr().err
    (tmp_path / "up2718q.dat").write_bytes(bytes(3_000_000))
    assert main([str(tmp_path / "recipe.json")]) == 2
    assert "is not Dell's update file with the program M2T102" in capsys.readouterr().err
