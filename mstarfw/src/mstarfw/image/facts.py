"""Identity facts of one firmware image: what it is, which SDK it was built from, which product it carries.

Everything here is read from printable strings and the container; each field says where it came from. Dell, Dough,
LG, KTC and Cooler Master all give different subsets (the Dell and Dough images carry no `FW/` or `SDA/` text, only
KTC and Cooler Master do), so a missing field is None, never guessed [C for the matches, I for what they mean].
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from mstarfw.core import containers
from mstarfw.formats import edid
from mstarfw.image import identify as ident_mod
from mstarfw.image import inputchip
from mstarfw.core.errors import MstarfwError
from mstarfw.core.io import sha256

MONTHS = rb"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
STAMP = re.compile(MONTHS + rb" +\d{1,2} 20\d\d")
PM_BANKS = (0x10000, 0x20000)
PM_DESCRIPTORS = (0x10000, 0x11000)  # where the descriptor (== PM bank-0 header) sits on the verified images


@dataclass
class Facts:
    label: str
    path: str
    size: int
    sha256: str
    kind: str  # full-flash-dump | update-package
    soc: str | None
    sdk_build: str | None  # the boot loader's compile stamp
    pm_builds: list[str]  # one stamp per 8051 bank
    pm_layout: list[dict]  # [{bank_at, code_start, code_end, bytes}]
    factory_date: str | None  # a standalone YYYYMMDD string in the application (Dell: 20171114, KTC: 20221202, GP27U: 20240426)
    fw_version: str | None
    sda: str | None
    panel: list[str]
    ddc_model: str | None
    ddc_family: str | None  # the word before cmds( in the capability string
    vcp_codes: list[str]
    edids: list[dict]
    partitions: list[str]
    app_inflated: int
    app_sha256: str
    boot_dates: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def boot_soc(boot: bytes) -> tuple[str, str, int] | None:
    """(chip name, whole string, offset) of the SoC string in the boot code: what `triage` and `components` report."""
    m = re.search(rb"MST9[A-Z]\d ?\.[A-Z]{2,4}\.[A-Za-z0-9]+\.\d+", boot) or re.search(rb"MST9[A-Z]\d", boot)
    return (m.group()[:6].decode(), m.group().decode("latin-1").strip(), m.start()) if m else None


def _first(pat: bytes, data: bytes, group: int = 0) -> str | None:
    m = re.search(pat, data)
    return m.group(group).decode("latin-1") if m else None


def pm_shift(data: bytes) -> int:
    """Flash shift of the PM banks: the bank-0 header is the image descriptor, found at 0x10000 on Dell, KTC, GP27U and Dough and at 0x11000 on
    update images like Samsung's and LG's (bank 1 is +0x10000 in every case) [C]. Anything else (HP U28: descriptor at 0x20000, layout not understood) is 0 [U]."""
    try:
        at = containers.find_descriptor(data, containers.find_table(data) - containers.TABLE_OFFSET_IN_PREFIX)
    except MstarfwError:
        return 0
    return at - PM_BANKS[0] if at in PM_DESCRIPTORS else 0


def pm_layout(data: bytes) -> list[dict]:
    """The 8051 PM banks: each 64 KiB window after the descriptor holds code up to its last non-0xFF byte [C]."""
    out = []
    shift = pm_shift(data)
    for base in PM_BANKS:
        base += shift
        body = data[base + 0x80 : base + 0x10000]
        if not body.strip(b"\xff"):
            continue
        end = base + 0x80 + len(body.rstrip(b"\xff"))
        out.append({"bank_at": base, "code_start": base + 0x80, "code_end": end, "bytes": end - base - 0x80})
    return out


def capability(app: bytes) -> dict:
    """The DDC/CI capability string of the application: family word, model, command list, VCP codes with sub-values."""
    m = re.search(rb"prot\(monitor\)[ -~]{20,900}", app)
    if not m:
        return {}
    s = m.group().decode()
    cut = s.rfind(")")
    s = s[: cut + 1] if cut > 0 else s
    fam = re.search(r"type\(lcd\)([A-Za-z]*)(?:model\(|cmds\()", s)
    model = re.search(r"model\(([^)]*)\)", s)
    vcp = re.search(r"vcp\((.*?)\)(?:mccs_ver|mswhql|$)", s)
    codes = []
    if vcp:
        body, depth, cur = vcp.group(1), 0, ""
        for c in body:
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
            elif depth == 0 and c == " ":
                if cur:
                    codes.append(cur)
                cur = ""
            elif depth == 0:
                cur += c
        if cur:
            codes.append(cur)
    return {"string": s, "family": fam.group(1) or None if fam else None, "model": model.group(1) if model else None,
            "vcp_codes": [c for c in codes if re.fullmatch(r"[0-9A-F]{2}", c)]}


def gather(path: str | Path, label: str | None = None, member: str | None = None) -> Facts:
    data = ident_mod.read_firmware(path, member)
    try:
        img = containers.parse_image(data)
    except MstarfwError as e:
        raise MstarfwError(f"{path}: not an MStar image ({e})") from e
    boot, app = data[: img.prefix], img.app_content
    longest_hex = max((len(m.group()) for m in re.finditer(rb"[0-9a-fA-F]{64,}", img.rest)), default=0)
    kind = "full-flash-dump" if len(img.rest) > 1024 and not img.whole_file_crc or len(data) >= 8 << 20 else "update-package"
    notes = []
    if kind == "update-package":
        notes.append("update package: ends at the trailer CRC, no signature-like hex string follows" if not longest_hex
                     else "update package with a hex string after the trailer")
    layout = pm_layout(data)
    pm_builds = []
    for b in layout:
        m = re.search(rb"(" + MONTHS + rb" +\d{1,2} 20\d\d)", data[b["bank_at"] : b["code_end"]])
        pm_builds.append(m.group(1).decode() if m else "")
    boot_dates = list(dict.fromkeys(m.group().decode() for m in STAMP.finditer(boot[: 0xE000])))
    soc = next((n.decode() for n in (b"MST9U4", b"MST9U3", b"MST9U") if n in boot), None)  # the chip block names the exact part
    cap = capability(app)
    panels = list(dict.fromkeys(m.group().decode() for m in re.finditer(rb"MST9U4_Panel[ -~]{3,40}|K\d{3}[A-Z]{2}-[A-Z0-9]{4,12}", app)))
    found = edid.find(app)
    if inputchip.is_released(sha256(data)) and inputchip.IDENT in img.partitions:  # input chip firmware: the products' own EDIDs
        found += edid.find(inputchip.blank(img.partitions[inputchip.IDENT].raw, sha256(data)))
    summ = [r for r in edid.summary(found)
             if r["name"] != "MStar Demo"]  # MStar's own demo templates are noise
    return Facts(
        label=label or Path(path).stem, path=str(path), size=len(data), sha256=sha256(data), kind=kind, soc=soc,
        sdk_build=boot_dates[0] if boot_dates else None, pm_builds=pm_builds, pm_layout=layout,
        factory_date=_first(rb"\x00(20[12]\d[01]\d[0-3]\d)\x00", app, 1), fw_version=_first(rb"FW/ ?([ -~]{2,30})", app, 1), sda=_first(rb"SDA/ ?([ -~]{2,30})", app, 1), panel=panels,
        ddc_model=cap.get("model"), ddc_family=cap.get("family"), vcp_codes=cap.get("vcp_codes", []),
        edids=[{k: r[k] for k in ("manufacturer", "product", "year", "week", "name", "count")} for r in summ],
        partitions=[f"{p.entry.ident:04x}" for p in img.partitions.values()], app_inflated=len(app), app_sha256=sha256(app),
        boot_dates=boot_dates, notes=notes)
