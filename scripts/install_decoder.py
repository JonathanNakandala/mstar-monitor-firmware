#!/usr/bin/env python3
"""Put the AEON processor module from the ghidra-aeon folder into Ghidra, so that Ghidra can read the firmware's code.

  poetry run python scripts/install_decoder.py --check    change nothing; exit 1 if Ghidra does not have this version
  poetry run python scripts/install_decoder.py            compile the module and install it

Get the module first (it is a repository of its own):

  git clone https://github.com/JonathanNakandala/ghidra-aeon

The module is compiled in a temporary folder with Ghidra's own compiler, so a faulty source never reaches Ghidra. Replaced files are
kept in private/ghidra-backup/. A file that Ghidra has and the module does not is named and left alone. Close Ghidra before installing.

GHIDRA_INSTALL_DIR names Ghidra's folder if it is somewhere unusual, JAVA_HOME the Java to use.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "mstarfw" / "src"))

from mstarfw.core.envcheck import find_ghidra  # noqa: E402

SOURCE = REPO / "ghidra-aeon"
BACKUPS = REPO / "private" / "ghidra-backup"
MODULE = Path("Ghidra/Processors/Aeon")
LANGUAGES = Path("data/languages")
COMPILED = LANGUAGES / "aeon.sla"
PARTS = {LANGUAGES: {".slaspec", ".sinc", ".cspec", ".ldefs", ".pspec"}, Path("data/patterns"): {".xml"}}
JAVA = ("/opt/homebrew/opt/openjdk*", "/usr/local/opt/openjdk*")  # Homebrew does not put its Java where others find it


def sources(module: Path) -> list[Path]:
    """The files of the module that Ghidra needs, relative to its folder. The aeon.sla in the clone is an old format and is not used."""
    found = [folder / p.name for folder, endings in PARTS.items() if (module / folder).is_dir()
             for p in (module / folder).iterdir() if p.suffix in endings]
    return sorted(found) + [Path("Module.manifest")] * (module / "Module.manifest").is_file()


def ghidra() -> Path:
    found, how = find_ghidra(os.environ, Path.home())
    if found is None:
        sys.exit(f"Ghidra: {how}. Install it, or name its folder in GHIDRA_INSTALL_DIR")
    return found.resolve().parents[1] if found.is_file() else found  # found.is_file(): support/analyzeHeadless on the PATH


def java_environment() -> dict[str, str]:
    env = dict(os.environ)
    if "JAVA_HOME" in env:
        if not Path(env["JAVA_HOME"]).is_dir():
            sys.exit(f"JAVA_HOME={env['JAVA_HOME']} is not a folder")
        return env
    for pattern in JAVA:
        for folder in sorted(Path("/").glob(pattern[1:] + "/libexec/openjdk.jdk/Contents/Home")):
            env["JAVA_HOME"] = str(folder)
    return env


def compile_module(source: Path, install: Path, work: Path) -> list[Path]:
    """Copy the module into `work`, compile it there and return its files."""
    compiler = install / "support" / "sleigh"
    if not compiler.is_file():
        sys.exit(f"Ghidra has no language compiler at {compiler}")
    if not (source / LANGUAGES / "aeon.slaspec").is_file():
        sys.exit(f"no AEON module in {source}. Get it with: git clone https://github.com/JonathanNakandala/ghidra-aeon")
    names = sources(source)
    for name in names:
        (work / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, work / name)
    result = subprocess.run([compiler, work / LANGUAGES / "aeon.slaspec"], text=True, errors="replace", env=java_environment(),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    output = work / COMPILED
    # The exit code alone is not reliable; `work` started without a compiled file.
    if (result.returncode != 0 or any(line.startswith("ERROR") for line in result.stdout.splitlines())
            or not output.is_file() or output.stat().st_size == 0):
        sys.exit(f"{result.stdout}\ncompiling failed (exit code {result.returncode}); Ghidra was not changed")
    return names + [COMPILED]


def differing(work: Path, names: list[Path], target: Path) -> list[Path]:
    return [n for n in names if not (target / n).is_file() or (target / n).read_bytes() != (work / n).read_bytes()]


def replace(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + ".new")
    try:
        shutil.copyfile(source, partial)
        partial.chmod(0o644)
        os.replace(partial, destination)
    finally:
        partial.unlink(missing_ok=True)


def install_files(work: Path, names: list[Path], target: Path) -> None:
    """Copy `names` into `target`; if anything goes wrong, put the old files back."""
    BACKUPS.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=BACKUPS))
    existed = [n for n in names if (target / n).is_file()]
    for name in existed:
        (backup / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target / name, backup / name)
    if existed:
        print(f"the {len(existed)} replaced files are kept in {backup}")
    try:
        for name in names:
            replace(work / name, target / name)
        if differing(work, names, target):
            raise OSError("the installed files are not what was copied")
    except BaseException:
        print("installing failed; putting the old files back", file=sys.stderr)
        for name in names:
            if name in existed:
                replace(backup / name, target / name)
            else:
                (target / name).unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="only compare; change nothing")
    args = parser.parse_args(argv)

    install = ghidra()
    target = install / MODULE
    with tempfile.TemporaryDirectory(prefix="aeon-decoder-") as tmp:
        work = Path(tmp)
        names = compile_module(SOURCE, install, work)
        changed = differing(work, names, target)
        for name in changed:
            print(f"differs: {name}" if (target / name).is_file() else f"missing: {name}")
        for name in sorted(set(sources(target)) - set(names)):
            print(f"only in Ghidra, left alone: {name}")
        if not changed:
            print(f"up to date: {target}")
        elif args.check:
            print("Ghidra does not have this version; run without --check to install it")
            return 1
        else:
            install_files(work, changed, target)
            print(f"installed {len(changed)} files in {target}; start Ghidra again to use them")
    return 0


if __name__ == "__main__":
    sys.exit(main())
