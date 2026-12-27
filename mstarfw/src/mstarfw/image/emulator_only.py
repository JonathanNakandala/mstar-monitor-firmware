"""The mark on a changed file of a monitor the project cannot write to: "for the emulator only, never flash".

The project knows how to write one monitor safely, the Dell UP2718Q (`flashplan.FAMILIES`: a write policy, the chip and its size). Changed
files of every other monitor can still be made, for example to look at a new menu text in the emulator. Every command that writes
such a file says what it is for: in its output, under `emulator_only` in its JSON, and in the manifests. The file itself is not marked.
"""

from __future__ import annotations

from typing import Any

from mstarfw import protected, protected_layout
from mstarfw.core import containers
from mstarfw.core.errors import MstarfwError
from mstarfw.core.io import sha256
from mstarfw.image import anatomy, flashplan, modelid
from mstarfw.image.access import closed_ids
from mstarfw.image.model import FirmwareImage
from mstarfw.report import Report

KEY = "emulator_only"


def family_of(data: bytes) -> str | None:
    """The monitor of a file: listed by its hash, or with the partition layout of a listed file (a changed copy)."""
    hit = protected.find_image(sha256(data))
    return hit[0].family if hit is not None else protected_layout.match(data)[0]


def note(source: bytes) -> str | None:
    """The mark for files made from `source`, or None when the project has a write policy for its monitor."""
    family = family_of(source)
    if family in flashplan.FAMILIES or modelid.is_up2718q(source):
        return None
    name = flashplan.profiles().get(family or "", {}).get("name") or family
    return f"for the emulator only, never flash: mstarfw has no write policy for {'the ' + name if name else 'this monitor'}, and nobody has tested a changed file on one"


def change_note(data: bytes) -> str | None:
    """What may be changed in a copy of `data` and what is refused, when the guard cannot place the protected areas of the file. None for a
    file whose areas are known. The answer about byte patches is the guard's own (`protected.check_change`)."""
    if protected.ranges_for_image(sha256(data))[2] == "image" or not protected.check_change(data, None, app_spans=[(0, 1)]).unplaced:
        return None
    refused = "Byte patches (`mstarfw patch`) are refused: nobody has recorded where the protected areas of this file are."
    if not menu_text_can_change(data):
        return f"Reading it is fine. {refused}"
    only = "" if note(data) is None else ", for the emulator only, never to flash"
    return f"Reading it is fine. Its menu text can be changed in a copy{only}. {refused}"


def menu_text_can_change(data: bytes) -> bool:
    """Whether `strings set` or `app-strings menu-import` has a text to work on: a text partition that is not closed, or language tables in
    the application whose letters are known."""
    try:
        img = FirmwareImage.parse(data).closed(closed_ids(data))
    except (MstarfwError, ValueError):
        return False
    if any(p.kind == "mst-strings" and not p.opaque and not p.read_only for p in img.parts):
        return True
    text = anatomy.app_text(img.app.content, containers.app_base(img.desc))
    return bool(text["language_tables"]) and text["letters_known"]


def mark(rep: Report, source: bytes, written: bytes) -> None:
    """Put the mark into the report of a command that made `written` from `source`. An unchanged copy gets none."""
    text = note(source) if written != source else None
    if text is not None:
        rep.add("info", "emulator-only", text, "[C]")
        rep.data[KEY] = text
        if (rep.result or "").endswith(" GO"):  # the file is consistent; that is no leave to write it
            rep.result += " (for the emulator only, never flash)"


def mark_dict(doc: dict[str, Any], source: bytes, written: bytes) -> dict[str, Any]:
    """`mark` for a command that prints a dictionary."""
    text = note(source) if written != source else None
    return doc if text is None else {**doc, KEY: text}


__all__ = ["KEY", "change_note", "family_of", "mark", "mark_dict", "note"]
