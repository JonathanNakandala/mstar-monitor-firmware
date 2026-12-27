"""A backup of the whole flash chip: two complete reads that must be equal, checked before they count.

One folder per backup, `flash/<UTC time>/` in the monitor's private folder:

    read-1.bin, read-2.bin    16 MiB each. Named *.partial until every check has passed
    manifest.json             what it is a backup of, the hashes, and `complete`

A file is made once and never written over. Files only: the callers bring the reading (backup.py over USB, hdmi/dump.py
over HDMI). The files hold the monitor's keys and serial number, so nothing here prints a byte or a hash of them.
Standard library, and what recovery over HDMI needs anyway.
"""

import hashlib
import json
import os
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from . import holes, identity, layout, loader_emu, private
from .firmware import ImageError

SCHEMA = "monitor-flash-backup/1"
TOOL = "mstar-monitor-firmware fwtool 1"
MANIFEST = "manifest.json"
READS = ("read-1.bin", "read-2.bin")
SIZE = layout.FLASH_SIZE
FAMILY = "dell-up2718q"
MODEL = "Dell UP2718Q"
FIRMWARE = "M2T102"  # the one version the write path knows
_VERSION = re.compile(rb"M2T\d{3}")
KEYS = {"schema", "tool", "label", "model", "firmware", "chip_id", "route", "taken", "size", "files", "complete", "problems"}


class BackupFailed(Exception):
    """No complete backup was made, or this folder does not hold one."""


Read = Callable[[int, int], bytes]


def firmware_version(app: bytes) -> str | None:
    """The one version name in the decompressed application, else None."""
    found = set(_VERSION.findall(app))
    return found.pop().decode() if len(found) == 1 else None


def image_problems(image: bytes) -> tuple[list[str], str | None]:
    """(why this is not a sound image of a UP2718Q chip, its firmware version). Uses no per-unit data."""
    if len(image) != SIZE:
        return [f"it holds {len(image)} bytes, not {SIZE}"], None
    if reason := holes.image_refusal({"read": image}):
        return [reason], None
    out, version = [], None
    try:
        identity.Registry().check_images(FAMILY, {"read": image})
    except identity.IdentityRefused as e:
        return [str(e)], None
    try:
        version = firmware_version(loader_emu.boot(image).app)
        loader_emu.check_resources(image)
    except (loader_emu.WouldNotBoot, ImageError, ValueError, IndexError, OverflowError) as e:
        out.append(f"the start-up check would not accept it: {e}")
    if version is None and not out:
        out.append("no single firmware version is found in it")
    return out, version


def start_problem(image: bytes) -> str | None:
    """Why the boot loader would not start this image, or None."""
    try:
        loader_emu.boot(image)
    except (loader_emu.WouldNotBoot, ImageError, ValueError, IndexError, OverflowError) as e:
        return str(e) or type(e).__name__
    return None


def _sync(folder: Path) -> None:
    if os.name == "posix":
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _pass(read: Read, path: Path, chunk: int, title: str, say, clock) -> None:
    began = clock()
    with private.open_new(path) as out:
        for at in range(0, SIZE, chunk):
            data = read(at, min(chunk, SIZE - at))
            if len(data) != min(chunk, SIZE - at):
                raise BackupFailed(f"a read at {at:#x} came back short")
            out.write(data)
            done = at + len(data)
            if done % (SIZE // 16) == 0:
                left = (clock() - began) * (SIZE - done) / done / 60
                say(f"{title}: {done * 100 // SIZE} %, about {left:.0f} min left")
        out.flush()
        os.fsync(out.fileno())


def _new_folder(parent: Path) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    for n in range(100):
        folder = parent / (stamp if not n else f"{stamp}-{n}")
        if not folder.exists():
            return private.make(folder)
    raise BackupFailed(f"no free name in {parent}")


def take(folder: private.Folder, read: Read, *, route: str, chunk: int, chip_id: str, say=print,
         clock=time.monotonic, on_read: Callable[[bytes], None] = lambda image: None) -> Path:
    """Read the chip twice into a new folder and check it. Raises BackupFailed; what was read then stays as *.partial.
    `on_read` gets the image once both reads agree, before it is judged: the caller must not restart a monitor whose
    flash would not start it."""
    if private.free_bytes(folder.root) < 3 * SIZE:
        raise BackupFailed(f"less than {3 * SIZE >> 20} MB free on the disk of {folder.root}")
    out = _new_folder(folder.create("flash"))
    doc = {"schema": SCHEMA, "tool": TOOL, "label": folder.label, "model": None, "firmware": None, "chip_id": chip_id,
           "route": route, "taken": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "size": SIZE, "files": {},
           "complete": False, "problems": []}
    partial = [out / f"{name}.partial" for name in READS]
    try:
        for n, path in enumerate(partial, 1):
            _pass(read, path, chunk, f"Read {n} of 2", say, clock)
        first, second = (p.read_bytes() for p in partial)  # from the disk, not from memory
        if first != second:
            doc["problems"].append("the two reads differ")
        else:
            on_read(first)
        problems, doc["firmware"] = image_problems(first)
        doc["problems"] += problems
        if not doc["problems"]:
            doc["model"], doc["complete"] = MODEL, True
            digest = hashlib.sha256(first).hexdigest()
            for path, name in zip(partial, READS):
                if (out / name).exists():
                    raise BackupFailed(f"{out / name} exists already")
                path.rename(out / name)
                doc["files"][name] = digest
    except BaseException as e:
        doc["complete"], doc["files"] = False, {}
        doc["problems"].append(f"stopped: {type(e).__name__}")
        _save(out, doc)
        raise
    _save(out, doc)
    if not doc["complete"]:
        raise BackupFailed(f"this is NOT a usable backup: {'; '.join(doc['problems'])}. What was read is in {out}")
    return out


def _save(out: Path, doc: dict) -> None:
    private.write_new(out / MANIFEST, (json.dumps(doc, indent=2) + "\n").encode())
    _sync(out)


def manifest(folder: Path) -> dict:
    """The manifest, with its form checked and nothing else."""
    try:
        doc = json.loads((Path(folder) / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise BackupFailed(f"{folder} has no readable {MANIFEST}: it is no backup, or an unfinished one") from e
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA or set(doc) != KEYS:
        raise BackupFailed(f"{folder} is not a flash backup of this tool")
    return doc


def problems(folder: Path) -> list[str]:
    """Everything that is wrong with a backup; empty when it is complete and still what was read. Every byte is read."""
    doc = manifest(folder)
    if doc["complete"] is not True or doc["problems"] or set(doc["files"]) != set(READS):
        return ["it was never completed" + "".join(f"; {p}" for p in doc["problems"])]
    images = []
    for name in READS:
        try:
            images.append((Path(folder) / name).read_bytes())
        except OSError:
            return [f"{name} is missing or cannot be read"]
        if hashlib.sha256(images[-1]).hexdigest() != doc["files"][name]:
            return [f"{name} has changed since it was read"]
    if images[0] != images[1]:
        return ["the two reads differ"]
    found, version = image_problems(images[0])
    if not found and (version != doc["firmware"] or doc["model"] != MODEL or doc["size"] != SIZE):
        found.append("the manifest describes another image")
    return found


def load(folder: Path) -> tuple[bytes, dict]:
    """(image, manifest) of a backup that passes every check now. Raises BackupFailed."""
    if found := problems(folder):
        raise BackupFailed(f"{folder} is not a usable backup: {'; '.join(found)}")
    return (Path(folder) / READS[0]).read_bytes(), manifest(folder)


def compare(image: bytes, read: Read, chunk: int, say=print) -> list[int]:
    """The 4 KB sectors of the chip that differ from `image`. Reads only; a sector that differs is read again."""
    sectors = []
    for at in range(0, SIZE, chunk):
        if read(at, chunk) != image[at : at + chunk]:
            for s in range(at, at + chunk, layout.SECTOR):
                if read(s, layout.SECTOR) != image[s : s + layout.SECTOR]:
                    sectors.append(s)
        if (at + chunk) % (SIZE // 8) == 0:
            say(f"Compared {(at + chunk) * 100 // SIZE} %")
    return sectors


def info(folder: Path) -> list[str]:
    """What may be said about a backup without giving anything of the monitor away."""
    doc = manifest(folder)
    return [f"Flash backup of the monitor labelled {doc['label']!r}",
            f"  taken       {doc['taken']} over {str(doc['route']).upper()}, by {doc['tool']}",
            f"  model       {doc['model'] or 'not known'}, firmware {doc['firmware'] or 'not known'}",
            f"  flash chip  id {doc['chip_id']}, {doc['size']} bytes",
            f"  complete    {'yes' if doc['complete'] is True else 'NO: ' + '; '.join(doc['problems'])}"]


KEEP_PRIVATE = ("These files are private. They hold keys, the serial number and other data of this one monitor. Do not share "
                "them, not even in a bug report, and keep a second copy on another disk of yours.")
