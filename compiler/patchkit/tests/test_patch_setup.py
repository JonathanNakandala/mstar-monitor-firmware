"""`patch.py --setup` copies the built tools and names what is missing, and which firmware file is taken for what. Made-up files
but for the last test; nothing is built or run."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("patchkit_patch", Path(__file__).parents[1] / "patch.py")
patch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patch)

source = patch.source
LLVM_BINS = ("clang-23", "lld", "llvm-mc", "llvm-nm", "llvm-objdump")


def built(root: Path) -> list[Path]:
    llvm, emu = root / "toolchain-work/llvm-build", root / "emulator-rs/target/release"
    files = [llvm / "bin" / n for n in LLVM_BINS] + [emu / "emu"] + [emu / "examples" / n for n in patch.EMU_EXAMPLES]
    for f in [*files, llvm / "lib/clang/23/include/stddef.h"]:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f.name)
    return files


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(patch, "ROOT", tmp_path)
    monkeypatch.setattr(patch, "WORK", tmp_path / ".mstarfw/patchkit")
    monkeypatch.delenv("AEON_LLVM_BIN", raising=False)
    monkeypatch.delenv("EMU_BIN", raising=False)
    return tmp_path


def test_setup_copies_the_release_build(root):
    files = built(root)
    patch.setup()
    assert sorted(p.name for p in (patch.WORK / "bin").iterdir()) == sorted(f.name for f in files)
    assert (patch.WORK / "lib/clang/23/include/stddef.h").is_file()


def test_setup_names_what_is_not_built_and_copies_nothing(root):
    built(root)[-1].unlink()
    with pytest.raises(patch.PatchError, match="examples/deflate_opt.*cargo build"):
        patch.setup()
    assert not (patch.WORK / "bin").exists()


def test_setup_takes_the_tools_that_the_environment_names(root, monkeypatch):
    files = built(root / "elsewhere")
    monkeypatch.setenv("AEON_LLVM_BIN", str(root / "elsewhere/toolchain-work/llvm-build/bin"))
    monkeypatch.setenv("EMU_BIN", str(root / "elsewhere/emulator-rs/target/release/emu"))
    patch.setup()
    assert sorted(p.name for p in (patch.WORK / "bin").iterdir()) == sorted(f.name for f in files)
    assert (patch.WORK / "lib/clang/23/include/stddef.h").is_file()


@pytest.fixture
def library(root, monkeypatch):
    """No firmware yet. `source` and `patch` look into a folder of this test."""
    folder = root / "firmware-library"
    folder.mkdir()
    dump, update = folder / "UP2718Q-full-1.bin", folder / "up2718q.dat"
    monkeypatch.setattr(source, "DUMP", dump)
    monkeypatch.setattr(source, "UPDATE", update)
    monkeypatch.setattr(patch, "DUMP", dump)
    monkeypatch.setattr(patch, "FIRMWARE", dump)
    return dump, update


def test_the_firmware_is_asked_for_before_the_tools(library, capsys):
    """Nothing is built here, and the message is about the file."""
    assert patch.main(["--setup"]) == 2
    said = capsys.readouterr().err
    assert "Dell's update file as firmware-library/up2718q.dat" in said and "full dump" in said and "not built" not in said


def test_a_wrong_file_is_refused(library):
    dump, update = library
    for data in (b"", bytes(100), bytes(source.flashfit.HEAD_END + 1), bytes(source.flashfit.DUMP_SIZE)):
        update.write_bytes(data)
        with pytest.raises(source.SourceError, match="up2718q.dat is not Dell's update file"):
            source.read(source.find())
    dump.write_bytes(bytes(source.flashfit.HEAD_END + 1))
    with pytest.raises(source.SourceError, match="not a full dump"):
        source.read(source.find())


def test_only_the_command_itself_takes_the_update_file(library, monkeypatch, capsys):
    """firmware/loader and firmware/menu import patch.py. For them the program still comes from a full dump, also after a run
    with the update file."""
    _, update = library
    update.write_bytes(b"x")
    monkeypatch.setattr(source, "read", lambda path: b"image")
    monkeypatch.setattr(source, "program", lambda path, image: b"program")
    monkeypatch.setattr(patch.api, "check_image", lambda app: "ok")
    assert patch.main(["--setup"]) == 2 and "not built" in capsys.readouterr().err
    assert (patch.WORK / "from-update/app.bin").read_bytes() == b"program"
    assert not (patch.WORK / "app.bin").exists()
    for use in (patch.read_dump, patch.stock_image, patch.Stock):
        with pytest.raises(patch.PatchError, match="full dump.*update file is not enough"):
            use()


needs_both = pytest.mark.skipif(not (source.DUMP.is_file() and source.UPDATE.is_file()),
                                reason="needs a full dump and Dell's update file (up2718q.dat) in firmware-library/")


@needs_both
def test_dump_and_update_file_give_the_same_16_mib():
    """True for a dump of a monitor on which nothing was changed."""
    assert source.read(source.DUMP) == source.read(source.UPDATE)
