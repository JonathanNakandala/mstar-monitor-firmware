"""What the first commands advise for a file: the right case, commands that exist and work on that file, and nothing on stdout.
Every file is made up here; no vendor bytes."""

import json
import re
import shlex
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from imagelib import REPO
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.commands import _hints
from mstarfw.core import envcheck
from mstarfw.image import filekinds, guide, guide_parts

runner = CliRunner()
IMAGE = synthetic.build_image()
NOISE = bytes((i * i * 31 + i * 7 + (i >> 3) * 101) & 0xFF for i in range(70000))
NOT_FIRMWARE = {"notes.txt": b"hello, this is a note\n", "empty.bin": b"", "erased.bin": b"\xff" * 70000, "zero.bin": b"\0" * 4096, "a.pdf": b"%PDF-1.7\n\0x",
                "a.png": b"\x89PNG\r\n\x1a\n\0\0", "page.bin": b"<!DOCTYPE html><html></html>", "pointer.bin": filekinds.LFS_PREFIX + b"\noid sha256:0\nsize 1\n",
                "tool": b"\x7fELF\2\1\1\0"}


def _zip(files: dict[str, bytes]) -> bytes:
    import io

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
    return buf.getvalue()


FILES = {**NOT_FIRMWARE, "image.bin": IMAGE, "dump.bin": IMAGE + b"\xff" * ((16 << 20) - len(IMAGE)), "cut.bin": IMAGE[:-3000], "tail.bin": IMAGE[0x31000:],
         "one.zip": _zip({"fw/a.bin": IMAGE}), "two.zip": _zip({"a.bin": IMAGE, "b.bin": synthetic.build_dough_like()}), "none.zip": _zip({"readme.bin": NOISE}),
         "updater.exe": b"MZ" + NOISE, "archive.rar": b"Rar!\x1a\x07" + NOISE, "realtek.bin": NOISE + b"\0RTD2797\0" + NOISE, "noise.bin": NOISE,
         "novatek.zip": _zip({"fw.bin": NOISE + b"\0NT68890\0"}), "named.bin": NOISE + b"\0MST9U4\0", "intel.txt": b":10010000214601360121470136007EFE09D2190140\n" * 4,
         "pictures.bin": synthetic.make_bitmaps(), "text.bin": synthetic.make_strings(), "font.bin": synthetic.make_font(0)}
CASES = {**dict.fromkeys(NOT_FIRMWARE, "not-firmware"), "image.bin": "unknown-monitor", "dump.bin": "unknown-monitor", "cut.bin": "partial", "tail.bin": "partial",
         "one.zip": "unknown-monitor", "two.zip": "package", "none.zip": "package", "updater.exe": "package", "archive.rar": "package", "realtek.bin": "other-maker",
         "noise.bin": "unknown", "novatek.zip": "other-maker", "named.bin": "unknown", "intel.txt": "unknown", "pictures.bin": "resource", "text.bin": "resource",
         "font.bin": "resource"}


@pytest.fixture()
def here(tmp_path, monkeypatch):
    for n, d in FILES.items():
        (tmp_path / n).write_bytes(d)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _run(*args):
    return runner.invoke(app, [str(a) for a in args])


def _triage(name: str) -> dict:
    return json.loads(_run("triage", name, "--json").stdout)


def test_every_file_has_a_case():
    assert set(FILES) == set(CASES)


@pytest.mark.parametrize("name", FILES)
def test_triage_says_what_the_file_is(here, name):
    doc = _triage(name)
    assert doc["data"]["guide"]["case"] == CASES[name], doc["data"]["guide"]["says"]
    r = _run("triage", name)
    assert r.exit_code == doc["exit_code"] == (4 if CASES[name] == "not-firmware" else 0)
    assert "what to do next" in r.stdout and doc["data"]["guide"]["says"] in r.stdout


@pytest.mark.parametrize("name", FILES)
def test_identify_keeps_stdout_and_gives_the_advice_on_stderr(here, name):
    r = _run("identify", name)
    doc = json.loads(r.stdout)  # the text form is JSON itself
    assert "guide" not in doc and "what to do next" in r.stderr
    assert r.exit_code == (4 if CASES[name] == "not-firmware" else 0)
    for args in (("--quiet",), ("--format", "json"), ("--format", "md"), ("--out", f"{name}.report")):
        assert "what to do next" not in _run("identify", name, *args).stderr, args


@pytest.mark.parametrize("name", FILES)
def test_every_suggested_command_works_on_that_file(here, name):
    """Runs them in order, as a person would. Only `emu` and programs of the system are looked up instead."""
    g = _triage(name)["data"]["guide"]
    first = guide.look(Path(name), after="identify").as_dict()
    for step in [*first["steps"], *g["steps"]]:
        words = shlex.split(step["command"])
        if words[0] != "mstarfw":
            _outside(step["command"])
            continue
        if any(w == "--out" and Path(words[i + 1]).exists() or w == "--into" and Path(words[i + 1]).exists() for i, w in enumerate(words[:-1])):
            continue  # done by the same step of the other list
        r = _run(*words[1:])
        assert r.exit_code in (0, 1) or (words[1] == "check" and r.exit_code == 2), f"{step['command']}: {r.stderr}"


def _outside(command: str) -> None:
    if guide_parts.BUILD_EMU in command:
        assert (REPO / "emulator-rs/Cargo.toml").is_file() and (REPO / "emulator-rs/crates/emu-cli").is_dir()
        return
    words = shlex.split(command)
    if Path(words[0]).name == "emu":
        help_text = "".join(p.read_text() for p in (REPO / "emulator-rs/crates/emu-cli/src").rglob("*.rs"))
        assert re.search(rf'"{words[1]}"|\b{words[1].capitalize()}\b', help_text), command
        assert all(f in help_text or f.lstrip("-").replace("-", "_") in help_text for f in words if f.startswith("--"))
        return
    assert shutil.which(words[0]), command


@pytest.mark.parametrize("name", ["image.bin", "one.zip"])
def test_the_emulator_accepts_the_suggested_command(here, name):
    """The draft of a made-up image cannot run far; the emulator must take the arguments and write its report."""
    emu = envcheck.find_emu(REPO, __import__("os").environ)[0]
    if emu is None:
        pytest.skip("the emulator is not built")
    for step in _triage(name)["data"]["guide"]["steps"]:
        words = shlex.split(step["command"])
        if words[0] == "mstarfw":
            _run(*words[1:])
        elif Path(words[0]).name == "emu":
            r = subprocess.run(words, capture_output=True, text=True, timeout=120, check=False)
            assert r.returncode in (0, 1) and "Usage" not in r.stderr, r.stderr


def test_git_ignores_everything_the_suggested_commands_write(here, tmp_path_factory):
    """Pictures and texts of the maker, and copies of the firmware, must not end up in a commit."""
    clone = tmp_path_factory.mktemp("clone")
    subprocess.run(["git", "init", "-q", str(clone)], check=True)
    shutil.copy(REPO / ".gitignore", clone / ".gitignore")
    written = {"osd-render/x.png", "report.html", "my-parts/x.bin", "out/x"}
    for name in ("image.bin", "one.zip", "two.zip", "updater.exe"):
        doc = _triage(name)["data"]
        steps = [*doc["guide"]["steps"], *(s for im in doc["images"] for s in im.get("next_steps", [])), *guide.look(Path(name)).steps]
        for words in (shlex.split(s["command"]) for s in steps):
            written |= {f"{words[i + 1]}/x.txt" for i, w in enumerate(words[:-1]) if w in ("--out", "--out-dir", "--into")}
            written |= {f"{w[2:]}/x.txt" for w in words if w.startswith("-o") and len(w) > 2}
    assert len(written) > 8
    said = subprocess.run(["git", "-C", str(clone), "check-ignore", "--stdin"], input="\n".join(written), capture_output=True, text=True).stdout.split()
    assert set(said) == written
    assert all(w.startswith(("out/", "my-board")) for w in written - {"osd-render/x.png", "report.html", "my-parts/x.bin"})


def test_the_folder_for_results_is_made_when_it_is_missing(here):
    folder = here / "unpacked_image"
    assert _run("unpack", "image.bin", folder).exit_code == 0
    for command in (("font", "sheet", "font.bin", "--out", "out/a/font.png"), ("pack", folder, "out/b/new.bin", "--base", "image.bin")):
        r = _run(*command)
        assert r.exit_code == 0, r.output
    assert (here / "out/a/font.png").is_file() and (here / "out/b/new.bin").is_file()


def test_a_suggested_name_is_new_also_with_dots_in_it(tmp_path):
    from mstarfw.image.nextsteps import new_name

    (tmp_path / "fw_2.0.3A_extracted").mkdir()
    (tmp_path / "a.b_font.png").touch()
    assert new_name(f"{tmp_path}/fw_2.0.3A_extracted") == f"{tmp_path}/fw_2.0.3A_extracted2"
    assert new_name(f"{tmp_path}/a.b_font.png") == f"{tmp_path}/a.b_font2.png"


def test_every_page_named_exists():
    source = "".join(p.read_text() for p in Path(guide.__file__).parent.glob("guide*.py"))
    pages = set(re.findall(r"docs/[\w/-]+\.md", source))
    assert len(pages) > 8 and not [p for p in pages if not (REPO / p).is_file()]
    boards = [p.stem for p in (REPO / "emulator-rs/data/boards").glob("*.json") if json.loads(p.read_text()).get("family") and "generic" not in p.stem and not p.stem.startswith(("refused_", "bare-"))]
    assert boards
    for board in boards:
        page = guide.monitor_page(REPO, board)
        assert page and (REPO / page).is_file(), board


def test_advice_for_an_unknown_monitor_covers_the_way_on(here):
    g = _triage("image.bin")["data"]["guide"]
    text = json.dumps(g)
    for part in ("board new", "discover", "docs/osd/tools.md", "docs/start-with-your-monitor.md", "docs/tools/add-monitor.md"):
        assert part in text, part
    assert "identify" not in text


def test_a_failing_reader_says_what_the_file_is(here):
    r = _run("strings", "list", "notes.txt")
    assert r.exit_code == 3 and "text file" in r.stderr and r.stdout == ""
    r = _run("strings", "list", "cut.bin")
    assert r.exit_code == 3 and "cut short" in r.stderr
    r = _run("strings", "list", "notes.txt", "--json")
    assert "what to do next" not in r.stdout + r.stderr
    r = _run("identify", ".")
    assert r.exit_code == 3 and "identify --archive ." in r.stderr


def test_advice_that_fails_never_changes_the_command(here, monkeypatch):
    def broken(*a, **k):
        raise ValueError("no advice")

    monkeypatch.setattr(guide, "look", broken)
    r = _run("identify", "image.bin")
    assert r.exit_code == 0 and json.loads(r.stdout)["kind"] and "no advice" not in r.stderr


def test_all_hooked_commands_exist():
    from typer.main import get_command

    def names(group, path=()):
        for n, c in getattr(group, "commands", {}).items():
            yield " ".join((*path, n))
            yield from names(c, (*path, n))

    assert set(_hints.READERS) <= set(names(get_command(app)))


def test_an_8051_file_that_names_a_usb_chip_is_not_called_a_usb_program(tmp_path):
    """The Spectrum Black's ES07E2D files name Fresco Logic only, but they are the monitor's own firmware."""
    p = tmp_path / "f.bin"
    p.write_bytes(bytes(0x5002) + b"ES07E2D" + bytes(200) + b"Fresco Logic Inc. " + bytes(20))
    g = guide.look(p)
    assert g.case == "other-maker" and "Spectrum Black" in g.says and "probably" in g.says and "Fresco" not in g.says
    p.write_bytes(bytes(0x5002) + b"Fresco Logic Inc. " + bytes(20))
    g = guide.look(p)
    assert "Spectrum" not in g.says and "does not say which chip" in " ".join(g.notes)


def test_not_firmware_is_only_said_when_certain():
    """Noise, a hex file and an unknown program may be firmware: they are never refused."""
    for name in ("noise.bin", "intel.txt", "realtek.bin", "updater.exe", "named.bin", "image.bin", "one.zip"):
        assert filekinds.not_firmware(FILES[name]) is None, name


def test_extract_and_unpack_say_how_to_go_on(here):
    r = _run("extract", "image.bin", "--out", "parts1", "--no-pictures")
    assert r.exit_code == 0 and "font info" in r.stderr and "strings list" in r.stderr
    for line in re.findall(r"^  \d+\. mstarfw (.*)$", r.stderr, re.M):
        assert _run(*shlex.split(line)).exit_code == 0, line
    r = _run("unpack", "image.bin", "folder1")
    assert r.exit_code == 0 and "mstarfw pack folder1" in r.stderr
