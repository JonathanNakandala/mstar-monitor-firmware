"""Tests of dg.py. All test text here is ours."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dg  # noqa: E402


def plan(*lines, level="-Os"):
    return dg.plan_from_source("\n".join(f"/* {line} */" for line in lines), level)


def test_words():
    assert dg.tcl_words(r'a "b c" {d {e f}} [g "h i"] "j\"k"') == ["a", "b c", "d {e f}", '[g "h i"]', r"j\"k"]
    with pytest.raises(dg.NotUnderstood):
        dg.tcl_words("{ a")


@pytest.mark.parametrize("text, expected", [
    ("aeon-*-*", True), ("avr-*-*", False), ("avr-*-* *-*-elf", True), ("int32plus", True), ("int128", False),
    ("! int128", True), ("{ avr-*-* } && int32", False), ("{ avr-*-* aeon-*-* } && { ! int128 }", True),
    ("int128 || int32", True), ("! { avr-*-* int128 }", True), ("", False)])
def test_selector(text, expected):
    assert dg.selector(text) is expected


def test_no_directives():
    p = dg.plan_from_source("int main(void) { return 0; }", "-O0")
    assert (p.flags, p.left_out, p.skip) == ([], [], "")


def test_options():
    p = plan('{ dg-options "-fwrapv -fno-tree-vrp" }', '{ dg-additional-options "-std=gnu89" }',
             '{ dg-additional-options "-DX" { target avr-*-* } }')
    assert p.flags == ["-fwrapv", "-std=gnu89"]
    assert p.left_out == ["-fno-tree-vrp"]
    assert not p.skip


def test_unknown_things_are_named():
    assert "option -fmagic" in plan('{ dg-options "-fmagic" }').skip
    assert "dg-magic" in plan("{ dg-magic yes }").skip
    assert "effective target magic" in plan("{ dg-require-effective-target magic }").skip


def test_requirements():
    assert not plan("{ dg-require-effective-target int32plus }").skip
    assert "128-bit" in plan("{ dg-require-effective-target int128 }").skip
    assert not plan('{ dg-require-stack-size "128 * 4 + 16" }').skip
    assert "stack" in plan('{ dg-require-stack-size "1024 * 1024 * 1024" }').skip
    assert "not handled" in plan('{ dg-require-stack-size "open()" }').skip


def test_skip_if():
    assert not plan('{ dg-skip-if "small" { avr-*-* } }').skip
    assert "no files" in plan('{ dg-skip-if "no files" { freestanding } }').skip
    line = '{ dg-skip-if "why" { *-*-* } { "-O0" "-O1" } { "" } }'
    assert plan(line, level="-O0").skip and not plan(line, level="-O2").skip
    line = '{ dg-skip-if "why" { *-*-* } { "*" } { "-Os" } }'
    assert plan(line, level="-O0").skip and not plan(line, level="-Os").skip
    line = '{ dg-skip-if "why" { *-*-* } "-fwrapv" "" }'
    assert plan('{ dg-options "-fwrapv" }', line).skip and not plan(line).skip


def test_only_for_some_targets():
    assert not plan("{ dg-do run }").skip
    assert "avr" in plan("{ dg-do run { target avr-*-* } }").skip
    assert "compile" in plan("{ dg-do compile }").skip


def test_timeout_and_expected_failure():
    assert plan("{ dg-timeout-factor 4 }").time_factor == 4
    assert plan('{ dg-xfail-run-if "known" { aeon-*-* } }').xfail == "known"
    assert not plan('{ dg-xfail-run-if "known" { avr-*-* } }').xfail


def test_x_file():
    p = dg.plan_from_x('# comment\nload_lib a.exp\nif [istarget "avr-*-*"] {\n  return 1\n}\n'
                       'lappend additional_flags "-fno-trapping-math"\nreturn 0\n')
    assert p.flags == ["-fno-trapping-math"] and not p.skip
    assert dg.plan_from_x("if { ! [check_effective_target_int128] } {\n return 1; \n}\nreturn 0;").skip
    assert dg.plan_from_x('if { [istarget "avr-*-*"] && [check_effective_target_int32] } {\n return 1\n}\nreturn 0').skip == ""
    assert "not handled" in dg.plan_from_x("exec something").skip
