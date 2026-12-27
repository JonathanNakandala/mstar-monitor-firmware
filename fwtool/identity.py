"""The monitor check: do the image, the policy, the chip and the list of allowed monitors agree?

Pure and offline. Nothing here talks to a chip; `Flasher` calls `Registry.check_images` before any chip command and
`Registry.check_chip` with the identity the chip answered. Every refusal starts with "monitor check".

`WRITABLE` below names the monitors that may be written at all. Everything else is data: the family profiles (`mstarfw/src/mstarfw/data/profiles/<id>.json`, schema `mstarfw.family/1`) and the
layout policies they name are read by path, like `layout.py` does. A family with no profile, no layout policy, no measured chip
identity, or `levels_allowed` of only L0 has no write path; that is the default for every family nobody has measured.
Residual: two families with the same descriptor and table offsets and no signature are not told apart by shape alone; the
build base hash and the chip identity (checked elsewhere in the flasher) carry that, and a profile that gains a discriminator
makes this gate use it.
"""

import json
import struct
from dataclasses import dataclass, field
from pathlib import Path

from .flash import SILENT_IDS, id_problem

DATA = Path(__file__).resolve().parents[1] / "mstarfw" / "src" / "mstarfw" / "data"
PROFILES_DIR = DATA / "profiles"
POLICY_DIR = DATA / "layout_policy"
PROFILE_SCHEMA = "mstarfw.family/1"
LEVELS = ("L0", "L1", "L2", "L3", "L4", "L5")
TABLE_MAGIC = bytes.fromhex("54454c0958336900")
TABLE_OFFSET_IN_PREFIX = 0x2000  # the partition table sits this far above the descriptor's prefix
TABLE_SCAN = 0x100000
# The monitors that may be written: the only place that says yes. A profile or layout policy, whoever wrote it, can only take
# away from this. mstarfw/src/mstarfw/image/flashplan.py has the same line for its plans.
WRITABLE = ("dell-up2718q",)
READ_ONLY_NOTE = "this project never writes this monitor; reading and emulation are unaffected"


class IdentityRefused(Exception):
    """The gate said no. The message starts with the gate name; nothing was sent to the chip."""


class OtherMonitor(IdentityRefused):
    """This is, or looks like, a monitor that nobody has set up for writing."""


class SignedMonitor(IdentityRefused):
    """This monitor checks a signature when it starts: no write path at all."""


def _hexint(value: str | None) -> int | None:
    return None if value is None else int(value, 16)


@dataclass(frozen=True)
class Shape:
    """What an image shows about its family, without any key or signature bytes."""

    size: int
    descriptor_at: int | None
    table_at: int | None
    signature_family: str | None
    notes: tuple[str, ...] = field(default_factory=tuple)


def shape_of(image: bytes, descriptor_candidates: tuple[int, ...]) -> Shape:
    """Table offset by its magic, descriptor offset by `word0 == prefix` at a candidate offset, signature family by shape."""
    table_at = image.find(TABLE_MAGIC, 0, TABLE_SCAN)
    table_at = None if table_at < 0 else table_at
    descriptor_at = None
    if table_at is not None and table_at >= TABLE_OFFSET_IN_PREFIX:
        prefix = table_at - TABLE_OFFSET_IN_PREFIX
        for at in descriptor_candidates:
            if at + 4 <= len(image) and struct.unpack_from("<I", image, at)[0] == prefix:
                descriptor_at = at
                break
    trailer_at = None
    if table_at is not None and table_at + 14 <= len(image):
        (count,) = struct.unpack_from(">H", image, table_at + 12)
        ends = [a + n for _id, a, n, _f in (struct.unpack_from(">HIIB", image, table_at + 14 + 11 * i)
                for i in range(min(count, 256)) if table_at + 14 + 11 * (i + 1) <= len(image))]
        trailer_at = max(ends) if ends else None
    from mstarfw.image import sigfamily  # lazy: shape tests only, never a key or signature byte is kept

    sig = sigfamily.detect(image, trailer_at)
    return Shape(len(image), descriptor_at, table_at, sig.family if sig else None)


class Registry:
    """The family profiles and layout policies under two directories (defaults: the committed data)."""

    def __init__(self, profiles_dir: Path = PROFILES_DIR, policy_dir: Path = POLICY_DIR) -> None:
        self.profiles_dir, self.policy_dir = Path(profiles_dir), Path(policy_dir)
        self.profiles: dict[str, dict] = {}
        for f in sorted(self.profiles_dir.glob("*.json")):
            d = json.loads(f.read_text(encoding="utf-8"))
            if d.get("schema") != PROFILE_SCHEMA:
                raise ValueError(f"{f}: unknown family profile schema {d.get('schema')!r}")
            self.profiles[d["id"]] = d

    def policy(self, family: str) -> dict | None:
        name = self.profiles[family]["layout_policy"]
        return None if name is None else json.loads((self.policy_dir / name).read_text(encoding="utf-8"))

    def descriptor_candidates(self) -> tuple[int, ...]:
        found = {_hexint(p["detect"]["descriptor_at"]) for p in self.profiles.values()}
        return tuple(sorted(x for x in found if x is not None))

    def matching(self, shape: Shape) -> list[str]:
        """Profiles whose detect block fits the shape. A profile with nothing measured (all null) never matches."""
        out = []
        for pid, p in self.profiles.items():
            d = p["detect"]
            want_desc, want_table = _hexint(d["descriptor_at"]), _hexint(d["table_at"])
            if want_desc is None and want_table is None and d["signature_family"] is None:
                continue
            if want_desc is not None and shape.descriptor_at != want_desc:
                continue
            if want_table is not None and shape.table_at != want_table:
                continue
            if shape.signature_family not in (None, d["signature_family"]):
                continue
            out.append(pid)
        return out

    def signature_owners(self, signature_family: str | None) -> list[str]:
        return [i for i, p in self.profiles.items() if signature_family and p["signature"]["family"] == signature_family]

    # -- the gate ---------------------------------------------------------------------------

    def effective_levels(self, family: str) -> list[str]:
        """The levels both the profile and its layout policy allow."""
        profile = self.profiles[family]
        policy = self.policy(family)
        levels = [lv for lv in LEVELS if lv in profile["levels_allowed"]]
        return levels if policy is None else [lv for lv in levels if lv in policy["levels_allowed"]]

    def check_family(self, family: str) -> dict:
        """Allowlist, levels and chip identity of the family asked for; returns its profile."""
        if family not in self.profiles:
            raise OtherMonitor(f"monitor check: family {family!r} is not in the allowlist "
                               f"(known: {', '.join(sorted(self.profiles))}); unknown family means levels_allowed L0")
        profile = self.profiles[family]
        if profile["signature"]["policy"] == "read-only":
            raise SignedMonitor(f"monitor check: {family} is read-only ({READ_ONLY_NOTE})")
        if family not in WRITABLE:
            raise OtherMonitor(f"monitor check: {family} is not in WRITABLE in fwtool/identity.py (only {', '.join(WRITABLE)}); "
                               f"its profile has levels_allowed {profile['levels_allowed']} ({READ_ONLY_NOTE})")
        if not [lv for lv in profile["levels_allowed"] if lv != "L0"]:
            raise OtherMonitor(f"monitor check: {family} has levels_allowed {profile['levels_allowed']} ({READ_ONLY_NOTE})")
        policy = self.policy(family)
        if policy is None:
            raise OtherMonitor(f"monitor check: {family} has no layout policy, so no sector can be classified")
        if policy["family"] != family:
            raise OtherMonitor(f"monitor check: the layout policy names family {policy['family']!r}, not {family!r}")
        if not [lv for lv in self.effective_levels(family) if lv != "L0"]:
            raise OtherMonitor(f"monitor check: the layout policy of {family} allows only {policy['levels_allowed']} ({READ_ONLY_NOTE})")
        chip = profile["chip"]
        if policy["chip"] is None or not chip["jedec"] or not chip["flash_bytes"]:
            raise OtherMonitor(f"monitor check: the chip of {family} was never measured (chip: null in the "
                               f"{'layout policy' if policy['chip'] is None else 'family profile'}); read the chip first "
                               "(JEDEC id, size and status register, no write) and record it before any write")
        if policy["chip"]["jedec"] != chip["jedec"] or int(policy["chip"]["size"]) != int(chip["flash_bytes"]):
            raise IdentityRefused(f"monitor check: the profile and the layout policy of {family} disagree on the chip identity")
        return profile

    def check_images(self, family: str, images: dict[str, bytes]) -> None:
        """Every image must look like `family` and like nothing that excludes it. Raises IdentityRefused naming the image."""
        profile = self.check_family(family)
        for name, image in images.items():
            shape = shape_of(image, self.descriptor_candidates())
            if shape.signature_family not in (None, profile["signature"]["family"]):
                owners = self.signature_owners(shape.signature_family)
                signed = any(self.profiles[o]["signature"]["policy"] == "read-only" for o in owners)
                kind = SignedMonitor if signed else OtherMonitor
                raise kind(f"monitor check: the {name} image carries a {shape.signature_family} signature shape "
                           f"({'family ' + ', '.join(owners) if owners else 'no known family'}); the requested family "
                           f"{family} expects {profile['signature']['family'] or 'none'}")
            if shape.descriptor_at is None or shape.table_at is None:
                raise OtherMonitor(f"monitor check: the {name} image shows no known descriptor or partition table "
                                   "(unknown family: no write path)")
            matches = self.matching(shape)
            if family not in matches:
                found = ", ".join(matches) if matches else "no known family"
                raise OtherMonitor(f"monitor check: the {name} image looks like {found} (descriptor {shape.descriptor_at:#x}, "
                                   f"table {shape.table_at:#x}), not like {family}")
            if shape.size != int(profile["chip"]["flash_bytes"]):
                raise OtherMonitor(f"monitor check: the {name} image is {shape.size} bytes, the chip of {family} is "
                                   f"{profile['chip']['flash_bytes']}")

    def check_chip(self, family: str, jedec: bytes, status: int) -> None:
        """The identity the chip answered against the profile's: JEDEC id, the size its capacity byte names, status register."""
        profile = self.check_family(family)
        want = profile["chip"]
        if jedec in SILENT_IDS:
            raise IdentityRefused(f"monitor check: {id_problem(jedec)}")
        if jedec.hex() != want["jedec"]:
            raise OtherMonitor(f"monitor check: unexpected flash id {jedec.hex()}, {family} expects {want['jedec']}")
        if len(jedec) == 3 and 1 << jedec[2] != int(want["flash_bytes"]):
            raise OtherMonitor(f"monitor check: the flash id {jedec.hex()} names a {1 << jedec[2]} byte chip, "
                               f"{family} expects {want['flash_bytes']}")
        if status:
            raise IdentityRefused(f"monitor check: flash status register is {status:#04x}, expected 0x00")

    def check_engine(self, family: str, loaded_policy: dict) -> None:
        """fwtool's layout module is loaded from one policy; it must be the family's, or its constants are another family's."""
        policy = self.policy(family)
        keys = ("family", "descriptor_at", "table_at", "write_floor", "refuse", "locked-span", "commit-last", "open")
        if policy is not None and any(policy.get(k) != loaded_policy.get(k) for k in keys):
            raise IdentityRefused(f"monitor check: this fwtool loaded the layout policy of {loaded_policy.get('family')!r}, "
                                  f"not that of {family!r}; its sector rules would be another family's")
