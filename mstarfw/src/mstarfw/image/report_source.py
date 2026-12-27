"""The file a report is about, and what the existing readers say about it. Each answer is worked out once.

Nothing is parsed here: `triage`, `access`, `edidscan` and the others do that, with their rules about what stays closed.
"""

from __future__ import annotations

import json
import re
from functools import cached_property
from pathlib import Path
from typing import Any

from mstarfw.core import containers, envcheck
from mstarfw.core.errors import MstarfwError
from mstarfw.core.io import load, sha256
from mstarfw.formats import edid_full, tables
from mstarfw.image import access, boardcheck, boardfiles, codescan, edidscan, fald, guide, library, rules, triage
from mstarfw.image import identify as ident_mod
from mstarfw.image.model import FirmwareImage
from mstarfw.image.report_page import NotHere

UPDATE, DUMP, UNPROVEN = "update", "dump", "unproven"
SMALLER_THAN_A_CHIP = 8 << 20
WHY_NOT = {
    guide.NOT_FIRMWARE: "This file is not firmware.",
    "package": "This is a package. Copy the firmware out of it first, then make a report of that file.",
    "partial": "The image is damaged or cut short, so this cannot be read.",
    "resource": "This is one part taken out of an image, not a whole image.",
    "other-maker": "This is firmware for another maker's chip, which these tools do not read.",
    "old-mstar": "This is a program for an 8051 processor, which these tools do not take apart.",
}
WHY_NOT_ELSE = "No MStar image was recognised in this file."


def published_updates(repo: Path | None) -> frozenset[str]:
    """SHA-256 of the update images that the public catalogue in the firmware-library folder lists: records that ship with this
    project (`published`), not what a scan of your own files added."""
    path = None if repo is None else repo / library.LIB_DIR / library.CATALOG_NAME
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))["images"] if path is not None else []
        return frozenset(r["sha256"] for r in rows if r.get("published") is True and r.get("kind") == "update-package")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return frozenset()


def kind_of(data: bytes, updates: frozenset[str] = frozenset()) -> str:
    """Update file, or copy of a flash chip? A copy can hold what belongs to one monitor only, so "update" needs proof: both
    checksums are right, and nothing follows the checked bytes but filler or the known signature block of a Dell update; or the file is one of `updates`, the published ones,
    some of which have more bytes behind their checksum. The size comes first: a file as large as a chip is no update, listed or not."""
    if len(data) >= guide.FULL_FLASH:
        return DUMP
    if len(data) >= SMALLER_THAN_A_CHIP:
        return UNPROVEN
    if sha256(data) in updates:
        return UPDATE
    try:
        img = containers.parse_image(data)
    except (MstarfwError, ValueError, IndexError):
        return UNPROVEN
    if not all(img.checks.values()):
        return UNPROVEN
    rest = img.rest
    if library.parse_trailer(rest).get("signature_hex_len"):
        signature = re.search(rb"[0-9A-Fa-f]{64,}", rest)
        rest = rest[signature.end() :] if signature else rest
    return UPDATE if not rest.strip(b"\x00\xff") else UNPROVEN


class Source:
    def __init__(self, path: Path, repo: Path | None = None):
        self.path = path
        self.whole = load(path)
        self.repo = repo or envcheck.find_repo()

    @cached_property
    def triage(self) -> dict[str, Any]:
        return triage.triage(self.path, repo=self.repo)

    @property
    def case(self) -> str:
        return self.triage["guide"]["case"]

    @cached_property
    def data(self) -> bytes:
        """The bytes the other commands read from this path: the file, or the firmware in a ZIP."""
        try:
            return ident_mod.read_firmware(self.path)
        except (MstarfwError, OSError, ValueError, RuntimeError, NotImplementedError):
            return self.whole

    @cached_property
    def digest(self) -> str:
        return sha256(self.data)

    @cached_property
    def kind(self) -> str:
        return kind_of(self.data, published_updates(self.repo))

    def not_here(self) -> NotHere:
        return NotHere(WHY_NOT.get(self.case, WHY_NOT_ELSE))

    @cached_property
    def entry(self) -> dict[str, Any]:
        """What `triage` found out about this image."""
        found = next((im for im in self.triage["images"] if im["sha256"] == self.digest and im.get("format") == "mstar-image"), None)
        if found is None:
            raise self.not_here()
        return found

    @cached_property
    def parsed(self) -> containers.Image:
        """The image as `list` and `map` read it."""
        try:
            return access.view_parsed(containers.parse_image(self.data), self.data)
        except MstarfwError:
            raise self.not_here() from None

    @cached_property
    def image(self) -> FirmwareImage:
        """The image as `where` reads it."""
        try:
            return FirmwareImage.view_of(self.data)
        except MstarfwError:
            raise self.not_here() from None

    @cached_property
    def application(self) -> bytes:
        """The unpacked application, its closed areas set to zero."""
        self.parsed  # noqa: B018 - says why, when there is no image
        return tables.application_for_reading(self.data).clean

    @property
    def base(self) -> int:
        """The run-time address of the application's first byte."""
        return containers.app_base(self.parsed.desc)

    @cached_property
    def check(self) -> Any:
        self.entry  # noqa: B018
        return rules.run(self.data)[0]

    @cached_property
    def edids(self) -> tuple[edidscan.Plan, list[edidscan.Hit]]:
        """The regions that were scanned, and the blocks in them with a correct checksum."""
        if self.case in (guide.NOT_FIRMWARE, "package", "resource"):
            raise self.not_here()
        plan = edidscan.plan(self.data)
        return plan, [h for h in edidscan.hits(plan) if h.edid.checksum_ok]

    @property
    def example_edid(self) -> int | None:
        """The index of an EDID to try `edid dump` on: the first one without a complaint, else the first."""
        whole = [(n, h.blob) for n, h in enumerate(self.edids[1]) if h.complete]  # `edid list` counts the same blocks in the same order
        clean = (n for n, blob in whole if not any(level in ("warn", "fail") for level, _, _ in edid_full.consistency(edid_full.decode(blob))))
        return next(clean, whole[0][0] if whole else None)

    @cached_property
    def zones(self) -> list[fald.FaldConfig]:
        """The settings for backlight zones."""
        self.parsed  # noqa: B018
        return fald.find_configs(self.application, self.base)

    @cached_property
    def code(self) -> codescan.Code:
        self.parsed  # noqa: B018
        return codescan.read(self.path)[0]

    @property
    def boards(self) -> list[str]:
        return self.entry["boards"]

    def board_level(self, board: str) -> tuple[str, str]:
        """(how far the project got with it, what is missing for the next step), as `board status` says it."""
        assert self.repo is not None
        return boardcheck.level(boardfiles.load(self.repo.resolve()), board)
