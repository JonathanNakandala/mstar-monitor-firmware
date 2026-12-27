"""Environment self-check behind `mstarfw doctor`: Python and packages, the repository, firmware files, optional tools, schemas.

Every check is a `Check(group, name, status, detail, required, part, fix)`; status is `ok`, `warn` or `fail`. A check that is not
`required` never reports `fail` (a missing optional piece is `warn`). `part` names the only part of the project that needs the
piece; it is empty for a needed or an optional one (see `Check.need`). `fix` says how to get it. Only paths, sizes and versions are reported: firmware
files are tested for existence, size and whether they are a Git LFS pointer (their first bytes are compared, never shown), and no
partition is read. All inputs (environment, PATH, home, repo) are parameters so the result is testable. Nothing here prints.
"""

from __future__ import annotations

import ctypes.util
import glob
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from importlib import metadata, resources
from pathlib import Path
from typing import Callable, Mapping

MIN_PYTHON = (3, 15)
LFS_PREFIX = b"version https://git-lfs.github.com/spec/v1"
REQUIRED_PACKAGES = ("typer", "structlog")
INSTALL = "poetry install"
# (package, the part that needs it or "" when it is only nice to have, what it does, how to get it)
OPTIONAL_PACKAGES = (("rich", "", "coloured and boxed terminal output", INSTALL),
                     ("numpy", "comparing images", "extra `analysis`: `matrix`, and the nearest known image in `triage`", INSTALL),
                     ("pillow", "pictures and fonts", "extra `png`: PNG files", INSTALL), ("pytest", "running the tests", "", INSTALL),
                     ("scipy", "calibration", "computes the colour tables", "poetry install --with calibration"))
MIN_RUST = (1, 98)
RUST_FIX = "install it from https://rustup.rs, then `rustup toolchain install 1.98.1`"
COMPILER = "toolchain-work/llvm-build/bin/clang"
SPOTREAD = "Argyll_V3.5.0/bin/spotread"  # where calibration/patches/measure.py looks
HIDAPI_FILES = ("/opt/homebrew/lib/libhidapi.dylib", "/usr/local/lib/libhidapi.dylib")
# (label, path or pattern relative to the repository root). None of these files is shipped: they are your own copies.
LIBRARY = "firmware-library/mstar/mst9u4"
FIRMWARE_FILES = (("Dell UP2718Q flash dump", "firmware-library/UP2718Q-full-1.bin"), ("KTC M27P20 Pro", f"{LIBRARY}/ktc-m27p20p/*.bin"),
                  ("Cooler Master GP27U", f"{LIBRARY}/cooler-master-gp27u/*.bin"), ("LG 28MQ780", f"{LIBRARY}/lg-28mq780/*update-image*.bin"),
                  ("Dough Spectrum One", f"{LIBRARY}/dough-spectrum-one/*.bin"))
IMAGE_SUFFIXES, PACKAGE_SUFFIXES = (".bin", ".dat", ".rom", ".fw", ".img"), (".upg", ".zip", ".pkg", ".exe", ".7z", ".dmg")
FUNCTION_INDEX = "private/functions.tsv"
GHIDRA_DIRS = ("~/ghidra*", "~/dev/ghidra*", "~/Downloads/ghidra*", "/Applications/ghidra*", "/opt/ghidra*", "/opt/homebrew/opt/ghidra*",
               "/opt/homebrew/opt/ghidra*/libexec", "/usr/local/opt/ghidra*/libexec", "/opt/homebrew/Caskroom/ghidra/*/ghidra*", "/usr/local/opt/ghidra*", "/usr/share/ghidra*")


@dataclass(frozen=True)
class Check:
    group: str
    name: str
    status: str  # ok | warn | fail
    detail: str = ""
    required: bool = False
    part: str = ""
    fix: str = ""

    @property
    def need(self) -> str:
        """`needed`, `part` (only the part of the project named in `part` uses it) or `optional`."""
        return "needed" if self.required else "part" if self.part else "optional"

    def as_dict(self) -> dict:
        return {**self.__dict__, "need": self.need}


def _mk(group: str, name: str, good: bool, detail: str, required: bool, part: str = "", fix: str = "") -> Check:
    return Check(group, name, "ok" if good else ("fail" if required else "warn"), detail, required, part, "" if good else fix)


def find_repo(start: Path | None = None, hint: Path | None = None) -> Path | None:
    """The repository root: `hint`, else the nearest parent of the package or `start` holding mstarfw/pyproject.toml and firmware-library/."""
    def is_repo(p: Path) -> bool:
        return (p / "mstarfw" / "pyproject.toml").is_file() and (p / "firmware-library").is_dir()

    if hint is not None:
        return hint if is_repo(hint) else None
    for base in (Path(__file__).resolve(), (start or Path.cwd()).resolve()):
        for p in (base, *base.parents):
            if is_repo(p):
                return p
    return None


def python_checks() -> list[Check]:
    v = sys.version_info
    py = f"{v.major}.{v.minor}.{v.micro}"
    out = [_mk("Python", "interpreter", (v.major, v.minor) >= MIN_PYTHON, f"{py} at {sys.executable} (needs >= {MIN_PYTHON[0]}.{MIN_PYTHON[1]})", True,
               fix="install Python 3.15, then `poetry env use python3.15` and `poetry install`")]
    try:
        from mstarfw import __version__
        out.append(Check("Python", "mstarfw", "ok", f"{__version__} from {Path(__file__).resolve().parents[1]}", True))
    except ImportError as e:  # pragma: no cover
        out.append(Check("Python", "mstarfw", "fail", str(e), True))
    return out


def package_checks() -> list[Check]:
    def ver(name: str) -> str | None:
        try:
            return metadata.version(name)
        except metadata.PackageNotFoundError:
            return None

    out = [_mk("Packages", n, ver(n) is not None, ver(n) or "not installed", True, fix=INSTALL) for n in REQUIRED_PACKAGES]
    out += [_mk("Packages", n, ver(n) is not None, ver(n) or "not installed" + (f" ({why})" if why else ""), False, part, fix)
            for n, part, why, fix in OPTIONAL_PACKAGES]
    return out


def env_checks(env: Mapping[str, str], which=shutil.which) -> list[Check]:
    prefix, venv = Path(sys.prefix), env.get("VIRTUAL_ENV")
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    where = f"virtualenv {prefix}" + (" (poetry)" if "pypoetry" in str(prefix) else "")
    poetry = which("poetry")
    return [_mk("Environment", "virtualenv", in_venv, where if in_venv else "not in a virtualenv", False,
                fix="run commands as `poetry run mstarfw ...`"),
            _mk("Environment", "poetry", poetry is not None, poetry or "not on PATH", False,
                fix="https://python-poetry.org, or `pip install ./mstarfw` for the firmware tool alone"),
            Check("Environment", "VIRTUAL_ENV", "ok", venv or "(unset)", False)]


def repo_checks(repo: Path | None) -> list[Check]:
    if repo is None:
        return [Check("Repository", "root", "warn", "not found; the checks for the emulator, the compiler and your files were skipped",
                      fix="run it inside the repository, or give --repo")]
    out = [Check("Repository", "root", "ok", str(repo))]
    idx = repo / FUNCTION_INDEX
    if idx.is_file():
        header = idx.read_text(encoding="utf-8", errors="replace").split("\n", 1)[0].split("\t")
        want = {"address", "size", "name"}
        out.append(_mk("Repository", "function index", want <= set(header), f"{idx.relative_to(repo)}, columns {len(header)}"
                       + ("" if want <= set(header) else f", missing {sorted(want - set(header))}"), False))
    else:
        out.append(Check("Repository", "function index", "warn", f"no {FUNCTION_INDEX}: a list of functions of your own, for the option `--index`",
                         fix="none is included; mstarfw/README.md, \"Files of your own\", says what goes in it"))
    return out


def _firmware(label: str, path: Path, repo: Path) -> Check:
    rel, part, fix = path.relative_to(repo), "some tests", "only if you want to run those tests: docs/firmware-files.md"
    if not path.is_file():
        return Check("Firmware", label, "warn", f"absent: {rel}", part=part, fix=fix)
    size = path.stat().st_size
    with path.open("rb") as f:
        lfs = f.read(len(LFS_PREFIX)) == LFS_PREFIX
    return Check("Firmware", label, "warn" if lfs else "ok", f"{rel}, {size} bytes" + (" (Git LFS pointer, not the image)" if lfs else ""), part=part)


def your_files(repo: Path | None) -> list[Path]:
    """The user's firmware files: directly in firmware-library/, images before packages."""
    folder = None if repo is None else repo / "firmware-library"
    if folder is None or not folder.is_dir():
        return []
    found = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES + PACKAGE_SUFFIXES]
    return sorted(found, key=lambda p: (p.suffix.lower() in PACKAGE_SUFFIXES, p.name))


def firmware_checks(repo: Path | None) -> list[Check]:
    if repo is None:
        return []
    known = [_firmware(label, next(iter(sorted(repo.glob(rel))), repo / rel), repo) for label, rel in FIRMWARE_FILES]
    if yours := [p.name for p in your_files(repo)]:
        known.append(Check("Firmware", "your files", "ok", f"{len(yours)} in firmware-library/: {', '.join(yours[:5])}" + (", ..." if len(yours) > 5 else "")))
    return known


def find_emu(repo: Path | None, env: Mapping[str, str]) -> tuple[Path | None, str]:
    """The emulator binary: EMU_BIN, else the newest emulator-rs/target*/release/emu. Returns (path, how)."""
    explicit = env.get("EMU_BIN")
    if explicit:
        p = Path(explicit).expanduser()
        return (p, "EMU_BIN") if p.is_file() else (None, f"EMU_BIN={explicit} is not a file")
    if repo is not None:
        found = [p for p in (repo / "emulator-rs").glob("target*/release/emu") if p.is_file()]
        if found:
            return max(found, key=lambda p: p.stat().st_mtime), "emulator-rs/target*/release/emu"
    return None, "not built yet"


def find_compiler(repo: Path | None, env: Mapping[str, str]) -> tuple[Path | None, str]:
    """The compiler's `clang`: in the folder AEON_LLVM_BIN, else where `compiler/llvm_build.py` builds it. Returns (path, how)."""
    if explicit := env.get("AEON_LLVM_BIN"):
        p = Path(explicit).expanduser() / "clang"
        return (p, "AEON_LLVM_BIN") if p.is_file() else (None, f"AEON_LLVM_BIN={explicit} has no clang")
    if repo is not None and (p := repo / COMPILER).is_file():
        return p, COMPILER
    return None, "not built yet"


def find_ghidra(env: Mapping[str, str], home: Path, which=shutil.which) -> tuple[Path | None, str]:
    cand = env.get("GHIDRA_INSTALL_DIR")
    if cand:
        p = Path(cand).expanduser()
        return (p, "GHIDRA_INSTALL_DIR") if (p / "support" / "analyzeHeadless").is_file() else (None, f"GHIDRA_INSTALL_DIR={cand} has no support/analyzeHeadless")
    w = which("analyzeHeadless")
    if w:
        return Path(w), "PATH"
    for pat in GHIDRA_DIRS:
        for p in sorted(glob.glob(str(home) + pat[1:] if pat.startswith("~") else pat)):
            if (Path(p) / "support" / "analyzeHeadless").is_file():
                return Path(p), "common install folder"
    return None, "not found"


def rust_version(which=shutil.which) -> str | None:
    """`rustc --version`, None without Rust. A broken or slow installation counts as no version, not as a failure here."""
    exe = which("rustc")
    if exe is None or which("cargo") is None:
        return None
    try:
        return subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=20, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def rust_check(version: str | None) -> Check:
    m = re.match(r"rustc (\d+)\.(\d+)", version or "")
    good = m is not None and (int(m[1]), int(m[2])) >= MIN_RUST
    detail = "not installed" if version is None else version or "`rustc --version` gave no answer"
    return _mk("Tools", "Rust", good, detail if good or version is None else f"{detail} (needs >= {MIN_RUST[0]}.{MIN_RUST[1]})", False,
               "building the emulator", RUST_FIX)


def usb_check(find: Callable[[str], object] = importlib.util.find_spec, library: Callable[[str], str | None] = ctypes.util.find_library) -> Check:
    """The `hid` package and the hidapi library it loads. Neither is loaded, and no USB device is opened or listed."""
    try:
        package = "hid" in sys.modules or find("hid") is not None
    except (ImportError, ValueError):
        package = False
    lib = next((x for n in ("hidapi", "hidapi-hidraw", "hidapi-libusb") if (x := library(n))), None) or next((x for x in HIDAPI_FILES if Path(x).is_file()), None)
    missing = [w for w, there in (("Python package `hid`", package), ("hidapi library", lib)) if not there]
    return _mk("Tools", "USB (hidapi)", not missing, f"package `hid`, {lib}" if not missing else "missing: " + " and ".join(missing), False,
               "talking to a monitor over USB: calibration and the flash tool", "`poetry install --with usb` and `brew install hidapi` (Linux: your distribution's hidapi)")


def meter_check(repo: Path | None, which=shutil.which) -> Check:
    local = None if repo is None else repo / SPOTREAD
    found = str(local) if local is not None and local.is_file() else which("spotread")
    return _mk("Tools", "ArgyllCMS", found is not None, found or "spotread not found", False, "measuring colours with a colorimeter",
               "version 3.5.0 from https://www.argyllcms.com, unpacked in the repository")


def tool_checks(repo: Path | None, env: Mapping[str, str], home: Path, which=shutil.which) -> list[Check]:
    emu, how = find_emu(repo, env)
    g, ghow = find_ghidra(env, home, which)
    zipper = which("7zz") or which("7z")
    native = "mstar_native" in sys.modules or importlib.util.find_spec("mstar_native") is not None
    out = [rust_check(rust_version(which)),
           _mk("Tools", "emu binary", emu is not None, f"{emu} ({how})" if emu else how, False, "running firmware on this computer",
               "(cd emulator-rs && cargo build --release --locked -p emu-cli), or name a built one in EMU_BIN")]
    cc, chow = find_compiler(repo, env)
    if repo is not None or cc is not None:
        out.append(_mk("Tools", "AEON compiler", cc is not None, f"{cc} ({chow})" if cc else chow, False, "compiling C for the monitor",
                       "docs/setup.md, \"The AEON compiler\": about half an hour, or name the folder of a built one in AEON_LLVM_BIN"))
    return [*out, _mk("Tools", "Ghidra", g is not None, f"{g} ({ghow})" if g else ghow, False, "reading the firmware's machine code",
                      "docs/setup.md, \"Ghidra\"; name its folder in GHIDRA_INSTALL_DIR if it is somewhere unusual"),
            _mk("Tools", "SDCC", which("sdcc") is not None, which("sdcc") or "not found", False, "compiling C for the standby processor (pm8051/)",
                "`brew install sdcc` (Debian, Ubuntu: `sudo apt install sdcc`); docs/standby/changing.md"),
            _mk("Tools", "7-Zip", zipper is not None, zipper or "neither 7zz nor 7z found", False, "opening .7z update packages", "`brew install sevenzip`"),
            usb_check(), meter_check(repo, which),
            _mk("Tools", "mstar_native", native, "loads on use" if native else "not built", False,
                "finding code in a firmware (`mstarfw code`). Everything else works without it, slower",
                fix="poetry run maturin develop -m mstar-py/Cargo.toml --release --locked")]


def schema_checks() -> list[Check]:
    from mstarfw.report import model, schema

    out = []
    try:
        schema.load_schema()
        out.append(Check("Schemas", "report format", "ok", model.SCHEMA_ID, True))
    except Exception as e:  # noqa: BLE001  (a broken install is reported, not raised)
        out.append(Check("Schemas", "report format", "fail", f"report.schema.json unreadable: {e}", True, fix="the installation is damaged: `poetry install` again"))
    try:
        data = json.loads(resources.files("mstarfw").joinpath("data/picture_tables.json").read_text(encoding="utf-8"))
        out.append(Check("Schemas", "picture tables", "ok", f"schema_version {data.get('schema_version')}", True))
    except Exception as e:  # noqa: BLE001
        out.append(Check("Schemas", "picture tables", "fail", f"data/picture_tables.json unreadable: {e}", True, fix="the installation is damaged: `poetry install` again"))
    ddc = resources.files("mstarfw").joinpath("data/ddc")
    if ddc.is_dir():
        try:
            meta = json.loads(ddc.joinpath("families.json").read_text(encoding="utf-8"))
            out.append(Check("Schemas", "monitor command tables", "ok", f"schema_version {meta.get('schema_version')}, source {meta.get('source')}", True))
        except Exception as e:  # noqa: BLE001
            out.append(Check("Schemas", "monitor command tables", "fail", f"data/ddc/families.json unreadable: {e}", True, fix="the installation is damaged: `poetry install` again"))
    return out


def collect(repo_hint: Path | None = None, env: Mapping[str, str] | None = None, home: Path | None = None, start: Path | None = None,
            which=shutil.which) -> list[Check]:
    env = os.environ if env is None else env
    repo = find_repo(start, repo_hint)
    if repo_hint is not None and repo is None:
        repo_note = [Check("Repository", "root", "warn", f"{repo_hint} is not the repository root (needs mstarfw/pyproject.toml and firmware-library/)",
                           fix="give the folder that holds mstarfw/ and firmware-library/")]
    else:
        repo_note = repo_checks(repo)
    return (python_checks() + package_checks() + env_checks(env, which) + repo_note + firmware_checks(repo)
            + tool_checks(repo, env, home or Path.home(), which) + schema_checks())
