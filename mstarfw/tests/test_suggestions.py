"""What `triage` and `report` suggest for a file, and what a command says when it is the wrong one. Made-up images only."""

import json
import shlex
import zipfile

import pytest
from typer.testing import CliRunner

import aeonasm
import test_fald
import test_menutext
from imagelib import GP27U, REPO
from mstarfw import protected, protected_layout, synthetic
from mstarfw.cli import app
from mstarfw.core.errors import RefusedError
from mstarfw.formats import osdtext
from mstarfw.image import codescan, emulator_only, guide, report_page, report_sections, report_share
from mstarfw.image.model import FirmwareImage
from mstarfw.image.report_source import Source
from test_edid import make_edid

runner = CliRunner()
BASE = 0x203800
WORDS = ["Contrast", "Reset All Settings", "Rotation", "Volume", "Input", "Language", "Colour", "Gamma", "Sharpness", "Black Level"]
LETTERS = {"known": 260, "unknown": 10}  # glyphs in the font: with too few it is not recognised


def program(letters: str, extra: bytes = b"") -> tuple[bytes, int]:
    """(an application with coded texts and one language table, the offset of the first coded text)."""
    data = bytearray(aeonasm.assemble(aeonasm.DEMO.read_text())[0] + synthetic._compressible(6000, 9)) + b"\xff\0"
    at = len(data)
    data += b"".join(bytes(0x0F if c == " " else osdtext.char_to_code(c) for c in w) + b"\0" for w in WORDS) + b"\xff" + extra
    data += bytes(-len(data) % 16)
    return bytes(data + test_menutext._app(LETTERS[letters], base=BASE + len(data))[0]), at


def save(folder, content: bytes, name: str = "fw.bin"):
    path = folder / name
    path.write_bytes(synthetic.build_image({0x810: synthetic.make_bitmaps()}, app=content))
    return path


@pytest.fixture(params=LETTERS)
def letters(request, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return request.param, save(tmp_path, program(request.param)[0])


@pytest.fixture(params=["plain", "zip"])
def packed(request, letters):
    """The same file by itself and in a ZIP."""
    path = letters[1]
    if request.param == "zip":
        with zipfile.ZipFile(path.with_suffix(".zip"), "w") as z:
            z.write(path, "a/fw.bin")
        path = path.with_suffix(".zip")
    return path


def run(*args, code=0):
    r = runner.invoke(app, [str(a) for a in args])
    assert r.exit_code == code, (args, r.output, r.exception)
    return r.output


def steps(path, specs) -> dict[str, list[str]]:
    return {s.ident: [x.command.replace("FILE", str(path)) for x in s.steps] for s in report_page.run(specs, Source(path), details=True)}


# -- menu text ------------------------------------------------------------------------------------------------------------------


def test_the_command_that_prints_readable_text_comes_first(letters):
    kind, path = letters
    (image,) = json.loads(run("triage", path, "--json"))["data"]["images"]
    found = [s["command"].split()[2] for s in image["next_steps"] if "app-strings" in s["command"]]
    assert found == (["menu", "list"] if kind == "known" else ["list", "menu"])
    said = next(s["why"] for s in image["next_steps"] if "app-strings menu" in s["command"])
    assert ("prints wrong ones" in said) is (kind == "unknown")
    for specs in (report_sections.SPECS, report_share.SPECS):
        assert steps(path, specs)["menu"] == [f"mstarfw app-strings {found[0]} {path}"]


def test_menu_says_when_the_letters_are_not_known(letters):
    kind, path = letters
    assert ("printed with wrong letters" in run("app-strings", "menu", path)) is (kind == "unknown")
    assert json.loads(run("app-strings", "menu", path, "--json"))["data"]["letters_known"] is (kind == "known")


def test_where_finds_the_coded_texts(tmp_path):
    content, at = program("unknown")
    path = save(tmp_path, content)

    def hits(*args, code=0):
        return [(h["encoding"], h["offset"], h["runtime"], h["context"]) for h in json.loads(run("where", *args, "--json", code=code))["data"]["images"][0]["hits"]]

    assert hits("Contrast", path) == [("coded", at, BASE + at, "Contrast")]
    second = at + len("Contrast") + 1
    assert hits("All Set", path) == [("coded", second + 6, BASE + second + 6, "Reset All Settings")]
    assert hits("contrast", path, code=1) == [] and len(hits("contrast", path, "-i")) == 1
    assert hits("Contrast", path, "--enc", "ascii,menu", code=1) == []


# -- the other suggestions ----------------------------------------------------------------------------------------------------------


def test_the_report_suggests_only_what_the_file_has(tmp_path):
    bad = bytearray(make_edid(name="FIRST"))
    bad[18] = 9  # a version that does not exist: `edid dump` works but ends with a warning
    bad[127] = (-sum(bad[:127])) % 256
    extra = b"model UP2718Q\0" + bytes(9) + bytes(bad) + make_edid(name="SECOND") + bytes(-(len(program("known")[0])) % 16)
    zones = bytes(16) + test_fald.struct_for("A")
    for name, content, has in (("without", program("known")[0], False), ("with", program("known", extra + zones)[0], True)):
        path = save(tmp_path, content, f"{name}.bin")
        full, share = steps(path, report_sections.SPECS), steps(path, report_share.SPECS)
        codes = [f"mstarfw ddc list {path}"] * has + [f"mstarfw matrix {path} --only vcp"]
        assert full["codes"] == codes and share["codes"] == codes[:1]
        assert full["dimming"] == share["dimming"] == [f"mstarfw fald info {path}"] * has
        assert [c for c in full["edids"] if " dump " in c] == [f"mstarfw edid dump {path} --index 1 -o my-edid.bin"] * has
        if has:
            assert "SECOND" in run("edid", "dump", path, "--index", "1", "-o", tmp_path / "my-edid.bin")


def test_every_suggested_command_works(packed):
    """Also those of the report. `check` may end with a warning; commands of other programs are looked at in test_guide.py."""
    path = packed
    doc = json.loads(run("triage", path, "--json"))["data"]
    commands = [s["command"] for s in doc["images"][0]["next_steps"]]
    for specs in (report_sections.SPECS, report_share.SPECS):
        commands += [c for of in steps(path, specs).values() for c in of]
    commands = [c for c in dict.fromkeys(commands) if c.startswith("mstarfw ")]
    assert len(commands) > 12
    for c in commands:
        words = shlex.split(c)[1:]
        r = runner.invoke(app, words)
        assert r.exit_code == 0 or words[0] == "check" and r.exit_code == 1, (c, r.output, r.exception)


def test_the_example_for_code_refs_is_a_text_of_the_file(tmp_path, monkeypatch):
    path = save(tmp_path, program("known")[0])
    for text, last in (("it's the FILE", "'it'\"'\"'s the FILE'"), (None, None)):
        monkeypatch.setattr(Source, "code", type("Code", (), {"example_text": lambda self, text=text: text})())
        found = [s.command for s in report_sections.code_steps(Source(path))]
        assert found == [f"mstarfw code summary {path}", *([f"mstarfw code refs {path} {last}"] if text else [])]
    monkeypatch.undo()
    monkeypatch.setattr(codescan, "_native", None)
    assert steps(path, report_sections.SPECS)["code"] == steps(path, report_share.SPECS)["code"] == []


def test_the_advice_for_an_updater_does_not_promise_the_largest_file(tmp_path):
    path = tmp_path / "updater.exe"
    path.write_bytes(b"MZ" + bytes(range(256)) * 300)
    said = " ".join(guide.look(path).notes)
    assert "need not be the largest" in said and ".bin" in said and "often the largest" not in said


def test_a_disk_image_is_one_although_a_partition_table_can_be_seen_in_it(tmp_path):
    path = tmp_path / "update.dmg"
    inside = synthetic.build_image()[0x31000:]
    for disk in (inside + b"koly" + bytes(508), bytes(510) + b"\x55\xaaEFI PART" + bytes(504) + inside):
        path.write_bytes(disk)
        found = guide.look(path)
        assert found.case == "package" and "macOS disk image" in found.says


def test_the_advice_for_a_disk_image_covers_the_whole_way(tmp_path, monkeypatch):
    path = tmp_path / "update.dmg"
    path.write_bytes(bytes(2048) + b"koly" + bytes(508))
    monkeypatch.setattr(guide.sys, "platform", "darwin")
    said = guide.look(path).text()
    parts = ["hdiutil attach", "find /Volumes/NAME", "mkdir -p out && cp", "hdiutil detach", "mstarfw triage"]
    assert [p for p in parts if p not in said] == [] and [said.index(p) for p in parts] == sorted(said.index(p) for p in parts)


def test_emu_run_is_suggested_only_for_a_board_with_a_main_loop(tmp_path, monkeypatch):
    monkeypatch.delenv("EMU_BIN", raising=False)  # another program than the one built here is named by its own path
    path = save(tmp_path, program("known")[0])
    for board, word in (("dell-up2718q", "run"), ("dough-spectrum-one", "run"), ("lg-27gl850", "discover")):
        monkeypatch.setattr(guide, "boards_of", lambda data, repo, board=board: [board])
        (command,) = [s["command"] for s in guide.look(path, repo=REPO).steps if "/release/emu " in s["command"]]
        assert shlex.split(command)[1] == word, board


# -- changing a copy ----------------------------------------------------------------------------------------------------------------


def test_replace_says_how_to_exchange_the_application(tmp_path):
    path, new, out = save(tmp_path, program("known")[0]), tmp_path / "new.bin", tmp_path / "out.bin"
    new.write_bytes(b"x")
    for part, said in (("application", "mstarfw unpack"), ("app", "mstarfw pack"), ("picture", "four hex digits"), ("-1", "four hex digits"), ("0999", "no partition 0999")):
        r = runner.invoke(app, ["replace", str(path), f"--part={part}", "--content", str(new), "--out", str(out)])
        assert r.exit_code != 0 and isinstance(r.exception, SystemExit) and said in " ".join(r.output.split()), (part, r.output)
        assert not out.exists()


def test_the_way_the_help_of_menu_import_describes_works(tmp_path):
    said = " ".join(run("app-strings", "menu-import", "--help").split())
    assert "mstarfw unpack" in said and "mstarfw pack" in said and "mstarfw replace" not in said
    path, texts, new, folder, out = save(tmp_path, program("known")[0]), *(tmp_path / n for n in ("t.json", "app.bin", "folder", "out.bin"))
    run("app-strings", "menu-export", path, "--out", texts, "--column", "2")
    doc = json.loads(texts.read_text())
    key, old = next((k, v["en"]) for k, v in doc["strings"].items() if v.get("en"))
    doc["strings"][key]["en"] = old[::-1]
    texts.write_text(json.dumps(doc))
    run("app-strings", "menu-import", path, texts, "--out", new, "--column", "2")
    run("unpack", path, folder)
    (folder / "application.bin").write_bytes(new.read_bytes())
    run("pack", folder, out, "--base", path)
    changed = FirmwareImage.parse(out.read_bytes()).app.content
    assert changed == new.read_bytes() != FirmwareImage.parse(path.read_bytes()).app.content


def test_the_note_about_changes_says_what_the_guard_does(letters, monkeypatch):
    kind, path = letters
    data = path.read_bytes()
    monkeypatch.setattr(protected_layout, "layout_docs", protected.load_all)  # not the made-up image that conftest.py lists
    note = emulator_only.change_note(data)
    with pytest.raises(RefusedError):
        protected.enforce(data, None, app_spans=[(0, 1)])
    assert "Byte patches (`mstarfw patch`) are refused" in note and note in guide.look(path).notes
    assert ("menu text can be changed in a copy, for the emulator only" in note) is (kind == "known")
    with_part = synthetic.build_image({0x820: synthetic.make_strings()}, app=program(kind)[0])
    assert "menu text can be changed" in emulator_only.change_note(with_part)
    monkeypatch.setattr(protected, "check_change", lambda *a, **k: protected.Verdict())
    assert emulator_only.change_note(data) is None  # the guard's answer decides, nothing else


@pytest.mark.needs_dump
def test_a_listed_file_has_no_such_note():
    if not GP27U.exists():
        pytest.skip("firmware absent")
    assert emulator_only.change_note(GP27U.read_bytes()) is None
