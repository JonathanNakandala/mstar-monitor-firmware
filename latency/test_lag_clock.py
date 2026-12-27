"""The options of lag_clock and of run.sh. No test here can open a window.

The program under test is lag_clock.swift cut off before it first asks macOS for anything on screen: what is left reads the
options, prints what it read and stops. The whole file is only type-checked, never run.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
CUT = "let app = NSApplication.shared\n"
READ = 97  # the cut program's exit code when it accepts the options

needs_swift = pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("swiftc"), reason="needs macOS and swiftc")


@pytest.fixture(scope="module")
def clock(tmp_path_factory):
    folder = tmp_path_factory.mktemp("lag_clock")
    before, cut, _ = (HERE / "lag_clock.swift").read_text().partition(CUT)
    assert cut, "the line to cut at is gone: fix CUT, never run the whole program here"
    source = folder / "options.swift"
    source.write_text(before + f'print("read|\\(path)|\\(monitor)|\\(onlyBuiltin)|\\(seconds ?? -1)")\nexit({READ})\n')
    subprocess.run(["swiftc", source, "-o", folder / "options"], check=True, timeout=600)

    def run(*arguments):
        return subprocess.run([folder / "options", *arguments], capture_output=True, text=True, timeout=30)

    return run


@needs_swift
def test_the_whole_program_compiles():
    subprocess.run(["swiftc", "-typecheck", HERE / "lag_clock.swift"], check=True, timeout=600)


@needs_swift
@pytest.mark.parametrize("arguments, read", [
    (["a.csv"], "a.csv|UP2718Q|false|-1.0"),
    (["a.csv", "--monitor", "LG ULTRA", "--seconds", "2.5", "--only-builtin"], "a.csv|LG ULTRA|true|2.5"),
    (["--seconds", "3", "a.csv"], "a.csv|UP2718Q|false|3.0"),
])
def test_right_options_are_read(clock, arguments, read):
    r = clock(*arguments)
    assert (r.returncode, r.stdout) == (READ, f"read|{read}\n")


@needs_swift
@pytest.mark.parametrize("arguments, why", [
    ([], "no log file named"),
    (["a.csv", "--only-bultin"], "unknown option '--only-bultin'"),
    (["a.csv", "-s", "3"], "unknown option '-s'"),
    (["a.csv", "b.csv"], "unexpected argument 'b.csv'"),
    (["a.csv", "--seconds"], "--seconds needs a value"),
    (["a.csv", "--monitor"], "--monitor needs a value"),
    (["a.csv", "--monitor", "--only-builtin"], "--monitor needs a value"),
    (["a.csv", "--monitor", ""], "--monitor needs a value"),
    (["a.csv", "--seconds", "ten"], "not 'ten'"),
    (["a.csv", "--seconds", "0"], "not '0'"),
    (["a.csv", "--seconds", "-5"], "not '-5'"),
    (["a.csv", "--seconds", "nan"], "not 'nan'"),
    (["a.csv", "--seconds", "inf"], "not 'inf'"),
])
def test_wrong_options_are_refused(clock, arguments, why):
    r = clock(*arguments)
    assert r.returncode == 2
    assert why in r.stderr
    assert "usage: lag_clock" in r.stderr and "--only-builtin " in r.stderr


@needs_swift
def test_help(clock):
    r = clock("--help")
    assert r.returncode == 0
    assert "usage: lag_clock" in r.stdout and "--only-builtin " in r.stdout


@pytest.mark.skipif(not shutil.which("zsh"), reason="needs zsh")
def test_run_sh_passes_the_options_and_the_exit_code(tmp_path):
    """A copy of run.sh with a stand-in for swiftc: nothing is compiled, and the clock's source is not even there."""
    (tmp_path / "latency").mkdir()
    shutil.copy(HERE / "run.sh", tmp_path / "latency")
    swiftc = tmp_path / "bin" / "swiftc"
    swiftc.parent.mkdir()
    swiftc.write_text('#!/bin/sh\nfor last; do :; done\n'
                      'printf \'#!/bin/sh\\nprintf "%%s|" "$@"\\nexit 2\\n\' > "$last"\nchmod +x "$last"\n')
    swiftc.chmod(0o755)
    mktemp = swiftc.with_name("mktemp")  # so that run.sh leaves nothing outside this folder
    mktemp.write_text(f"#!/bin/sh\necho '{tmp_path}'\n")
    mktemp.chmod(0o755)
    env = os.environ | {"PATH": f"{swiftc.parent}{os.pathsep}{os.environ['PATH']}", "ZDOTDIR": str(tmp_path)}
    r = subprocess.run(["zsh", "-f", tmp_path / "latency" / "run.sh", "--monitor", "LG ULTRA", "--seconds", "x"],
                       env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 2
    log, *rest = r.stdout.split("|")
    assert log.endswith(".csv")
    assert rest == ["--monitor", "LG ULTRA", "--seconds", "x", ""]
