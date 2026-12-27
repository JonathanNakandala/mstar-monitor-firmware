"""The images the comparison runs: stock, made from your own dump or Dell's update file, and a patched copy of it. For the emulator only.

Both are files below the git-ignored `.mstarfw/`. The file is read without its `HOLES` (compiler/flashfit.py), and both images have
0xFF there, so neither can be flashed. In a patched image the program is compressed into the same place as stock's, and the one
checksum word that the loader tests is set for it. The signature and the checksum at the end of the image stay as they were, so
they no longer match.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "compiler"), str(ROOT / "compiler/patchkit"), str(ROOT / "mstarfw" / "src")]
import source  # noqa: E402

APP_BASE = 0x203800  # run-time address of application offset 0
APP_SHA256 = "1a9f57c7d185155d38977fe0568c1621f378e696e208972146a36a69d36bb7be"  # the only program these recipes are for
DUMP = source.DUMP
WORK = ROOT / ".mstarfw" / "recipes"
STOCK, APP = WORK / "stock.bin", WORK / "app.bin"  # made by prepare()
RELEASE = Path(os.environ.get("EMU_BIN") or ROOT / "emulator-rs/target/release/emu").resolve().parent
BIN = ROOT / ".mstarfw" / "patch-gate" / "bin"  # copies of the emulator, so that a build during a run cannot change them
BUILD = "cargo build --release --locked -p emu-cli --bin emu --example recipe_probe --example deflate_opt"
LED_REGISTERS = HERE / "led_registers.json"
DESCRIPTOR = 0x10000  # what the loader starts: eight words, among them start and end of the image, and the checksum over it
CRC_WORD_AT = DESCRIPTOR + 0x14


class RecipeError(Exception):
    pass


class ImageError(RecipeError):
    pass


def number(v) -> int:
    return v if isinstance(v, int) else int(v, 0)


def repo(path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def setup(folder: Path = RELEASE) -> None:
    """Copy the emulator programs from a build."""
    (BIN / "examples").mkdir(parents=True, exist_ok=True)
    for name in ("emu", "examples/recipe_probe", "examples/deflate_opt"):
        if not (Path(folder) / name).is_file():
            raise RecipeError(f"{Path(folder) / name} is not built. In emulator-rs/: {BUILD}, or name a built emu in EMU_BIN")
        shutil.copy2(Path(folder) / name, BIN / name)


def prepare() -> None:
    """Make STOCK and APP from the dump or the update file, unless they are there and still right."""
    try:
        path = source.find()
        stock = source.read(path)
        if STOCK.is_file() and APP.is_file() and STOCK.read_bytes() == stock and sha(APP.read_bytes()) == APP_SHA256:
            return
        app = source.program(path, stock)
    except source.SourceError as e:
        raise ImageError(str(e)) from e
    if sha(app) != APP_SHA256:
        raise ImageError(f"{path.name} holds another program version than M2T102, for which the recipes were made. {source.WANTED}")
    not_tracked(STOCK)
    WORK.mkdir(parents=True, exist_ok=True)
    for path, data in ((APP, app), (STOCK, stock)):
        with tempfile.NamedTemporaryFile(dir=WORK, delete=False) as tmp:
            tmp.write(data)
        Path(tmp.name).replace(path)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- where files may go ----------------------------------------------------------------------------------------------------------

def not_tracked(path: Path, root: Path = ROOT) -> None:
    """Refuse a place that git would pick up: these files hold the firmware."""
    if not any((p / ".git").exists() for p in (root, *root.parents)):
        return  # no git repository, so nothing can be committed by mistake
    try:
        ignored = subprocess.run(["git", "-C", str(root), "check-ignore", "-q", str(path)], check=False).returncode == 0
    except OSError:
        ignored = False
    if not ignored:
        raise RecipeError(f"{path} is not git-ignored: refusing")


def out_dir(name: str) -> Path:
    if not name or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for c in name):
        raise RecipeError("name: lower-case letters, digits, - and _ only")
    out = WORK / name
    not_tracked(out / "x.bin")
    out.mkdir(parents=True, exist_ok=True)
    if out.resolve() != out:
        raise RecipeError(f"{out} goes through a link: refusing")
    return out


# --- the change ------------------------------------------------------------------------------------------------------------------

def edit_list(recipe: dict) -> list[tuple[int, bytes, bytes, str]]:
    """(application offset, old, new, source) of every change. The old bytes are always required and must be there."""
    out: list[tuple[int, bytes, bytes, str]] = []
    app = APP.read_bytes()

    def at_addr(v) -> int:
        return number(v) - APP_BASE

    for e in recipe.get("edits", []):
        off = number(e["offset"]) if "offset" in e else at_addr(e["addr"])
        out.append((off, bytes.fromhex(e["old"]), bytes.fromhex(e["new"]), "edits"))
    if "patch_toml" in recipe:
        from mstarfw.image import patchfile
        for e in patchfile.load(repo(recipe["patch_toml"])).edits:
            if e.target != "app":
                raise RecipeError(f"patch_toml: target {e.target!r}: only the application can be changed here")
            out.append((e.offset, e.old, e.new, "patch_toml"))
    for c in recipe.get("code", []):
        blob = repo(c["blob"]).read_bytes()
        if "sha256" in c and sha(blob) != c["sha256"]:
            raise RecipeError(f"code blob {c['blob']}: sha256 differs from the recipe")
        off = at_addr(c["addr"])
        here = app[off:off + len(blob)] if off >= 0 else b""
        if "old" in c:
            old = bytes.fromhex(c["old"])
        elif "old_sha256" in c:
            if sha(here) != c["old_sha256"]:
                raise RecipeError(f"code at {c['addr']}: the replaced bytes differ from old_sha256")
            old = here
        else:
            raise RecipeError(f"code at {c['addr']}: old or old_sha256 is required")
        out.append((off, old, blob, "code"))
    pokes = list(recipe.get("hooks", []))
    if "pokes_file" in recipe:
        path = repo(recipe["pokes_file"])
        if not path.is_file():
            raise RecipeError(f"{recipe['pokes_file']} is missing: build the recipe's patch.toml first (compiler/patchkit/patch.py)")
        pokes += json.loads(path.read_text())
    for p in pokes:
        out.append((at_addr(p["addr"]), bytes.fromhex(p["old"]), bytes.fromhex(p["new"]), "hooks"))
    out.sort(key=lambda e: e[0])
    end = 0
    for off, old, new, origin in out:
        where = f"{origin} at offset {off:#x}"
        if len(old) != len(new) or not new:
            raise RecipeError(f"{where}: old and new must have the same non-zero length")
        if off < end or off + len(new) > len(app):
            raise RecipeError(f"{where}: overlaps another change or lies outside the application")
        if app[off:off + len(old)] != old:
            raise RecipeError(f"{where}: the stock bytes differ from the guard; nothing was built")
        end = off + len(new)
    return out


# --- the image -------------------------------------------------------------------------------------------------------------------

def descriptor(flash: bytes) -> dict:
    words = [int.from_bytes(flash[DESCRIPTOR + 4 * i:DESCRIPTOR + 4 * i + 4], "little") for i in range(8)]
    return {"start": words[0], "end": words[3], "crc": words[5]}


def boot_crc(flash: bytes) -> int:
    """The CRC-32 that the loader computes over the image before it starts it."""
    from mstarfw.core.checksums import crc32_boot

    d = descriptor(flash)
    return crc32_boot(flash[d["start"]:d["end"]])


def compressed(app: bytes, room: int, out: Path, bin_dir: Path) -> tuple[bytes, str]:
    """`app` as a DEFLATE stream of at most `room` bytes: the maker's encoder, else the slow optimal one."""
    from mstarfw.codecs import gzip133

    stream = gzip133.compress(app, 9)
    if len(stream) <= room:
        return stream, "gzip 1.3.3"
    source, target = out / "deflate.in", out / "deflate.out"
    source.write_bytes(app)
    try:
        r = subprocess.run([str(bin_dir / "examples" / "deflate_opt"), str(source), str(target)], capture_output=True, text=True, check=False)
        if r.returncode:
            raise ImageError(f"deflate_opt failed: {r.stderr.strip()[-500:]}")
        stream = target.read_bytes()
    finally:
        source.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
    if zlib.decompress(stream, -15) != app:
        raise ImageError("deflate_opt: the stream does not give the program back")
    if len(stream) > room:
        raise ImageError(f"the changed application does not fit the stock slot: {len(stream)} bytes for {room}")
    return stream, "deflate_opt"


def with_app(stock: bytes, app: bytes, out: Path, bin_dir: Path) -> tuple[bytes, str]:
    """`stock` with another program in the same slot. The six bytes behind the stream stay where they are: the loader finds
    them by the length of the image, which does not change."""
    from mstarfw.image.model import FirmwareImage

    img = FirmwareImage.parse(stock)
    start, room, tail = len(img.head), len(img.app.stream), img.app.tail
    stream, encoder = compressed(app, room, out, bin_dir)
    flash = bytearray(stock)
    flash[start:start + room + len(tail)] = stream + bytes(room - len(stream)) + tail
    return bytes(flash), encoder


def build(recipe: dict, out: Path, bin_dir: Path = BIN) -> tuple[Path, dict]:
    stock, app = STOCK.read_bytes(), APP.read_bytes()
    if boot_crc(stock) != descriptor(stock)["crc"] or with_app(stock, app, out, bin_dir)[0] != stock:
        raise ImageError("the stock image and its unpacked program do not give each other")
    edits = edit_list(recipe)
    if not edits:
        raise RecipeError("the recipe changes nothing (edits, patch_toml, code, hooks or pokes_file)")
    new = bytearray(app)
    for off, _old, val, _source in edits:
        new[off:off + len(val)] = val
    flash, encoder = with_app(stock, bytes(new), out, bin_dir)
    good = bytearray(flash)
    good[CRC_WORD_AT:CRC_WORD_AT + 4] = boot_crc(flash).to_bytes(4, "little")
    image = out / "flash_patched.bin"
    image.write_bytes(good)
    info = {"image": str(image.relative_to(ROOT)), "sha256": sha(good), "encoder": encoder,
            "changes": [{"offset": hex(o), "addr": hex(o + APP_BASE), "length": len(n), "source": s} for o, _, n, s in edits],
            "app_bytes_changed": sum(a != b for a, b in zip(app, new)),
            "flash_bytes_changed": sum(a != b for a, b in zip(stock, good)), "note": "for the emulator only; not flashable"}
    return image, info


def register_table(out: Path, extra: Path = LED_REGISTERS) -> Path:
    """The Dell register table plus the rows of `extra`, written to `out` for the probe. A row inside a refused span is refused.
    LED_REGISTERS holds two registers of the hardware that sends to the LED drivers; the table does not list them."""
    boards = ROOT / "emulator-rs/data/boards"
    spans = json.loads((boards / "refused_spans.json").read_text())["spans"]
    text = (boards / "dell-up2718q/registers.json").read_text()
    have, rows = json.loads(text), []
    for key, row in json.loads(extra.read_text()).items():
        address = int(key, 0)
        for s in spans:
            lo, hi = (0xA0000000 + 2 * int(s[k], 0) for k in ("start", "end"))
            if lo - 1 <= address < hi:
                raise RecipeError(f"{extra.name}: {key} is inside a refused span")
        if key not in have:
            rows.append(f'  "{key}": {json.dumps(row, separators=(",", ":"))}')
    path = out / "registers.json"
    # one row a line, as the table is written
    path.write_text(text if not rows else text.rstrip().removesuffix("}").rstrip() + ",\n" + ",\n".join(rows) + "\n}\n")
    return path
