"""The command line of `binlint` (emulator-rs/crates/binlint), which checks built code from its bytes, and the files it reads."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "mstarfw/src"), str(ROOT / "compiler/patchkit")]

import api  # noqa: E402
import patch  # noqa: E402

TARGET = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "emulator-rs/target"))
TOOL = TARGET / "release/binlint"
MADE = patch.WORK / "app.bin"  # the unpacked program of your own dump; made when it is missing
STOCK = MADE
DATA = ROOT / "emulator-rs/crates/binlint/data"
KIT = ROOT / "compiler/patchkit"
FILES = {
    "--symbols": KIT / "stock/stock_up2718q.tsv",
    "--index": KIT / "functions.tsv",
    "--runtime": patch.RUNTIME_LD,
    "--confidence": ROOT / "emulator-rs/data/isa/aeon_r2_confidence.json",
    "--policy": DATA / "policy.json",
    "--irq": DATA / "irq_registers.json",
}


def build_tool() -> None:
    subprocess.run(["cargo", "build", "--manifest-path", str(ROOT / "emulator-rs/Cargo.toml"), "--release", "--locked", "-p", "binlint"],
                   check=True, env={**os.environ, "CARGO_TARGET_DIR": str(TARGET)})


def stock() -> Path:
    """The program that hooks and calls are held against. Any other than Dell's M2T102 is refused."""
    path = patch.stock_image() if STOCK == MADE else STOCK
    api.check_image(path.read_bytes())
    return path


def arguments(kind: str, checked: Path, description: Path, report: Path) -> list[str]:
    """`kind`: "--patched", "--module" or "--slot"."""
    paths = {"--stock": stock(), kind: checked, "--desc": description, "--report": report, **FILES}
    return [str(TOOL), *(str(x) for pair in paths.items() for x in pair)]
