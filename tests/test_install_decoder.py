"""scripts/install_decoder.py on a pretend Ghidra: it compiles before it installs, keeps the old files, and puts them back on a failure."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "install_decoder.py"
_spec = importlib.util.spec_from_file_location("install_decoder", SCRIPT)
dec = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dec)

# Stands in for Ghidra's compiler. The first word of the source says how it behaves.
FAKE_SLEIGH = f"""#!{sys.executable}
import pathlib, sys
spec = pathlib.Path(sys.argv[1])
mode = spec.read_text().split()[0]
if mode == "crash":
    sys.exit(3)
if mode == "error":
    spec.with_suffix(".sla").write_text("partial")
    print("ERROR No output produced")
elif mode != "silent":
    spec.with_suffix(".sla").write_text("compiled " + spec.read_text())
"""


@pytest.fixture
def env(tmp_path, monkeypatch):
    """(module folder, installed module folder) of a pretend clone and Ghidra."""
    source, install = tmp_path / "clone", tmp_path / "ghidra"
    target = install / dec.MODULE
    for directory in (source / dec.LANGUAGES, source / "data/patterns", target / dec.LANGUAGES, install / "support"):
        directory.mkdir(parents=True)
    for name in ("sleigh", "analyzeHeadless"):
        (install / "support" / name).write_text(FAKE_SLEIGH)
        (install / "support" / name).chmod(0o755)
    (source / "Module.manifest").write_text("")
    (source / "data/patterns/starts.xml").write_text("<p/>")
    (source / "data/patterns/NOTICE").write_text("text")
    (source / dec.LANGUAGES / "aeon.slaspec").write_text("good new")
    (source / dec.LANGUAGES / "aeon.sinc").write_text("new sinc")
    (source / dec.LANGUAGES / "aeon.sla").write_text("<old format>")
    (target / dec.LANGUAGES / "aeon.slaspec").write_text("good old")
    (target / dec.LANGUAGES / "aeon.sla").write_text("old binary")
    monkeypatch.setenv("GHIDRA_INSTALL_DIR", str(install))
    monkeypatch.setenv("JAVA_HOME", str(tmp_path))
    monkeypatch.setattr(dec, "SOURCE", source)
    monkeypatch.setattr(dec, "BACKUPS", tmp_path / "backups")
    return source, target


def contents(directory):
    return {p.relative_to(directory).as_posix(): p.read_text() for p in directory.rglob("*") if p.is_file()}


INSTALLED = {"Module.manifest": "", "data/patterns/starts.xml": "<p/>", "data/languages/aeon.slaspec": "good new", "data/languages/aeon.sinc": "new sinc",
             "data/languages/aeon.sla": "compiled good new"}


def test_install_compiles_and_keeps_the_old_files(env, tmp_path, capsys):
    _, target = env
    assert dec.main([]) == 0
    assert contents(target) == INSTALLED
    (backup,) = (tmp_path / "backups").iterdir()
    assert contents(backup) == {"data/languages/aeon.slaspec": "good old", "data/languages/aeon.sla": "old binary"}
    assert "missing: data/languages/aeon.sinc" in capsys.readouterr().out


def test_a_ghidra_without_the_module_gets_all_of_it(env):
    _, target = env
    for p in list((target / dec.LANGUAGES).iterdir()):
        p.unlink()
    for folder in (target / dec.LANGUAGES, target / "data", target):
        folder.rmdir()
    assert dec.main(["--check"]) == 1 and not target.exists()
    assert dec.main([]) == 0
    assert contents(target) == INSTALLED


def test_check_reports_and_changes_nothing(env, tmp_path, capsys):
    _, target = env
    before = contents(target)
    assert dec.main(["--check"]) == 1
    assert contents(target) == before and not (tmp_path / "backups").exists()
    assert "differs: data/languages/aeon.slaspec" in capsys.readouterr().out


def test_check_passes_after_install_and_notices_a_stale_binary(env, capsys):
    _, target = env
    dec.main([])
    assert dec.main(["--check"]) == 0
    (target / dec.COMPILED).write_text("stale")
    assert dec.main(["--check"]) == 1
    assert "differs: data/languages/aeon.sla\n" in capsys.readouterr().out


@pytest.mark.parametrize("mode", ["crash", "error", "silent"])
def test_a_faulty_source_does_not_reach_ghidra(env, mode):
    source, target = env
    (source / dec.LANGUAGES / "aeon.slaspec").write_text(mode)
    before = contents(target)
    with pytest.raises(SystemExit, match="compiling failed"):
        dec.main([])
    assert contents(target) == before


def test_a_failed_copy_puts_the_old_files_back(env, monkeypatch):
    _, target = env
    before = contents(target)
    real = dec.replace

    def fail_on_binary(source, destination):
        if destination.name == "aeon.sla" and "aeon-decoder-" in str(source):
            raise OSError("disk full")
        real(source, destination)

    monkeypatch.setattr(dec, "replace", fail_on_binary)
    with pytest.raises(OSError, match="disk full"):
        dec.main([])
    assert contents(target) == before


def test_what_is_missing_is_named(env, monkeypatch, tmp_path):
    source, _ = env
    monkeypatch.setattr(dec, "SOURCE", tmp_path / "nowhere")
    with pytest.raises(SystemExit, match="git clone"):
        dec.main(["--check"])
    monkeypatch.setenv("GHIDRA_INSTALL_DIR", str(tmp_path / "nowhere"))
    with pytest.raises(SystemExit, match="GHIDRA_INSTALL_DIR"):
        dec.main(["--check"])
