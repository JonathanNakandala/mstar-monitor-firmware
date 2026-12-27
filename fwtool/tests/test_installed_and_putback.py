"""`fwtool status --image`, the names of the menus, files that may not go near a chip, and `fwtool restore flash`."""

import hashlib
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import privatedir
from fwtool import backup, cli, flashcopy, installed, ladder, layout, look, private, putback, stock
from fwtool.firmware import Descriptor, sha256
from test_fwtool import BASE
from test_fwtool_ladder import images, without_fixes  # noqa: F401  (fixtures)
from test_fwtool_ladder import pytestmark as needs_real
from test_stock import with_menu  # noqa: F401  (fixture)

UNIT = "desk"
END_FIELD = 12  # of the start-up descriptor


@pytest.fixture(autouse=True)
def book(tmp_path, monkeypatch):
    yield privatedir.records(tmp_path, monkeypatch, UNIT)
    for path in tmp_path.rglob("*.bin"):
        path.unlink()


# -- what is installed ---------------------------------------------------------------------------------


def test_every_reviewed_menu_has_a_name():
    assert set(installed.MENUS) == set(ladder.LINTED_BODIES)


def test_a_menu_with_nothing_to_start_it_and_a_sound_one(with_menu, monkeypatch):
    found = installed.describe(with_menu)
    assert found.known and found.starts and found.loader and found.manager and not found.stock
    monkeypatch.setattr(ladder, "LOADER_PREFIX", "0" * 64)
    found = installed.describe(with_menu)
    assert not found.loader and any("no loader" in p for p in found.problems)


def test_a_module_nobody_knows_is_said(with_menu, monkeypatch):
    monkeypatch.setattr(ladder, "MANAGER_SECTOR", "0" * 64)
    found = installed.describe(with_menu)
    assert not found.manager and any("does not know" in p for p in found.problems) and found.runs is None


def test_an_image_that_would_not_start():
    broken = bytearray(BASE)
    broken[0x40000] ^= 1
    found = installed.describe(bytes(broken))
    assert found.known and found.starts is False and "would not start" in installed.report(found)


@pytest.mark.parametrize("image", [b"\xff" * layout.FLASH_SIZE, bytes(1000), b""])
def test_an_unknown_image_says_what_can_and_cannot_be_told(tmp_path, image, capsys):
    path = tmp_path / "x.bin"
    path.write_bytes(image)
    assert look.run(["status", "--image", str(path)]) == 1
    text = capsys.readouterr().out
    assert "What can be told" in text and "What cannot be told" in text and "fits together" not in text


def test_no_hash_of_the_image_is_shown(tmp_path, with_menu, capsys):
    path = tmp_path / "x.bin"
    path.write_bytes(with_menu)
    look.run(["status", "--image", str(path)])
    assert hashlib.sha256(with_menu).hexdigest()[:12] not in capsys.readouterr().out


@needs_real
def test_the_real_stages_are_named(images, without_fixes):
    stock_image = images[0]["stock"]
    found = installed.describe(stock_image)
    assert found.stock and found.starts and not found.problems and "STOCK" in installed.report(found)
    for name, chip in without_fixes.items():
        found = installed.describe(chip)
        assert found.known and found.starts and not found.problems, (name, found.problems)
        assert found.stock == (name == "stock")
        assert found.manager == (name in ("manager", "copy-a", "copy-b"))
        assert found.runs == {"copy-a": "copy a (M2T102 C1)", "copy-b": "copy b (M2T102 C1)"}.get(name)
    damaged = bytearray(without_fixes["copy-b"])
    damaged[layout.CODE_COPIES[1] + 100] ^= 1
    found = installed.describe(bytes(damaged))
    assert found.runs == "copy a (M2T102 C1)" and any("copy b is not usable" in p for p in found.problems)


def test_the_start_up_range_of_a_real_chip_is_read_and_the_closed_area_after_it_is_not():
    """M2T102's start-up range ends at 0x15e474; the made-up image's is much shorter."""
    chip = bytearray(BASE)
    struct.pack_into("<I", chip, layout.DESCRIPTOR + END_FIELD, 0x15E474)
    seen = []

    def read(at, size):
        seen.append((at, at + size))
        return bytes(chip[at : at + size])

    image = installed.read_parts(read)
    assert Descriptor.at(bytes(chip), layout.DESCRIPTOR).end == 0x15E474
    assert image[0x30000:0x15E474] == bytes(chip[0x30000:0x15E474])
    assert not any(a < 0x17E480 and b > 0x15E478 for a, b in seen)


@needs_real
def test_status_reads_only_the_parts_it_needs(images, without_fixes):
    chip, seen = without_fixes["copy-b"], []

    def read(at, size):
        seen.append((at, at + size))
        return chip[at : at + size]

    assert installed.describe(installed.read_parts(read)).lines == installed.describe(chip).lines
    assert sum(b - a for a, b in seen) < 4_000_000
    assert not any(a < 0x17E480 and b > 0x15E478 for a, b in seen), "Secure R2 is not read"


# -- a program for the emulator is no firmware ----------------------------------------------------------


def test_an_elf_file_is_refused_everywhere(tmp_path, monkeypatch, capsys):
    from fwtool import usb_bridge

    monkeypatch.setattr(usb_bridge, "open_device", lambda: pytest.fail("a device was opened"))
    elf, good, out = tmp_path / "program.elf", tmp_path / "good.bin", tmp_path / "out.bin"
    elf.write_bytes(b"\x7fELF" + bytes(100))
    good.write_bytes(BASE)
    info = tmp_path / "menu.json"
    info.write_text("{}")
    for argv in (["flash", "--base", good, "--target", elf], ["flash", "--base", elf, "--target", good],
                 ["module", "--base", good, "--module", elf, "--out", out],
                 ["copy", "--base", good, "--body", elf, "--info", info, "--copy", "a", "--sequence", "1", "--out", out],
                 ["stock", "menu-off", "--base", elf, "--out", out], ["status", "--image", elf]):
        assert cli.main([str(a) for a in argv]) == 1, argv
        assert not out.exists()
    assert "ELF" in capsys.readouterr().err


# -- restore flash ---------------------------------------------------------------------------------------


def saved(image, unit=UNIT):
    """A real `backup flash` of a simulated monitor that holds `image`."""
    folder = private.of(unit)
    return flashcopy.take(folder, lambda at, n: image[at : at + n], route="simulated", chunk=0x100000,
                          chip_id=layout.JEDEC_ID.hex(), say=lambda _t: None)


@pytest.fixture
def pair(with_menu):
    """(a backup with the menu, a backup of now: the menu switched off)."""
    return saved(with_menu), saved(stock.menu_off(with_menu)), with_menu


def test_restore_flash_goes_through_flash(tmp_path, pair, monkeypatch):
    wanted, now, _ = pair
    calls = []
    monkeypatch.setattr(cli, "main", lambda argv: calls.append(argv) or 0)
    base = ["flash", "--from", str(wanted), "--current", str(now), "--unit", UNIT]
    assert putback.run(base) == 0
    assert putback.run([*base, "--write", "--session", "back", "--preflight-report", "r.json", "--boot-critical"]) == 0
    dry, real = calls
    assert dry[0] == "flash" and "--write" not in dry
    assert dry[dry.index("--base") + 1] == str(now / "read-1.bin")
    assert dry[dry.index("--target") + 1] == str(wanted / "read-1.bin")
    assert {"--write", "--boot-critical", "--preflight-report"} <= set(real) and "--no-programmer" not in real


def test_restore_flash_on_a_simulated_chip(tmp_path, pair):
    wanted, now, image = pair
    chip = tmp_path / "chip.bin"
    chip.write_bytes((now / "read-1.bin").read_bytes())
    argv = ["restore", "flash", "--from", str(wanted), "--current", str(now), "--unit", UNIT, "--simulate", str(chip)]
    assert cli.main([*argv, "--write", "--session", str(tmp_path / "back")]) == 0
    assert chip.read_bytes() == image


def test_restore_flash_refuses_before_it_calls_flash(tmp_path, pair, monkeypatch, capsys):
    wanted, now, image = pair
    monkeypatch.setattr(cli, "main", lambda argv: pytest.fail("flash was called"))

    def refused(why, source=wanted, current=now, unit=UNIT, *extra):
        assert putback.run(["flash", "--from", str(source), "--current", str(current), "--unit", unit, *extra]) == 1
        assert why in capsys.readouterr().err

    refused("equal", source=now)
    refused("not 'other'", unit="other")
    refused("--preflight-report", wanted, now, UNIT, "--write", "--session", "s")
    refused("--session", wanted, now, UNIT, "--write")
    other = bytearray(image)
    other[0x500000] ^= 1
    if flashcopy.image_problems(bytes(other))[0] == []:
        refused("two monitors", source=saved(bytes(other)))
    (wanted / "read-2.bin").write_bytes(b"x")
    refused("", source=wanted)


def test_restore_by_session_still_belongs_to_the_main_parser(tmp_path):
    assert cli.main(["restore", "--session", str(tmp_path / "s")]) == 0  # the dry run


def test_verify_and_info_of_such_a_backup(pair, capsys):
    wanted, _, image = pair
    assert backup.run(["verify", str(wanted)]) == 0 and backup.run(["info", str(wanted)]) == 0
    text = capsys.readouterr().out
    assert sha256(image)[:12] not in text and flashcopy.KEEP_PRIVATE in text
