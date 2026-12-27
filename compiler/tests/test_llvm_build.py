"""compiler/llvm_build.py: the pinned version, the patches, one build tree, and the check that the build is up to date."""
import re
import subprocess

import aeon_run as ar
import llvm_build as lb
import pytest

needs_build = pytest.mark.skipif(ar.CLANG is None, reason="the compiler is not built (compiler/llvm_build.py)")


def test_the_cmake_line():
    cmd = lb.cmake_command()
    assert "-DLLVM_ENABLE_PROJECTS=clang;lld" in cmd and "-DLLVM_EXPERIMENTAL_TARGETS_TO_BUILD=Aeon" in cmd
    assert "-DCMAKE_BUILD_TYPE=Release" in cmd and str(lb.BUILD) in cmd and str(lb.SRC / "llvm") in cmd
    # the build inside the build needs the instruction tables too
    assert f"-DAEON_GEN_DIR={lb.GEN}" in cmd and f"-DCROSS_TOOLCHAIN_FLAGS_NATIVE=-DAEON_GEN_DIR={lb.GEN}" in cmd


def test_every_program_comes_from_one_tree():
    assert {"clang", "lld", "llc", "llvm-mc"} <= set(lb.PROGRAMS)


def test_a_missing_checkout_says_how_to_get_it(monkeypatch, tmp_path):
    monkeypatch.setattr(lb, "ROOT", tmp_path)
    monkeypatch.setattr(lb, "SRC", tmp_path / "none")
    with pytest.raises(lb.Stop, match=f"git clone .*{lb.TAG}"):
        lb.check_pin()
    assert "git clone" in lb.status()["checkout"]


def test_another_version_is_refused(monkeypatch, tmp_path):
    subprocess.run(["git", "init", "-q", tmp_path], check=True)
    monkeypatch.setattr(lb, "SRC", tmp_path)
    with pytest.raises(lb.Stop, match=lb.COMMIT):
        lb.check_pin()


def test_the_patches_are_separate():
    """Each touches files no other one touches, and only in llvm, clang or lld."""
    seen = set()
    for p in sorted(lb.PATCHES.glob("*.patch")):
        files = set(re.findall(r"^\+\+\+ b/(\S+)", p.read_text(), re.M))
        assert files and not files & seen, p.name
        assert {f.split("/")[0] for f in files} <= {"llvm", "clang", "lld"}
        seen |= files
    assert not seen & set(lb.LINKS)


def test_the_tables_are_written_only_when_they_change(monkeypatch, tmp_path):
    monkeypatch.setattr(lb, "GEN", tmp_path)
    lb.write_tables()
    before = {p.name: p.stat().st_mtime_ns for p in tmp_path.iterdir()}
    lb.write_tables()
    assert len(before) == 9 and before == {p.name: p.stat().st_mtime_ns for p in tmp_path.iterdir()}


def test_the_hash_follows_the_inputs(monkeypatch, tmp_path):
    monkeypatch.setattr(lb, "ROOT", tmp_path)
    monkeypatch.setattr(lb, "HERE", tmp_path)
    monkeypatch.setattr(lb, "GEN", tmp_path / "gen")
    (tmp_path / "Aeon").mkdir()
    (tmp_path / "Aeon/a.cpp").write_text("1")
    first = lb.inputs_hash()
    (tmp_path / "Aeon/a.cpp").write_text("2")
    assert first != lb.inputs_hash()


@needs_build
@pytest.mark.skipif(ar.BIN != lb.BUILD / "bin", reason="AEON_LLVM_BIN names another build")
def test_the_build_is_up_to_date():
    assert lb.up_to_date(), "compiler/ changed after the last build: run `compiler/llvm_build.py build`"


@needs_build
@pytest.mark.parametrize("name,option", [("clang", "-print-targets"), ("llc", "--version"), ("llvm-mc", "--version")])
def test_the_programs_know_aeon(name, option):
    assert lb.TAG.removeprefix("llvmorg-") in subprocess.run([ar.tool(name), "--version"], capture_output=True, text=True).stdout
    assert re.search(r"^\s+aeon\s+- AEON R2", subprocess.run([ar.tool(name), option], capture_output=True, text=True).stdout, re.M)
