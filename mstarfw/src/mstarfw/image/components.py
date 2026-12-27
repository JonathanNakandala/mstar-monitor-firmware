"""Hardware and software components that a firmware image itself names or carries (`mstarfw components`). Pure, read only.

Every row is evidence from the image: a string with its offset, a table, a container fact. Nothing here knows what is soldered on a board.
A component is reported with a `presence`:

* `identity`   the image states it about itself (SoC string, build stamp, version, DDC model);
* `named`      a lone part number or table name in the image, so the product refers to it [C that the image names it];
* `candidate`  one of many part names in a service-menu or driver option list: the firmware can drive it, the board may not carry it [I];
* `driver`     driver code or tables for the function are present (flash probing, HDCP, USB boot).

Evidence tags follow the project convention: [C] read from the bytes, [I] inferred, [U] looked for and not found. The closed partitions, the closed
areas of the application and the key areas of the standby program are not read; `left_out` lists them in the words of `image.leftout`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterator

from mstarfw.codecs.resources import BitmapContainer, StringContainer, detect
from mstarfw.codecs import deflate
from mstarfw.core import containers
from mstarfw.core.errors import FormatError, MstarfwError
from mstarfw.formats import edid
from mstarfw.formats.stringset import lang_names
from mstarfw.core.io import sha256
from mstarfw.image import bootareas, facts, leftout, library, loaderstamp, opened
from mstarfw.image import layout as layout_mod
from mstarfw.image.access import NEVER_OPEN, closed_ids, closed_spans, image_access, masked, spans_of, standby_span
from mstarfw.image.leftout import Area

CATEGORIES = ("scaler", "cpu", "loader", "memory", "panel", "edid", "usb", "pd", "audio", "led-driver", "video-bridge", "mcu", "flash",
              "ddc", "language", "osd", "hdcp", "toolchain", "signature")
PART_CLASSES = (
    ("usb", r"TUSB\d{4}[A-Z]?|USB[2-5]\d{3}[A-Z]?|GL3\d{3}[A-Z]?(?:-[A-Z0-9]+)?|VL8\d{2}[A-Z]?|RTS5411[A-Z]?|FL1\d{3}[A-Z]?"),
    ("pd", r"TPS65\d{3}|CYPD\d{4}|CCG\d|RTS545\d|STUSB\d+|FUSB\d+"),
    ("audio", r"ALC\d{3,4}|NAU\d{4,5}|TAS\d{4}|TFA\d{4}|MAX98\d{3}|NTP\d{4}[A-Z]?|PCM\d{4}|WM\d{4}|TPA\d{4}|ADAU\d{4}"),
    ("led-driver", r"LP88\d{2}|TLC\d{4,5}|MBI\d{4}|NT50\d{3}[A-Z]?|IS31\w+"),
    ("video-bridge", r"PS8\d{3}|IT6\d{3}|LT\d{4}|ANX\d{4}|SiI\d{4}|ADV\d{4}|TS3DV\d+|STDP\d+"),
    ("mcu", r"STM32\w*|GD32\w*|NUC\d{3}\w*|LPC\d{4,5}\w*|N76E\d+"),
)
PANEL_RE = re.compile(r"[A-Z]{1,3}\d{3}[A-Z0-9]{2,6}[-_][A-Za-z0-9]{2,5}")
FLASH_NAME = re.compile(r"(?:MX|EN|GD|W|PM|XM|FM|S|AT|SST|IS|MT|BY|XT|PY|ZB|P)25[A-Z]{0,3}\d[A-Z0-9]{0,8}$")
TEXT = re.compile(rb"[ -~]{4,80}(?=\x00)")
CLUSTER = 0x400  # part numbers this close to three others are an option list, not a single reference


@dataclass(frozen=True)
class Component:
    category: str
    name: str
    detail: str = ""
    presence: str = "named"
    evidence: str = "[C]"
    source: str = ""

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def _strings(blob: bytes, area: str) -> Iterator[tuple[int, str, str]]:
    for m in TEXT.finditer(blob):
        yield m.start(), m.group().decode("latin-1"), area


def flash_table(app: bytes) -> list[dict[str, Any]]:
    """The driver's serial-flash table: 24-byte records {cmd, id0, id1, id2, u16 flags, u16 size/4KiB, 12-byte name} [C layout from the Samsung image]."""
    names = [m for m in re.finditer(rb"[A-Za-z]{1,4}25[A-Za-z0-9]{3,8}\x00", app) if FLASH_NAME.match(m.group()[:-1].decode())]
    rows: dict[int, dict[str, Any]] = {}
    for m in names:
        at = m.start() - 8
        if at < 0 or app[at] not in (0x9F, 0xAB, 0x90, 0x15):
            continue
        rows[at] = {"offset": at, "name": m.group()[:-1].decode(), "cmd": f"{app[at]:02x}", "jedec": app[at + 1 : at + 4].hex(),
                    "size_kib": int.from_bytes(app[at + 6 : at + 8], "little") * 4}
    chain = sorted(rows)
    keep = [a for a in chain if a + 24 in rows or a - 24 in rows]
    return [rows[a] for a in keep]


def _cluster(parts: list[tuple[int, str, str, str]]) -> set[int]:
    offs = [(o, a) for o, _, a, _ in parts]
    return {i for i, (o, a) in enumerate(offs) if sum(1 for j, (p, b) in enumerate(offs) if j != i and b == a and abs(p - o) <= CLUSTER) >= 3}


def part_numbers(boot: bytes, app: bytes) -> list[Component]:
    """Part numbers in the strings, classified by prefix; panel-looking names too. Option-list members are `candidate`."""
    hits: list[tuple[int, str, str, str]] = []  # offset, text, area, class
    for blob, area in ((boot, "boot"), (app, "app")):
        for off, s, a in _strings(blob, area):
            for cls, pat in PART_CLASSES:
                if re.fullmatch(pat, s):
                    hits.append((off, s, a, cls))
                    break
            else:
                if PANEL_RE.fullmatch(s):
                    hits.append((off, s, a, "panel"))
    out = []
    cand = _cluster(hits)
    for i, (off, s, area, cls) in enumerate(hits):
        listed = i in cand
        out.append(Component(cls, s, "one of a list of option strings in the service menu or driver" if listed else "named in the image",
                             "candidate" if listed else "named", "[I]" if listed else "[C]", f"{area}+{off:#x}"))
    return out


def edid_components(app: bytes) -> list[Component]:
    """One row per (manufacturer, model name): how many distinct product ids and blocks, first offset. MStar SDK sample EDIDs are left out."""
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for r in edid.summary(edid.find(app)):
        if r["name"] == "MStar Demo":
            continue
        g = groups.setdefault((r["manufacturer"], r["name"] or r["product"]), {"ids": set(), "n": 0, "at": (r.get("offsets") or [r.get("offset", 0)])[0],
                                                                                  "years": set(), "mode": r["timings"][0]["mode"] if r.get("timings") else "-"})
        g["ids"].add(r["product"])
        g["n"] += r.get("count", 1)
        g["years"].add(r["year"])
        g["at"] = min(g["at"], (r.get("offsets") or [r.get("offset", 0)])[0])
    return [Component("edid", f"{m} {n}", f"{len(g['ids'])} product id(s) {', '.join(sorted(map(str, g['ids']))[:4])}, {g['n']} block(s), year {'/'.join(map(str, sorted(g['years'])))}, first timing {g['mode']}",
                      "identity", "[C]", f"app+{g['at']:#x}") for (m, n), g in sorted(groups.items())]


def resources_components(contents: list[bytes], menu: dict[int, bytes] | None = None) -> list[Component]:
    """`menu`: the contents of 0817 and 0827 where they are open. They are named apart: these monitors keep the text of their own
    menu in the application."""
    langs, fonts, bmps, strings = None, 0, None, 0
    for c in contents:
        kind = detect(c) if c else None
        try:
            if kind == "mst-strings":
                sc = StringContainer.parse(c)
                if langs is None or len(sc.languages) > len(langs):
                    langs, strings = lang_names(len(sc.languages)), len(sc.languages[0]) if sc.languages else 0
            elif kind == "mst-bitmaps":
                bmps = (bmps or 0) + len(BitmapContainer.parse(c).bitmaps)
            elif kind == "tnof-font":
                fonts += 1
        except MstarfwError:
            continue
    out = []
    if langs:
        out.append(Component("language", f"{len(langs)} OSD languages", f"{strings} strings per language (language names are the tool's labels: {', '.join(langs[:4])}...)", "identity", "[C]", "string partition"))
    if bmps is not None or fonts:
        out.append(Component("osd", "OSD resources", f"{bmps or 0} bitmaps, {fonts} font partitions", "identity", "[C]", "partitions 08xx/01xx"))
    for ident, c in sorted((menu or {}).items()):
        n = len(BitmapContainer.parse(c).bitmaps) if ident == 0x0817 else 0
        sc = None if ident == 0x0817 else StringContainer.parse(c)
        what = f"{n} menu pictures" if sc is None else f"menu texts: {len(sc.languages[0])} strings in {len(sc.languages)} languages"
        out.append(Component("osd", f"partition {ident:04x}", what, "identity", "[C]", f"partition {ident:04x}"))
    return out


def _contents(data: bytes, lay: layout_mod.Layout) -> list[bytes]:
    """Partition contents, inflated where compressed. Secure R2, key and sealed partitions are never opened."""
    out, skip = [], NEVER_OPEN | closed_ids(data)
    for e in sorted(lay.entries, key=lambda e: e.address):
        if e.ident in skip:
            continue
        raw = data[e.address : e.address + e.length]
        try:
            out.append(deflate.inflate(raw)[0] if e.flags & containers.FLAG_COMPRESSED else raw)
        except (MstarfwError, ValueError):
            continue
    table = [e for e in lay.entries]
    out += [x.content for x in opened.loose(data, lay.quirks, table, lay.desc[3] if lay.desc else 0, skip)]
    return out


def _menu(data: bytes, lay: layout_mod.Layout) -> dict[int, bytes]:
    ids = opened.menu_ids(sha256(data))
    found = {e.ident: opened.menu(e.ident, e.length, e.flags, data[e.address : e.address + e.length]) for e in lay.entries if e.ident in ids}
    return {i: x[1] for i, x in found.items() if x is not None}


def left_out(data: bytes) -> list[Area]:
    """What `gather` does not read: the areas of the application, and the masked places of the file."""
    lay = layout_mod.scan(data)
    access = image_access(data)
    spans = access.spans if access.readable else closed_spans(lay, NEVER_OPEN | closed_ids(data)) + standby_span(lay)
    app = 0 if lay.prefix is None or lay.desc is None else len(_app(data, lay))
    return leftout.application(data, app) + leftout.of_spans(data, [s for s in spans if s[2] != "partition d000"], _menu(data, lay))


def _app(data: bytes, lay: layout_mod.Layout) -> bytes:
    try:
        return deflate.inflate(data[lay.prefix + containers.PREFIX_LENGTH : lay.desc[3] - 6])[0]
    except (MstarfwError, ValueError) as e:
        raise FormatError(f"the image is damaged or cut short: its application does not unpack ({e})") from None


def _secure_r2(lay: layout_mod.Layout) -> list[Component]:
    for e in sorted(lay.entries, key=lambda e: e.address):
        if e.ident == 0x0109:
            return [Component("cpu", "Secure R2 firmware partition", f"partition {e.ident:04x}, {e.length} bytes, never opened", "driver", "[C]", f"partition {e.ident:04x}")]
    return []


def _flash_size(data: bytes) -> list[Component]:
    if len(data) < 8 << 20:
        return []
    return [Component("flash", f"{len(data) >> 20} MiB flash image", "full flash dump, its size is the flash size", "identity", "[C]", "image size")]


def _signature_tail(data: bytes, lay: layout_mod.Layout) -> list[Component]:
    rest = data[lay.trailer_at + 4 :] if lay.trailer_at is not None else b""
    trailer = library.parse_trailer(rest)
    tail = library.signature_tail(rest, trailer)
    return [Component("signature", f"tail {tail['type']}", f"{tail['length']} chars after the trailer CRC; trailer fields {sorted(trailer) or 'none'}", "identity", "[C]", "trailer")]


def gather(data: bytes) -> list[Component]:
    """Every component the image names, in a stable order (category, offset). Raises MstarfwError when the image is not an MStar image."""
    lay = layout_mod.scan(data)
    if lay.desc is None or lay.prefix is None:
        raise FormatError("not an MStar image: no partition table and descriptor (`mstarfw check` says why)")
    # An unlisted image has no known spans: only the partitions with a protected id are masked.
    access = image_access(data)
    spans = access.spans if access.readable else spans_of(data, lay, []) + [(c.start, c.end, c.what) for c in bootareas.unlisted_version(data)]
    clean = masked(data, spans)
    app = _app(clean, lay)
    app = leftout.blank(app, leftout.application(data, len(app)))
    boot = clean[: lay.prefix]
    # Where the standby program keeps its key area is known for listed images only: list no strings out of it otherwise.
    listing = boot if access.readable else masked(boot, standby_span(lay))
    out: list[Component] = []
    m = facts.boot_soc(boot)
    if m:
        out.append(Component("scaler", m[0], f"boot string {m[1]!r}", "identity", "[C]", f"boot+{m[2]:#x}"))
    out += _secure_r2(lay)
    layout = facts.pm_layout(data)
    if layout:
        stamps = [x.group(1).decode() for b in layout if (x := re.search(rb"(" + facts.MONTHS + rb" +\d{1,2} 20\d\d)", clean[b["bank_at"] : b["code_end"]]))]
        out.append(Component("cpu", "PM 8051 MCU code", f"{len(layout)} bank(s), code {', '.join(str(b['bytes']) for b in layout)} bytes, build {', '.join(stamps) or 'no stamp'}", "identity", "[C]", "flash 0x10000/0x20000"))
    ls = loaderstamp.find_loader_stamp(clean, lay.descriptor_at)
    if ls:
        out.append(Component("loader", "sboot stamp", f"{ls.raw.replace('.', '')} (date field {ls.date}, changelist {ls.changelist})", "identity", "[C]", f"boot+{ls.offset:#x}"))
    dates = list(dict.fromkeys(x.group().decode() for x in facts.STAMP.finditer(boot[:0xE000])))
    if dates:
        out.append(Component("loader", "boot build date", dates[0], "identity", "[C]", "boot"))
    for vendor in dict.fromkeys(x.group(1).decode() for x in re.finditer(rb"---DDR\d: ([A-Za-z]+)---", listing)):
        out.append(Component("memory", f"DDR {vendor}", "boot memory-init branch for this vendor", "candidate", "[I]", "boot"))
    fw = facts._first(rb"FW/ ?([ -~]{2,30})", app, 1)
    sda = facts._first(rb"SDA/ ?([ -~]{2,30})", app, 1)
    if fw or sda:
        out.append(Component("loader", "SDK tags", f"FW/{fw or '-'} SDA/{sda or '-'}", "identity", "[C]", "app"))
    m = re.search(rb"PANEL TYPE : ?([ -~]{3,24})", app)
    if m:
        out.append(Component("panel", m.group(1).decode().strip(), "panel type string", "identity", "[C]", f"app+{m.start():#x}"))
    for x in re.finditer(rb"MST9U4_Panel[ -~]{3,40}|K\d{3}[A-Z]{2}-[A-Z0-9]{4,12}", app):
        s = x.group().decode()
        out.append(Component("panel", s, "panel table symbol (the same name appears in several vendors' images: SDK default table)" if s.startswith("MST9U4_Panel") else "panel part string", "named", "[I]" if s.startswith("MST9U4_Panel") else "[C]", f"app+{x.start():#x}"))
    hdr = re.search(rb"([A-Z]{2,5} [A-Z0-9]{5,12})\x00([A-Z]{4,12})\x00([A-Za-z]{4,12})\x00([A-Z0-9]{4,8})\x00(GL\d{4}-[A-Z0-9]+)\x00(\d+(?:\.\d+){2,3})\x00", app)
    if hdr:  # HP-style service header: panel, hub vendor, hub part, board, version
        g = [x.decode() for x in hdr.groups()]
        at = f"app+{hdr.start():#x}"
        out += [Component("panel", g[0], f"service header panel field (board {g[3]})", "identity", "[C]", at),
                Component("usb", g[4], f"service header hub field, vendor string {g[1]}", "identity", "[C]", at)]
    named_in_header = {c.name for c in out if c.source.startswith("app+") and c.detail.startswith("service header")}
    out += [c for c in part_numbers(listing, app) if c.name not in named_in_header] + edid_components(app) + resources_components(_contents(data, lay), _menu(data, lay))
    ft = flash_table(app)
    if ft:
        sizes = sorted({r["size_kib"] for r in ft})
        span = lambda k: f"{k // 1024} MiB" if k >= 1024 else f"{k} KiB"  # noqa: E731
        out.append(Component("flash", f"flash probe table ({len(ft)} chips)", f"JEDEC records {ft[0]['name']}..{ft[-1]['name']}, {span(sizes[0])} to {span(sizes[-1])}; the fitted chip is not named", "candidate", "[C]", f"app+{ft[0]['offset']:#x}"))
    if b"_SERFLASH" in app:
        out.append(Component("flash", "serial flash driver", "its messages are in the application", "driver", "[C]", "app"))
    out += _flash_size(data)
    cap = facts.capability(app)
    if cap:
        out.append(Component("ddc", cap.get("model") or "capability string", f"family {cap.get('family')}, {len(cap.get('vcp_codes', []))} VCP codes", "identity", "[C]", "app"))
    for k, pat in (("HDCP 2.x receiver", rb"HDCPRx_Hdcp2"), ("HDCP 2.x transmitter", rb"HDCPTx_Hdcp2"), ("HDCP 1.x key decode", rb"HDCPHandler_DecodeHdcp1")):
        if re.search(pat, app):
            out.append(Component("hdcp", k, "driver code present; key material is never read or printed", "driver", "[C]", "app"))
    for k, pat in (("USB boot update (sboot)", rb"updated file in USB"), ("USB hub test menu", rb"USB HUB")):
        if re.search(pat, listing + app):
            out.append(Component("usb", k, "string present", "driver", "[C]", "boot/app"))
    srcs = sorted({x.group().decode() for x in re.finditer(rb"[ -~]{0,60}\.c(?=\x00)", app)})
    gcc = re.search(rb"GCC: \([ -~]{4,60}", listing + app)
    out.append(Component("toolchain", f"{len(srcs)} source paths" if srcs else "no source paths", ("compiler string " + gcc.group().decode()) if gcc else "no GCC: string found", "identity", "[C]" if gcc or srcs else "[U]", "boot/app"))
    out += _signature_tail(data, lay)
    return sorted(out, key=lambda c: (CATEGORIES.index(c.category), c.source, c.name))


def digest(comps: list[Component]) -> list[str]:
    """Compact stable keys ('category:name') for comparing versions."""
    return sorted({f"{c.category}:{c.name}" for c in comps if c.presence != "candidate"})
