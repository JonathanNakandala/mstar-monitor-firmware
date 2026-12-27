"""What is this file?"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import structlog

from mstarfw.core import containers
from mstarfw.codecs import resources
from mstarfw.core.errors import FormatError
from mstarfw.core.io import load, sha256
from mstarfw.image import loaderstamp, raw8051

log = structlog.get_logger()
LFS_PREFIX = b"version https://git-lfs.github.com/spec/v1"


@dataclass
class Identification:
    kind: str  # mstar-image | mst-bitmaps | mst-strings | tnof-font | zip | lfs-pointer | unknown
    size: int
    sha256: str
    details: dict = field(default_factory=dict)


def unwrap(data: bytes, member: str | None = None) -> tuple[bytes, str | None]:
    """The firmware bytes inside a ZIP (the largest .bin member, or `member`); other input unchanged."""
    if data[:4] == b"PK\x03\x04":
        import io

        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = [i for i in z.infolist() if not i.is_dir() and (member == i.filename or (member is None and i.filename.lower().endswith(".bin")))]
            if not infos:
                raise FormatError("no .bin member in the ZIP")
            info = max(infos, key=lambda i: i.file_size)
            if info.flag_bits & 1:
                raise FormatError(f"ZIP member {info.filename} is encrypted and was not read (`mstarfw triage` lists every member)")
            if info.file_size > 256 * 1024 * 1024:
                raise FormatError("ZIP member is too large")
            return z.read(info), info.filename
    return data, None


REALTEK_MARK = b"RTD2739"
FRESCO_MARK = b"Fresco Logic"
UNKNOWN_HINT = "`mstarfw check FILE` says why a damaged or cut-off image fails; `mstarfw triage FILE` opens packages that hold images"
PKG_HINT = "a macOS installer package: `mstarfw triage FILE` opens it and lists the images inside"


def fingerprint_foreign(data: bytes) -> dict | None:
    """Recognise the non-MStar Dough families by strings only. This names a family; it does not parse the format [C].

    Realtek RTD2739 (ES07E91/EF5/EFB/EFE): the chip string and `V1.0.x` plus the model id sit in clear text but the
    image is high entropy (about 5.6 bits per byte), so nothing else is readable. 8051 / Fresco Logic (ES07E2D/E2F):
    an 8051 code image in 64 KiB banks with the model id and `Fresco Logic Inc.` strings. The SoC of the 8051 family
    is not established [U].
    """
    models = list(dict.fromkeys(m.decode() for m in re.findall(rb"ES07E[0-9A-F]{2}", data)))
    mdl = "/".join(models) or None  # a package can carry two model ids (seen: ES07EFE v1.0.14 holds ES07E91 and ES07EFE)
    if REALTEK_MARK in data:
        chip = re.search(rb"RTD2739[ -~]{0,12}", data)
        ver = re.search(rb"V\d+\.\d+\.\d+", data[chip.start() : chip.start() + 0x100]) if chip else None
        return {"family": "realtek-rtd2739", "model": mdl, "version": ver.group().decode() if ver else None,
                "chip_string": chip.group().decode() if chip else None, "entropy_note": "high entropy; container not parsed",
                "parsed": False}
    if FRESCO_MARK in data:
        return {"family": "8051-fresco-logic", "model": mdl, "version": None,
                "note": "8051 code image with a Fresco Logic string; version only from the package name; container not parsed",
                "parsed": False}
    if raw8051.detect(data):
        return {"family": "raw-8051", "model": None, "version": None, "note": raw8051.NOTE + "; banked code, container not parsed", "parsed": False}
    return None


def classify_zip_members(names: list[str]) -> str | None:
    """Family of a ZIP that holds no .bin: a USB updater (an .exe) or a 7z-wrapped image; names only, nothing opened."""
    low = [n.lower() for n in names]
    if any(n.endswith(".bin.7z") or n.endswith(".7z") for n in low):
        return "7z-wrapped-image"
    if any(n.endswith(".exe") for n in low) and not any(n.endswith(".bin") for n in low):
        return "usb-updater"
    return None


def identify(source) -> Identification:
    data = load(source)
    ident = Identification("unknown", len(data), sha256(data))
    if data.startswith(LFS_PREFIX):
        ident.kind = "lfs-pointer"
        ident.details["note"] = "a Git LFS pointer, not firmware; run git lfs pull"
        return ident
    if data[:4] == b"PK\x03\x04":
        import io

        with zipfile.ZipFile(io.BytesIO(data)) as z:
            files = [i for i in z.infolist() if not i.is_dir()]
        names = [i.filename for i in files]
        locked = [i.filename for i in files if i.flag_bits & 1]
        readable = [i for i in files if i.filename.lower().endswith(".bin") and not i.flag_bits & 1]
        if locked:
            ident.details["encrypted_members"] = locked
            ident.details["note"] = "encrypted members were not read"
        if not readable:
            ident.kind = "zip"
            ident.details["members"] = names
            fam = classify_zip_members(names)
            why = "every .bin member is encrypted" if any(n.lower().endswith(".bin") for n in names) else "no .bin member"
            ident.details["inner"] = {"kind": "unknown", "size": 0, "sha256": None, "family": fam or "unknown",
                                      "note": f"{why}; member names only, nothing inside was opened", "parsed": False}
            return ident
        inner, member = unwrap(data, max(readable, key=lambda i: i.file_size).filename)
    else:
        inner, member = data, None
    if member is not None:
        ident.kind = "zip"
        ident.details["member"] = member
        sub = identify(inner)
        ident.details["inner"] = {"kind": sub.kind, "size": sub.size, "sha256": sub.sha256, **sub.details}
        return ident
    kind = resources.detect(data)
    if kind:
        ident.kind = kind
        return ident
    try:
        img = containers.parse_image(data)
    except FormatError as e:
        ident.details["not_mstar_image"] = str(e)
        fp = fingerprint_foreign(data)
        if fp:
            ident.details["fingerprint"] = fp
        ident.details["hint"] = (PKG_HINT if data[:4] == b"xar!" else UNKNOWN_HINT)
        return ident
    ident.kind = "mstar-image"
    ident.details.update(containers.describe(img))
    ident.details["package"] = "full-flash-dump" if len(img.rest) > 1024 and not img.whole_file_crc or len(data) >= 16 << 20 else "update-package"
    stamp = loaderstamp.find_loader_stamp(data, img.descriptor_at)
    if stamp is not None:
        ident.details["loader_stamp"] = stamp.as_dict()
    return ident


def read_firmware(path: str | Path, member: str | None = None) -> bytes:
    """Firmware bytes from a file or a ZIP; refuses an LFS pointer with a clear message."""
    data = load(path)
    if data.startswith(LFS_PREFIX):
        raise FormatError(f"{path} is a Git LFS pointer, not firmware")
    return unwrap(data, member)[0]
