"""Flash plan: which 4 KB flash sectors differ between two images, what they touch, how long a write would take.

Prints a plan only. Writes nothing and talks to nothing; it is arithmetic on two byte strings.

Route rules come from the project's flasher (fwtool: layout.py, flasher.py):
  * fwtool never writes below 0x30000, partition 0109 [0x15e478, 0x17e480), nor the trailer area
    [0x2c2258, 0x2d0000) over ISP. Those need an external SPI programmer [C].
  * Sectors overlapping the boot-checked range [prefix, desc end) need `--boot-critical`; do
    not write them unless a second recovery route is proven [C].
Timing: 29 KB/s read, 9.4 min per full chip pass [C measured]; one USB report 1-2 ms [I];
full page program 25 reports, about 50 ms [I]; byte-per-command program 21 reports, 20-45 ms [I]; 4 KB erase 30 ms
typical [C datasheet]; the flasher reads the chip twice (about 19 min) [C] or three times.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib import resources

from mstarfw.image import calstore
from mstarfw.image.layout import SECTOR, Layout, scan

PAGE = 256
SAFE_FROM = 0x940000  # byte-per-command writes from here [C layout.py]
MODULE_AREA = 0x374000  # also byte-per-command [C]


# Family profiles (data/profiles/<id>.json, schema mstarfw.family/1). One file per product line:
# the layout policy, field table, signature policy, chip identity and the levels that are allowed. The one constant
# about families is WRITABLE; a profile without a layout policy, or limited to level L0, cannot be written over USB.
PROFILE_SCHEMA = "mstarfw.family/1"
PROFILE_KEYS = ("schema", "id", "name", "soc", "evidence", "detect", "layout_policy", "field_table", "trust_map", "signature", "chip",
                "transport", "image_kind", "second_slot", "levels_allowed", "levels_note")
# The monitors a USB write may be planned for at all. A profile can only take away from this. The same line as in fwtool's identity.py.
WRITABLE = ("dell-up2718q",)
LEVELS = ("L0", "L1", "L2", "L3", "L4", "L5")


def profiles() -> dict[str, dict]:
    """Every family profile, by id (file order is alphabetical)."""
    out: dict[str, dict] = {}
    for f in sorted(resources.files("mstarfw").joinpath("data/profiles").iterdir(), key=lambda x: x.name):
        if f.name.endswith(".json"):
            d = json.loads(f.read_text(encoding="utf-8"))
            if d.get("schema") != PROFILE_SCHEMA:
                raise ValueError(f"{f.name}: unknown family profile schema {d.get('schema')!r}")
            out[d["id"]] = d
    return out


def load_profile(family: str) -> dict:
    p = profiles()
    if family not in p:
        raise KeyError(f"no family profile {family!r} (known: {', '.join(p)})")
    return p[family]


def write_capable(prof: dict) -> bool:
    """A profile admits a USB write plan only for a monitor in WRITABLE, with a layout policy, a chip identity and a level above L0."""
    return bool(prof["id"] in WRITABLE and prof["layout_policy"] and prof["chip"]["jedec"] and prof["chip"]["flash_bytes"] and prof["levels_allowed"] != ["L0"]
                and prof["signature"]["policy"] != "read-only")


def _families() -> dict[str, dict]:
    return {i: {"policy": p["layout_policy"], "jedec": p["chip"]["jedec"], "flash_bytes": p["chip"]["flash_bytes"], "signature_family": p["signature"]["family"]}
            for i, p in profiles().items() if write_capable(p)}


# The families a USB write may ever be planned for, derived from the profiles. A family not listed here has no policy, and every
# preflight gate refuses it (preflight --target usb).
FAMILIES: dict[str, dict] = _families()


POLICY_SCHEMAS = ("mstarfw.layout-policy/1", "mstarfw.layout-policy/2")
# What a v1 file did not say (the first version's fixed values). Same table as fwtool/layout.py:
# the two loaders cannot share code (fwtool never imports mstarfw), fwtool/tests/test_layout_policy.py compares what they return.
V1_DEFAULTS = {"descriptor_at": "0x10000", "table_at": "0x32080", "write_floor": "0x30000", "chip": None,
               "image_kind": None, "levels_allowed": ["L0"]}


def load_policy(family: str = "dell-up2718q") -> dict:
    """The write policy shared with fwtool (data/layout_policy/<family>.json, schema mstarfw.layout-policy/2; v1 loads with defaults)."""
    name = FAMILIES[family]["policy"]
    return parse_policy(json.loads(resources.files("mstarfw").joinpath(f"data/layout_policy/{name}").read_text(encoding="utf-8")), name)


def parse_policy(p: dict, name: str = "policy") -> dict:
    if p.get("schema") not in POLICY_SCHEMAS:
        raise ValueError(f"unknown layout policy schema {p.get('schema')!r}")
    if p["schema"].endswith("/1"):
        p = {**V1_DEFAULTS, "family": name.removesuffix(".json"), **p}
    for key in ("family", "descriptor_at", "table_at", "write_floor", "chip", "image_kind", "levels_allowed"):
        if key not in p:
            raise ValueError(f"{name}: layout policy v2 lacks {key!r}")
    if p["chip"] is not None and not {"jedec", "size"} <= p["chip"].keys():
        raise ValueError(f"{name}: chip must be null or have jedec and size")
    for r in p["locked-span"]:
        if not isinstance(r.get("relocated_by", ""), str):
            raise ValueError(f"{name}: relocated_by must be a string naming how the span moves")
    floor = int(p["write_floor"], 16)
    if not any(int(r["start"], 16) <= 0 and floor <= int(r["end"], 16) for r in p["refuse"]):
        raise ValueError(f"{name}: no refuse range covers [0, write_floor)")
    _scratch_of(p, name)
    _page_scratch_of(p, name)
    _copies_of(p, name)
    _calibrations_of(p, name)
    return p


def _scratch_of(p: dict, name: str = "policy", key: str = "scratch") -> tuple[int, int, str] | None:
    """The optional scratch sector of a policy: (start, end, label), or None. It must be exactly one aligned sector that no
    range of any class touches, with a recorded reason: it can never open a sector that a range already judges."""
    s = p.get(key)
    if s is None:
        return None
    if not isinstance(s, dict) or not {"start", "end", "label", "reason"} <= s.keys() or not str(s["reason"]).strip():
        raise ValueError(f"{name}: {key} must have start, end, label and a reason")
    lo, hi, n = int(s["start"], 16), int(s["end"], 16), int(p["sector"])
    if lo % n or hi != lo + n:
        raise ValueError(f"{name}: {key} must be exactly one aligned {n}-byte sector")
    if p["chip"] is not None and hi > int(p["chip"]["size"]):
        raise ValueError(f"{name}: {key} lies outside the chip")
    if any(lo < int(r["end"], 16) and hi > int(r["start"], 16) for k in ("refuse", "locked-span", "commit-last", "open") for r in p[k]):
        raise ValueError(f"{name}: {key} overlaps a range of the policy")
    return lo, hi, s["label"]


def _page_scratch_of(p: dict, name: str = "policy") -> tuple[int, int, str] | None:
    """The optional page-write practice sector: as the scratch sector, and also from SAFE_FROM up (where fwtool sends whole pages only
    with --fast-pages), a sector that is neither the scratch sector nor inside a code copy."""
    s = _scratch_of(p, name, "page-scratch")
    if s is None:
        return None
    others = [x for x in (_scratch_of(p, name), *_copies_of(p, name), *_calibrations_of(p, name)) if x is not None]
    if s[0] < SAFE_FROM or any(s[0] < hi and s[1] > lo for lo, hi, _ in others):
        raise ValueError(f"{name}: page-scratch must lie from {SAFE_FROM:#x} up, outside the scratch sector and the code copies")
    return s


def _copies_of(p: dict, name: str = "policy", key: str = "code-copies") -> tuple[tuple[int, int, str], ...]:
    """The optional code-copy blocks of a policy: (start, end, label) each. Whole aligned 64 KB blocks that no range of any
    class touches, each with a recorded reason: none can open a sector that a range already judges."""
    out = []
    for c in p.get(key, []):
        if not isinstance(c, dict) or not {"start", "end", "label", "reason"} <= c.keys() or not str(c["reason"]).strip():
            raise ValueError(f"{name}: a code copy must have start, end, label and a reason")
        lo, hi = int(c["start"], 16), int(c["end"], 16)
        if lo % 0x10000 or hi != lo + 0x10000 or (p["chip"] is not None and hi > int(p["chip"]["size"])):
            raise ValueError(f"{name}: a code copy is one aligned 64 KB block inside the chip")
        if any(lo < int(r["end"], 16) and hi > int(r["start"], 16) for k in ("refuse", "locked-span", "commit-last", "open") for r in p[k]):
            raise ValueError(f"{name}: a code copy overlaps a range of the policy")
        out.append((lo, hi, c["label"]))
    return tuple(out)


def _calibrations_of(p: dict, name: str = "policy") -> tuple[tuple[int, int, str], ...]:
    """The optional calibration copies of a policy: blocks as the code copies are, and none of them a code copy or the scratch sector."""
    found = _copies_of(p, name, "calibration-copies")
    others = [*_copies_of(p, name), *(x for x in (_scratch_of(p, name),) if x is not None)]
    if any(lo < b and hi > a for lo, hi, _ in found for a, b, _ in others) or len({lo for lo, _, _ in found}) != len(found):
        raise ValueError(f"{name}: a calibration copy overlaps a code copy, the scratch sector or the other one")
    return found


def write_floor(family: str = "dell-up2718q") -> int:
    return int(load_policy(family)["write_floor"], 16)


def descriptor_at(family: str = "dell-up2718q") -> int:
    return int(load_policy(family)["descriptor_at"], 16)


def policy_sha256(family: str = "dell-up2718q") -> str:
    import hashlib

    return hashlib.sha256(resources.files("mstarfw").joinpath(f"data/layout_policy/{FAMILIES[family]['policy']}").read_bytes()).hexdigest()


def _refuse(label_part: str) -> tuple[int, int]:
    for r in load_policy()["refuse"]:
        if label_part in r["label"]:
            return int(r["start"], 16), int(r["end"], 16)
    raise ValueError(f"layout policy has no refuse range labelled {label_part!r}")


SECURE_R2 = _refuse("0109")
TRAILER_AREA = _refuse("trailer")  # d000, trailer CRC-32, ECDSA signature string and strings
READ_PASS_SECONDS = 564.0  # [C] measured
ERASE_S = 0.030  # [C datasheet typical]
PAGE_S = (0.025, 0.050)  # 25 reports x 1-2 ms [I]
BYTE_S = (0.020, 0.045)  # [I]

USB, PROGRAMMER, USB_BOOT = "usb", "programmer", "usb-boot-critical"


@dataclass
class SectorInfo:
    address: int
    below_floor: bool
    boot_checked: bool
    partition_table: bool
    trailer: bool
    secure_r2: bool
    descriptor: bool
    byte_mode: bool
    pages: int  # pages to program (contain a non-FF byte in the new image)
    nonff: int  # non-FF bytes in the new image's sector

    @property
    def route(self) -> str:
        if self.below_floor or self.secure_r2 or self.trailer:
            return PROGRAMMER
        if self.boot_checked:
            return USB_BOOT
        return USB

    def as_dict(self) -> dict:
        return {"address": self.address, "route": self.route, "below_0x30000": self.below_floor, "boot_checked": self.boot_checked,
                "partition_table": self.partition_table, "trailer": self.trailer, "secure_r2": self.secure_r2,
                "descriptor": self.descriptor, "byte_per_command": self.byte_mode, "pages": self.pages, "non_ff_bytes": self.nonff}


def _overlaps(addr: int, lo: int, hi: int) -> bool:
    return addr < hi and addr + SECTOR > lo


def _sector(data: bytes, a: int) -> bytes:
    s = data[a:a + SECTOR]
    return s + b"\xff" * (SECTOR - len(s))  # bytes past the end of a short image count as erased


def changed_sectors(old: bytes, new: bytes) -> list[int]:
    n = max(len(old), len(new))
    return [a for a in range(0, n, SECTOR) if _sector(old, a) != _sector(new, a)]


def no_plan(original: bytes) -> dict | None:
    """What `flash-plan` says about an original that is known to be of another monitor than the ones in FAMILIES; None when it can plan."""
    from mstarfw.image import emulator_only  # here: that module reads the profiles through this one

    family = emulator_only.family_of(original)
    if family is None or family in FAMILIES:
        return None
    name = profiles().get(family, {}).get("name") or family
    return {"family": family, "plan": None, "message": f"There is no flash plan for the {name}: mstarfw has no write policy for this monitor, and the sectors, "
            "routes and times it knows are those of the Dell UP2718Q. A changed file of this monitor is for the emulator only, never flash it."}


def plan(original: bytes, modified: bytes) -> dict:
    lay: Layout = scan(original)
    br = lay.boot_range
    table = (lay.table_at, lay.table_at + 14 + 11 * len(lay.entries) + 4) if lay.table_at is not None else (-1, -1)
    trailer = (lay.trailer_at, lay.trailer_at + 4) if lay.trailer_at is not None else (-1, -1)
    r2 = (-1, -1)  # only an image with a 0109 entry has a Secure R2 partition (KTC, Cooler Master, Dough and LG packages have none)
    for e in lay.entries:
        if e.ident == 0x109:
            r2 = (e.address, e.address + e.length)
    FLOOR, DESCRIPTOR_AT = write_floor(), descriptor_at()
    infos: list[SectorInfo] = []
    for a in changed_sectors(original, modified):
        new = _sector(modified, a)
        pages = sum(1 for p in range(0, SECTOR, PAGE) if new[p:p + PAGE] != b"\xff" * PAGE)
        infos.append(SectorInfo(
            a, a < FLOOR, bool(br) and _overlaps(a, br[0], br[1]), _overlaps(a, *table),
            _overlaps(a, *trailer) or _overlaps(a, *TRAILER_AREA), _overlaps(a, *r2), a <= DESCRIPTOR_AT < a + SECTOR,
            a >= SAFE_FROM or a == MODULE_AREA, pages, SECTOR - new.count(b"\xff")))
    runs: list[dict] = []
    for s in infos:
        if runs and runs[-1]["end"] == s.address:
            runs[-1]["end"] += SECTOR
            runs[-1]["sectors"] += 1
        else:
            runs.append({"start": s.address, "end": s.address + SECTOR, "sectors": 1})
    usb = [s for s in infos if s.route == USB]
    boot = [s for s in infos if s.route == USB_BOOT]
    prog = [s for s in infos if s.route == PROGRAMMER]

    def seconds(group: list[SectorInfo]) -> tuple[float, float]:
        lo = hi = 0.0
        for s in group:
            lo += ERASE_S
            hi += ERASE_S
            if s.byte_mode:
                lo += s.nonff * BYTE_S[0]
                hi += s.nonff * BYTE_S[1]
            else:
                lo += s.pages * PAGE_S[0]
                hi += s.pages * PAGE_S[1]
        return lo, hi

    wlo, whi = seconds(usb + boot)
    session = (2 * READ_PASS_SECONDS, 3 * READ_PASS_SECONDS) if usb or boot else (0.0, 0.0)
    return {
        "original_length": len(original), "modified_length": len(modified),
        "boot_checked_range": list(br) if br else None,
        "sectors": [s.as_dict() for s in infos],
        "runs": runs,
        "counts": {"sectors": len(infos), "runs": len(runs), "usb": len(usb), "usb_boot_critical": len(boot), "programmer": len(prog),
                   "erases": len(infos), "page_programs": sum(s.pages for s in infos if not s.byte_mode),
                   "byte_programs": sum(s.nonff for s in infos if s.byte_mode)},
        "touches": {"boot_checked": any(s.boot_checked for s in infos), "partition_table": any(s.partition_table for s in infos),
                    "trailer": any(s.trailer for s in infos), "secure_r2_0109": any(s.secure_r2 for s in infos),
                    "descriptor_sector_0x10000": any(s.descriptor for s in infos), "below_0x30000": any(s.below_floor for s in infos)},
        "estimate_seconds": {"write_only": [round(wlo, 1), round(whi, 1)],
                             "read_sessions_total": [round(session[0]), round(session[1])],
                             "total": [round(wlo + session[0]), round(whi + session[1])],
                             "basis": "erase 30 ms [C datasheet]; page 25-50 ms, byte 20-45 ms [I from 1-2 ms/report]; "
                                      "reads 564 s/pass x2-3 [C]; excludes retries; 4 KB erase 0x20 over the bridge [U]"},
    }


def _hms(s: float) -> str:
    m = s / 60
    return f"{s:.0f} s" if s < 90 else f"{m:.1f} min"


def render(p: dict) -> str:
    c, t, e = p["counts"], p["touches"], p["estimate_seconds"]
    out = []
    if not c["sectors"]:
        return "The images are identical in every 4 KB sector: nothing to flash."
    out.append(f"{c['sectors']} sectors differ in {c['runs']} runs; {c['erases']} erases, {c['page_programs']} page programs"
               + (f", {c['byte_programs']} single-byte programs" if c["byte_programs"] else ""))
    if p["original_length"] != p["modified_length"]:
        out.append(f"note: image lengths differ ({p['original_length']} vs {p['modified_length']}); the shorter is treated as 0xFF past its end")
    out.append("")
    out.append("runs (flash offsets):")
    for r in p["runs"]:
        flags = []
        for s in p["sectors"]:
            if r["start"] <= s["address"] < r["end"]:
                for k, lab in (("boot_checked", "boot-checked"), ("partition_table", "partition table"), ("trailer", "trailer"),
                               ("secure_r2", "0109 SECURE R2"), ("below_0x30000", "below 0x30000"), ("descriptor", "descriptor sector")):
                    if s[k] and lab not in flags:
                        flags.append(lab)
        out.append(f"  {r['start']:#08x}-{r['end'] - 1:#08x}  {r['sectors']:>4} sectors  {', '.join(flags) or 'plain data'}")
    out.append("")
    out.append("touches: " + ", ".join(f"{k}={'YES' if v else 'no'}" for k, v in t.items()))
    out.append("")
    out.append("route per sector group:")
    out.append(f"  USB HID bridge, ordinary:     {c['usb']} sectors (fwtool flash; sectors outside the boot-checked range)")
    out.append(f"  USB, boot-critical:           {c['usb_boot_critical']} sectors (fwtool needs --boot-critical; the recovery plan says do not "
               "write these unless a second recovery route is proven. The monitor is not to be opened, so NOT attempted)")
    out.append(f"  EXTERNAL SPI PROGRAMMER ONLY: {c['programmer']} sectors (below 0x30000, 0109, or the trailer area; fwtool refuses them)")
    if c["programmer"]:
        out.append("  -> the programmer-only sectors cannot be written over USB. Only the USB-eligible sectors could be written alone, "
                   "leaving the others as in the original (the result is then a different image from the one planned; check what "
                   "the skipped sectors held).")
    elif c["usb_boot_critical"]:
        out.append("  -> USB could write it only with --boot-critical; with the monitor unopened, treat as not attempted.")
    else:
        out.append("  -> the whole change set is in sectors the USB flasher accepts.")
    if t["trailer"]:
        out.append("  note: the trailer CRC-32 at 0x2c2260 lives in a sector fwtool refuses. The loader does not read it [C], the application "
                   "might [U]. mstarfw replace recomputes it, so every replaced partition produces a trailer-sector change")
    out.append("")
    out.append(f"time if all USB-writable sectors were written: write {_hms(e['write_only'][0])} to {_hms(e['write_only'][1])}, "
               f"plus chip read-back sessions {_hms(e['read_sessions_total'][0])} to {_hms(e['read_sessions_total'][1])}; "
               f"total {_hms(e['total'][0])} to {_hms(e['total'][1])}")
    out.append(f"basis: {e['basis']}")
    out.append("This is a plan only. Nothing was written and nothing was contacted.")
    return "\n".join(out)


# ---------------------------------------------------------------------------------------------------------------
# Write classes for the USB route (`preflight --target usb`). Pure functions of two images and the family policy.
# The classes mirror fwtool/layout.write_class (fwtool/tests/test_preflight_usb.py compares the two over the whole
# chip), except that preflight is stricter on purpose: a sector that no policy range names (everything from 0x400000,
# which fwtool fences with NO_NEW_DATA and the opcode blocks) is `refuse` here. fwtool must never import this module.
# ---------------------------------------------------------------------------------------------------------------

OPEN, REFUSE, LOCKED, COMMIT = "open", "refuse", "locked-span", "commit-last"
V_PARTITION, V_TRAILER, V_BOOT, V_PROGRAMMER, V_NONE = "partition-only", "partition+trailer-commit", "boot-critical", "programmer-only", "no-change"
REQUIRED_LEVEL = {V_PARTITION: "L1", V_TRAILER: "L2", V_BOOT: "L3", V_PROGRAMMER: "none: not writable over USB", V_NONE: "none"}
FULL_PAGE, SINGLE_BYTE = "full-page", "single-byte"
_RANGES = tuple(("refuse", "locked-span", "commit-last", "open"))
NO_RANGE = "in no range of the policy (free flash from 0x400000 is fenced by fwtool's NO_NEW_DATA and opcode blocks)"


@dataclass(frozen=True)
class PolicyView:
    family: str
    sector: int
    flash_bytes: int
    ranges: dict  # class -> tuple[(lo, hi, label)]
    scratch: tuple[int, int, str] | None = None  # the one scratch sector, accepted only alone in a plan (usb_plan)
    copies: tuple[tuple[int, int, str], ...] = ()  # code-copy blocks, accepted only when a plan stays inside one
    calibrations: tuple[tuple[int, int, str], ...] = ()  # calibration copies: only a whole calibration (or an erase), in one of them, alone
    page_scratch: tuple[int, int, str] | None = None  # the page-write practice sector, accepted only alone in a plan

    def superseded(self) -> tuple[tuple[int, int, str], ...]:
        """Refuse ranges that a locked-span range lies inside: with locked spans on, their bytes are carried and compared."""
        return tuple(r for r in self.ranges["refuse"] if any(r[0] <= lo and hi <= r[1] for lo, hi, _ in self.ranges["locked-span"]))


def policy_view(family: str) -> PolicyView:
    return view_of(load_policy(family), FAMILIES[family]["flash_bytes"], family)


def view_of(pol: dict, flash_bytes: int, family: str = "") -> PolicyView:
    rng = {k: tuple((int(r["start"], 16), int(r["end"], 16), r["label"]) for r in pol[k]) for k in _RANGES}
    return PolicyView(family or pol["family"], int(pol["sector"]), flash_bytes, rng, _scratch_of(pol), _copies_of(pol), _calibrations_of(pol),
                      _page_scratch_of(pol))


def _hit(a: int, size: int, lo: int, hi: int) -> bool:
    return a < hi and a + size > lo


def classify_sector(view: PolicyView, a: int, base: bytes, target: bytes, *, locked_span: bool) -> tuple[str, str | None]:
    """(class, reason) of the sector at `a`. `base` stands for the chip (preflight has no chip): locked spans are compared against it."""
    n = view.sector
    if a < 0 or a + n > view.flash_bytes:
        return REFUSE, "outside the chip"
    skip = view.superseded() if locked_span else ()
    for r in view.ranges["refuse"]:
        if r not in skip and _hit(a, n, r[0], r[1]):
            return REFUSE, r[2]
    named = [c for c in ("locked-span", "commit-last", "open") if any(_hit(a, n, lo, hi) for lo, hi, _ in view.ranges[c])]
    if not named:
        return REFUSE, NO_RANGE
    if not locked_span:
        return OPEN, None
    kind = OPEN
    for lo, hi, why in view.ranges["locked-span"]:
        if not _hit(a, n, lo, hi):
            continue
        kind = LOCKED
        x, y = max(a, lo), min(a + n, hi)
        if base[x:y] != target[x:y]:
            return REFUSE, f"the target changes {x:#x}-{y:#x}, a locked span ({why}): carried from the chip, never rewritten"
    if any(_hit(a, n, lo, hi) for lo, hi, _ in view.ranges["commit-last"]):
        return COMMIT, None
    return kind, None


def page_mode(a: int) -> str:
    """How fwtool programs the sector (isp.program_page, fast_pages off): one byte per command from SAFE_FROM and in the module sector, else a full page."""
    return SINGLE_BYTE if a >= SAFE_FROM or a == MODULE_AREA else FULL_PAGE


def landing_page(a: int) -> int:
    """Where a full-page program at `a` (frame 02 a2 a1 a0 d...) lands if its a2 byte is lost: page 0 of block a1 (fwtool layout.landing_page)."""
    return (a >> 8 & 0xFF) << 16


def _landing_kind(view: PolicyView, landing: int, locked_span: bool) -> str:
    """refuse-range: firmware, 0109 or trailer spans (a lost a2 would damage something no USB write can repair);
    free-flash: 0x400000 and up (unused); open: payload area inside the plan's reach."""
    protected = view.ranges["refuse"] if not locked_span else tuple(view.ranges["refuse"]) + tuple(view.ranges["locked-span"])
    if any(_hit(landing, PAGE, lo, hi) for lo, hi, _ in protected):
        return "refuse-range"
    return "free-flash" if landing >= 0x400000 else "open"


def usb_plan(base: bytes, target: bytes, view: PolicyView, *, locked_span: bool = True) -> dict:
    """The sector-level write plan for the USB route: class, reason, page mode and landing pages per changed sector, the write order and the verdict."""
    lay: Layout = scan(base)
    br = lay.boot_range
    parts = [(e.ident, e.address, e.address + e.length) for e in lay.entries]
    n = view.sector
    secs: list[dict] = []
    lands: dict[str, int] = {"refuse-range": 0, "free-flash": 0, "open": 0}
    protected: list[dict] = []
    changed = changed_sectors(base, target)
    # The scratch sector is accepted only when it is the whole plan. With any other changed sector, and for
    # every other sector, the classifier's answer stands.
    scratch_only = view.scratch is not None and changed == [view.scratch[0]] and len(base) == len(target) == view.flash_bytes
    # A code copy likewise: only a plan that stays inside one of the two blocks.
    copy = next((c for c in view.copies if changed and all(c[0] <= a < c[1] for a in changed)
                 and len(base) == len(target) == view.flash_bytes), None)
    # The page-write practice sector likewise: only when it is the whole plan. fwtool sends it as whole pages
    # with --fast-pages, which its own dry run insists on for this sector.
    page_only = view.page_scratch is not None and changed == [view.page_scratch[0]] and len(base) == len(target) == view.flash_bytes
    # A calibration copy: only a plan that stays inside one of the two blocks, and only if the block then holds a whole calibration
    # and nothing else, or is erased (calstore.py).
    cal = next((c for c in view.calibrations if changed and all(c[0] <= a < c[1] for a in changed)
                and len(base) == len(target) == view.flash_bytes), None)
    not_cal = calstore.change_problem(target[cal[0]:cal[1]], [a - cal[0] for a in changed]) if cal else None
    for a in changed:
        kind, why = classify_sector(view, a, base, target, locked_span=locked_span)
        if (scratch_only or page_only or copy or cal) and (kind, why) == (REFUSE, NO_RANGE):
            kind, why = (OPEN, None) if not not_cal else (REFUSE, f"calibration copy: {not_cal}")
        new = _sector(target, a)
        pages = [p for p in range(0, n, PAGE) if new[p:p + PAGE] != b"\xff" * PAGE]
        mode = FULL_PAGE if page_only else page_mode(a)
        boot = bool(br) and _hit(a, n, br[0], br[1])
        touches = [f"partition {i:04x}" for i, lo, hi in parts if _hit(a, n, lo, hi)]
        if boot:
            touches.append("boot-checked range")
        if lay.descriptor_at is not None and _hit(a, n, lay.descriptor_at, lay.descriptor_at + 0x80):
            touches.append("descriptor")
        if lay.table_at is not None and _hit(a, n, lay.table_at, lay.table_at + 14 + 11 * len(lay.entries) + 4):
            touches.append("partition table")
        if lay.trailer_at is not None and _hit(a, n, lay.trailer_at, lay.trailer_at + 4):
            touches.append("trailer CRC-32")
        if scratch_only:
            touches.append(f"{view.scratch[2]}: unused flash, the only changed sector")
        if page_only:
            touches.append(f"{view.page_scratch[2]}: unused flash, the only changed sector")
        if copy:
            touches.append(copy[2])
        if cal:
            touches.append(cal[2])
        secs.append({"address": a, "class": kind, "reason": why, "boot_checked": boot, "page_mode": mode, "pages": len(pages), "touches": touches})
        if mode == FULL_PAGE and kind != REFUSE:
            for p in pages:
                lp = landing_page(a + p)
                k = _landing_kind(view, lp, locked_span)
                lands[k] += 1
                if k == "refuse-range" and len(protected) < 64:
                    protected.append({"program_page": a + p, "lost_a2_lands_at": lp})
    rank = {s["address"]: (2 if s["class"] == COMMIT else 1 if s["boot_checked"] else 0) for s in secs}
    order = [s["address"] for s in sorted(secs, key=lambda s: (rank[s["address"]], bool(cal) and s["address"] == cal[0], s["address"])) if s["class"] != REFUSE]
    if any(s["class"] == REFUSE for s in secs):
        verdict = V_PROGRAMMER
    elif any(s["boot_checked"] for s in secs):
        verdict = V_BOOT
    elif any(s["class"] in (COMMIT, LOCKED) for s in secs):
        verdict = V_TRAILER
    else:
        verdict = V_PARTITION if secs else V_NONE
    full = [s for s in secs if s["page_mode"] == FULL_PAGE and s["class"] != REFUSE]
    return {"sectors": secs, "write_order": order, "verdict": verdict, "locked_span": locked_span, "scratch_only": scratch_only,
            "page_scratch_only": page_only, "code_copy": copy[2] if copy else None,
            "calibration": cal[2] if cal and not not_cal else None,
            "page_mode": {"default": f"{FULL_PAGE}: one program command per page (up to 256 data bytes) below {SAFE_FROM:#x}, except the module sector {MODULE_AREA:#x}; "
                                     f"{SINGLE_BYTE} from {SAFE_FROM:#x}",
                          "full_page_sectors": len(full), "single_byte_sectors": sum(s["page_mode"] == SINGLE_BYTE for s in secs if s["class"] != REFUSE),
                          "fast_pages": ("REQUIRED: the page-write practice sector goes as one command per page only with fwtool's --fast-pages "
                                         "(flasher.fast_page_ok); without it, one byte per command") if page_only else
                          "off unless fwtool runs with --fast-pages; it then sends full pages only from 0x940000 and only where the images show it is safe"},
            "landing_page_rule": {"applies": lands["refuse-range"] > 0, "protected_landings": protected, "protected_landing_count": lands["refuse-range"],
                                  "landings_by_kind": lands,
                                  "statement": "a lost a2 byte in a full-page program programs page 0 of block a1. "
                                               "The rule applies when that page lies in a refuse or locked-span range; fwtool's default write path has no guard for it besides the link check "
                                               "(only fast_pages' zero-page rule has one)."}}


# ---------------------------------------------------------------------------------------------------------------
# Report options for `flash-plan`: the same plan dict as markdown. Pure functions of the plan; the CLI wiring is the
# command's (`--format text|json|md`).
# ---------------------------------------------------------------------------------------------------------------

def render_md(p: dict) -> str:
    c, t, e = p["counts"], p["touches"], p["estimate_seconds"]
    out = ["# Flash plan", ""]
    if not c["sectors"]:
        return "\n".join(out + ["The images are identical in every 4 KB sector: nothing to flash."])
    out.append(f"{c['sectors']} sectors differ in {c['runs']} runs; {c['erases']} erases, {c['page_programs']} page programs, {c['byte_programs']} single-byte programs.")
    if p["original_length"] != p["modified_length"]:
        out += ["", f"Note: image lengths differ ({p['original_length']} vs {p['modified_length']}); the shorter is treated as 0xFF past its end."]
    out += ["", "## Runs", "", "| start | end | sectors | touches |", "|---|---|---|---|"]
    labels = (("boot_checked", "boot-checked"), ("partition_table", "partition table"), ("trailer", "trailer"), ("secure_r2", "0109 Secure R2"),
              ("below_0x30000", "below 0x30000"), ("descriptor", "descriptor sector"))
    for r in p["runs"]:
        flags = []
        for s in p["sectors"]:
            if r["start"] <= s["address"] < r["end"]:
                flags += [lab for k, lab in labels if s[k] and lab not in flags]
        out.append(f"| {r['start']:#08x} | {r['end'] - 1:#08x} | {r['sectors']} | {', '.join(flags) or 'plain data'} |")
    out += ["", "## Route", "", "| route | sectors |", "|---|---|", f"| USB, ordinary | {c['usb']} |", f"| USB, boot-critical (not attempted) | {c['usb_boot_critical']} |",
            f"| external SPI programmer only | {c['programmer']} |", "", "## Touches", "", "| area | touched |", "|---|---|"]
    out += [f"| {k} | {'yes' if v else 'no'} |" for k, v in t.items()]
    lo, hi = e["total"]
    out += ["", f"Time (write plus chip read-back sessions): {_hms(lo)} to {_hms(hi)}. Basis: {e['basis']}.", "", "This is a plan only. Nothing was written and nothing was contacted."]
    return "\n".join(out)


def render_sheet(sh: dict) -> str:
    """The programmer sheet as markdown: offsets, lengths and 16-hex-character hashes only."""
    out = [f"# Programmer sheet: {sh['family']['name']}", "",
           f"Plan {sh['plan_id']}; schema {sh['schema']}. Base sha256 `{sh['inputs']['base']['sha256']}`, target sha256 `{sh['inputs']['target']['sha256']}`.",
           f"Chip expected: JEDEC {sh['chip']['jedec']}, {sh['chip']['flash_bytes']} bytes (check it on the programmer before anything else).", "",
           f"Result: **{sh['verdict']}**. " + sh["statement"], "", "## Before you write", ""]
    out += [f"{i}. {s}" for i, s in enumerate(sh["before"], 1)]
    out += ["", "## Refuse ranges (never written; read back equal to the base)", "", "| start | end | what | base fingerprint |", "|---|---|---|---|"]
    out += [f"| {r['start']:#08x} | {r['end']:#08x} | {r['label']} | {r['sha256_16'] or 'not printed'} |" for r in sh["refuse_ranges"]]
    out += ["", "## Sectors to write, in this order", ""]
    if sh["steps"]:
        out += ["| # | sector | end | class | role | old sha | new sha | touches |", "|---|---|---|---|---|---|---|---|"]
        out += [f"| {s['order']} | {s['address']:#08x} | {s['end']:#08x} | {s['class']} | {s['role']} | {s['old_sha256_16'] or 'not printed'} | "
                f"{s['new_sha256_16'] or 'not printed'} | {', '.join(s['touches'])} |" for s in sh["steps"]]
        out += ["", "For each row: erase the 4 KB sector, program it from the target image, read it back and compare its SHA-256 (first 16 hex characters) with the new sha. "
                "A mismatch stops the session; do not continue to the next row."]
    else:
        out.append("No sector to write.")
    if sh["carry"]:
        out += ["", "## Changed sectors that must NOT be written", "", "| sector | why |", "|---|---|"]
        out += [f"| {s['address']:#08x} | {s['reason']} |" for s in sh["carry"]]
    out += ["", "## After you write", ""] + [f"{i}. {s}" for i, s in enumerate(sh["after"], 1)]
    out += ["", sh["signature"]["statement"], "", "No key bytes and no Secure R2 contents are in this sheet; hashes are fingerprints only. Nothing was written and nothing was contacted."]
    return "\n".join(out)
