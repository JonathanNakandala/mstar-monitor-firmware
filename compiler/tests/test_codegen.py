"""Every file in codegen/ (`; RUN:`) and mc/ (`# RUN:`) says how to run llc or llvm-mc and what the output must contain.

This runs those lines through the shell, with the programs of our build in front of the PATH, so LLVM's own test runner is not needed.
In a line, %s is the file, %t a scratch name and %board the board id.
"""
import os
import re
import subprocess
from pathlib import Path

import aeon_run as ar
import pytest

HERE = Path(__file__).resolve().parent
CASES = sorted((HERE / "codegen").glob("*.ll")) + sorted((HERE / "mc").glob("*.s"))
BOARD = ar.BOARD


BIN = ar.BIN
pytestmark = pytest.mark.skipif(not (ar.LLC and ar.tool("FileCheck")), reason="the compiler is not built (compiler/llvm_build.py)")


def run_lines(path: Path) -> list[str]:
    lines, cur = [], ""
    for raw in path.read_text().splitlines():
        m = re.match(r"[;#]\s*RUN:\s*(.*)$", raw)
        if not m:
            continue
        text = m.group(1)
        if text.endswith("\\"):
            cur += text[:-1] + " "
            continue
        lines.append((cur + text).strip())
        cur = ""
    return lines


@pytest.mark.parametrize("case", CASES, ids=[c.stem for c in CASES])
def test_lit_file(case, tmp_path):
    runs = run_lines(case)
    assert runs, f"{case.name} has no RUN line"
    env = dict(os.environ, PATH=f"{BIN}:{os.environ['PATH']}")
    for i, line in enumerate(runs):
        cmd = line.replace("%s", str(case)).replace("%t", str(tmp_path / "t")).replace("%board", BOARD)
        r = subprocess.run(["bash", "-o", "pipefail", "-c", cmd], capture_output=True, text=True, env=env, cwd=tmp_path)
        assert r.returncode == 0, f"{case.name} RUN {i}: {line}\n{r.stdout[-2500:]}\n{r.stderr[-2500:]}"
