"""Cross-firmware comparison: partitions, resource containers, shared application runs, image identity.

Offline and read only. Inputs are firmware files or ZIPs (the largest .bin member is used, or --member). Only MStar
images (the 54 45 4c 09 58 33 69 00 partition table) are opened; any other file is reported by size and sha256 and
is never parsed. Closed partitions (Secure R2 0109, 0817/0827 where they are not released, end marker d000) are reported by
presence and length only: their bytes are not compared, hashed or printed.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from mstarfw.image import access
from mstarfw.core import containers
from mstarfw.image import identify as ident_mod
from mstarfw.core.errors import MstarfwError
from mstarfw.core.io import sha256

APP = "application"


@dataclass
class Loaded:
    label: str
    path: str
    file_sha256: str
    size: int
    image: containers.Image | None  # None: not an MStar image (never parsed)
    note: str = ""


def _unique_labels(paths: list[Path], labels: list[str] | None) -> list[str]:
    if labels:
        if len(labels) != len(paths):
            raise MstarfwError("--label must be given once per file")
        return labels
    names = [p.stem for p in paths]
    return [n if names.count(n) == 1 else f"{n}#{i}" for i, n in enumerate(names)]


def load_inputs(paths: list[Path], labels: list[str] | None = None, member: str | None = None) -> list[Loaded]:
    out = []
    for p, lab in zip(paths, _unique_labels(paths, labels)):
        data = ident_mod.read_firmware(p, member)
        try:
            img, note = access.view_parsed(containers.parse_image(data), data), ""
        except MstarfwError as e:
            img, note = None, f"not an MStar image ({e}); fingerprint only, not parsed"
        out.append(Loaded(lab, str(p), sha256(data), len(data), img, note))
    return out


def _content(p: containers.Partition) -> bytes | None:
    if p.opaque_reason:
        return None
    return p.content if p.compressed else p.raw


def _parts_of(img: containers.Image) -> dict[str, bytes | None]:
    d: dict[str, bytes | None] = {APP: img.app_content}
    for ident, p in sorted(img.partitions.items()):
        d[f"{ident:04x}"] = _content(p)
    return d
