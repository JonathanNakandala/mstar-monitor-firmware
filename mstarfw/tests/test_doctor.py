"""`mstarfw doctor`: required pieces fail (exit 1), optional pieces warn (exit 0), nothing from firmware files is printed."""

import json
from importlib import metadata

import pytest
from typer.testing import CliRunner

from mstarfw.cli import app
from mstarfw.commands import doctor as doctor_cmd
from mstarfw.core import envcheck
from mstarfw.report import render, validate

runner = CliRunner()


@pytest.fixture()
def fake_repo(tmp_path, monkeypatch):
    # a Ghidra that this computer has installed must not change the result; folders below the (made-up) home still count
    monkeypatch.setattr(envcheck, "GHIDRA_DIRS", tuple(p for p in envcheck.GHIDRA_DIRS if p.startswith("~")))
    repo = tmp_path / "repo"
    (repo / "mstarfw").mkdir(parents=True)
    (repo / "mstarfw" / "pyproject.toml").write_text("[project]\n")
    (repo / "firmware-library").mkdir()
    return repo


def library_file(repo, monitor, name):
    p = repo / envcheck.LIBRARY / monitor / name
    p.parent.mkdir(parents=True)
    return p


def by_name(checks, name):
    return next(c for c in checks if c.name == name)


def test_clean_checkout_reads_as_fine(fake_repo, tmp_path):
    checks = envcheck.collect(fake_repo, env={}, home=tmp_path / "home")
    assert not [c for c in checks if c.status == "fail"]
    assert by_name(checks, "KTC M27P20 Pro").status == "warn"
    assert by_name(checks, "emu binary").status == "warn" and by_name(checks, "Ghidra").status == "warn"
    assert by_name(checks, "function index").status == "warn"
    assert all(c.status != "fail" for c in checks if not c.required)
    rep = doctor_cmd.build_report(checks, [])
    text = render(rep, "text")
    assert rep.exit_code == 0 and not rep.findings and text.startswith("Everything that is needed is here.")
    assert "WARN" not in text and "MISSING" not in text and "You have no firmware file yet" in text


def test_every_missing_piece_names_its_part_and_the_way_to_get_it(fake_repo, tmp_path, monkeypatch):
    monkeypatch.setattr(envcheck.importlib.util, "find_spec", lambda n: None)
    monkeypatch.delitem(envcheck.sys.modules, "mstar_native", raising=False)
    checks = envcheck.collect(fake_repo, env={}, home=tmp_path / "home", which=lambda n: None)
    away = [c for c in checks if c.status != "ok"]
    assert {"Rust", "emu binary", "AEON compiler", "Ghidra", "SDCC", "ArgyllCMS", "7-Zip", "mstar_native"} <= {c.name for c in away}
    assert not [c.name for c in away if not c.fix]
    text = render(doctor_cmd.build_report(checks), "text")
    assert all(c.fix in text for c in away)


def test_usb_check_loads_nothing_and_names_what_is_missing():
    c = envcheck.usb_check(find=lambda n: None, library=lambda n: "/x/libhidapi.so")
    assert c.status == "warn" and "Python package `hid`" in c.detail and "calibration" in c.part and "hidapi" in c.fix
    assert envcheck.usb_check(find=lambda n: object(), library=lambda n: "/x/libhidapi.so").status == "ok"


@pytest.mark.parametrize("version,status", [(None, "warn"), ("", "warn"), ("rustc 1.97.0 (x)", "warn"), ("rustc 1.98.0 (x)", "ok"), ("rustc 2.0.1", "ok")])
def test_rust_version(version, status):
    assert envcheck.rust_check(version).status == status


def test_a_missing_needed_piece_says_how_to_fix_it(monkeypatch):
    monkeypatch.setattr(envcheck, "MIN_PYTHON", (99, 0))
    rep = doctor_cmd.build_report(envcheck.python_checks(), [])
    assert rep.exit_code == 1 and "To fix: install Python" in render(rep, "text") and "what to do next" not in render(rep, "text")


def test_emu_bin_env_and_target_glob(fake_repo, tmp_path):
    emu = tmp_path / "myemu"
    emu.write_text("x")
    assert envcheck.find_emu(fake_repo, {"EMU_BIN": str(emu)}) == (emu, "EMU_BIN")
    assert envcheck.find_emu(fake_repo, {"EMU_BIN": str(tmp_path / "nope")})[0] is None
    for d in ("target_a", "target_b"):
        (fake_repo / "emulator-rs" / d / "release").mkdir(parents=True)
        (fake_repo / "emulator-rs" / d / "release" / "emu").write_text("x")
    p, how = envcheck.find_emu(fake_repo, {})
    assert p.name == "emu" and "target*" in how


def test_the_compiler_is_found_in_the_folder_that_aeon_llvm_bin_names(fake_repo, tmp_path):
    assert envcheck.find_compiler(fake_repo, {}) == (None, "not built yet")
    built, mine = fake_repo / envcheck.COMPILER, tmp_path / "llvm/bin/clang"
    for p in (built, mine):
        p.parent.mkdir(parents=True)
        p.touch()
    assert envcheck.find_compiler(fake_repo, {})[0] == built
    env = {"AEON_LLVM_BIN": str(mine.parent)}
    assert envcheck.find_compiler(fake_repo, env) == (mine, "AEON_LLVM_BIN") == envcheck.find_compiler(None, env)
    wrong = {"AEON_LLVM_BIN": str(tmp_path)}  # a wrong name is said, not passed over
    assert envcheck.find_compiler(fake_repo, wrong)[0] is None
    for e, status in ((env, "ok"), (wrong, "warn")):
        c = by_name(envcheck.tool_checks(fake_repo, e, tmp_path / "h", lambda n: None), "AEON compiler")
        assert c.status == status and "AEON_LLVM_BIN" in c.detail


def test_ghidra_env_path_and_folders(tmp_path):
    g = tmp_path / "ghidra_11"
    (g / "support").mkdir(parents=True)
    (g / "support" / "analyzeHeadless").write_text("x")
    assert envcheck.find_ghidra({"GHIDRA_INSTALL_DIR": str(g)}, tmp_path, lambda n: None) == (g, "GHIDRA_INSTALL_DIR")
    assert envcheck.find_ghidra({"GHIDRA_INSTALL_DIR": str(tmp_path)}, tmp_path, lambda n: None)[0] is None
    assert envcheck.find_ghidra({}, tmp_path, lambda n: "/x/analyzeHeadless")[1] == "PATH"
    assert envcheck.find_ghidra({}, tmp_path, lambda n: None) == (g, "common install folder")  # ~/ghidra* pattern


def test_homebrew_s_ghidra_is_found(tmp_path, monkeypatch):
    """Homebrew keeps the program one level down, in `libexec`."""
    real = [p for p in envcheck.GHIDRA_DIRS if p.startswith("/opt/homebrew/opt")]
    monkeypatch.setattr(envcheck, "GHIDRA_DIRS", [str(tmp_path) + p for p in real])
    g = tmp_path / "opt/homebrew/opt/ghidra/libexec"
    (g / "support").mkdir(parents=True)
    (g / "support" / "analyzeHeadless").touch()
    assert envcheck.find_ghidra({}, tmp_path / "home", lambda n: None)[0] == g


def test_missing_required_package_fails(monkeypatch):
    real = metadata.version

    def fake(name):
        if name == "typer":
            raise metadata.PackageNotFoundError(name)
        return real(name)

    monkeypatch.setattr(metadata, "version", fake)
    c = by_name(envcheck.package_checks(), "typer")
    assert c.status == "fail" and c.required


def test_old_python_fails(monkeypatch):
    monkeypatch.setattr(envcheck, "MIN_PYTHON", (99, 0))
    assert envcheck.python_checks()[0].status == "fail"


def test_lfs_pointer_and_no_contents_printed(fake_repo):
    ktc = library_file(fake_repo, "ktc-m27p20p", "ktc.bin")
    ktc.write_bytes(envcheck.LFS_PREFIX + b"\noid sha256:SECRETMARKER\nsize 1\n")
    gp = library_file(fake_repo, "cooler-master-gp27u", "gp27u.bin")
    gp.write_bytes(b"\x00" * 100 + b"SECRETMARKER")
    checks = envcheck.firmware_checks(fake_repo)
    assert "LFS pointer" in by_name(checks, "KTC M27P20 Pro").detail and by_name(checks, "KTC M27P20 Pro").status == "warn"
    assert by_name(checks, "Cooler Master GP27U").status == "ok"
    text = render(doctor_cmd.build_report(checks), "text")
    assert "SECRETMARKER" not in text and "1 of 5 known files: Cooler Master GP27U" in text
    assert "112 bytes" in by_name(checks, "Cooler Master GP27U").detail


def test_cli_json_valid_and_real_repo_runs():
    r = runner.invoke(app, ["doctor", "--json"])
    doc = json.loads(r.stdout)
    assert validate(doc) == [] and r.exit_code == doc["data"]["counts"]["fail"] and r.exit_code in (0, 1)
    assert {"Python", "Packages", "Tools", "Schemas"} <= {c["group"] for c in doc["data"]["checks"]}


def test_cli_bad_repo_hint_warns_not_fails(tmp_path):
    r = runner.invoke(app, ["doctor", "--repo", str(tmp_path), "--json"])
    assert r.exit_code == 0 and "not the repository root" in r.stdout


def test_golden_tools_and_firmware(golden, fake_repo, tmp_path):
    library_file(fake_repo, "cooler-master-gp27u", "gp27u.bin").write_bytes(b"\x01" * 64)
    emu = tmp_path / "emu"
    emu.write_text("x")
    checks = [c for c in envcheck.collect(fake_repo, env={"EMU_BIN": str(emu)}, home=tmp_path / "h", which=lambda n: None) if c.group in ("Firmware", "Tools")
              and c.name not in ("USB (hidapi)", "mstar_native")]  # these two look at this computer
    golden.compare("doctor/fake-repo", render(doctor_cmd.build_report(checks), "text"))
    golden.assert_ok()
