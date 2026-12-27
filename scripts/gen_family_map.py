#!/usr/bin/env python3
"""Draw the map of monitors by scaler chip and nearest relatives. Reads kept data only, no firmware file.

  poetry run python scripts/gen_family_map.py          draw docs/monitors/images/family-map.svg
  poetry run python scripts/gen_family_map.py --check  write nothing; exit 1 if the picture is out of date

Chips and overdrive come from `monitor_tables.json`, shared backlight curves and corner points from `table_sharing.json`,
the rest (versions, stated relations) from `family_map.json`, which names the page that says each thing.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "scripts" / "family_map.json"
TABLES = REPO / "scripts" / "monitor_tables.json"
SHARING = REPO / "scripts" / "table_sharing.json"
PICTURE = REPO / "docs" / "monitors" / "images" / "family-map.svg"
# The kinds of table that were probably chosen for the product (docs/monitors/compared.md).
CHOSEN = (("Backlight curve, Vivid", "Backlight curve, Normal"), ("Panel's corner points",))
SHADE, FRAME = "#cfe2fb", "#f4f4f4"
W, H = 230, 66
# Where each box stands: left, top, width.
PLACES = {
    "dell-up2718q": (265, 100, W), "dell-up3218k": (32, 238, W),
    "ktc-m27p20p": (498, 238, W), "cooler-master-gp27u": (498, 332, W),
    "lg-28mq780": (32, 436, W), "lg-27gp950": (274, 436, W),
    "dough-es07d03": (32, 580, W), "samsung-g5": (265, 580, W), "hp-u28": (498, 580, W),
    "lg-27gl850": (26, 712, 220), "dell-s718ql": (270, 712, 220), "dell-u2718q": (270, 788, 220),
    "dell-xps-one-2720": (514, 712, 220),
}
GROUPS = ("MST9U4", "MST9U5", "MST9U3", "unknown")


def svg_module():
    spec = importlib.util.spec_from_file_location("family_svg", REPO / "calibration/tables/svg.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load() -> tuple[list[dict], list[dict]]:
    """The monitors, each with its chip and notes filled in from the two other data files, and the stated relations."""
    data = json.loads(DATA.read_text(encoding="utf-8"))
    tables = {m["key"]: m for m in json.loads(TABLES.read_text(encoding="utf-8"))["monitors"]}
    reference = tables["dell-up2718q"]["measured"]["overdrive"]
    monitors = data["monitors"]
    missing = set(tables) - {m["key"] for m in monitors} - {"dough-es07d02"}  # one box for both Dough panels
    if missing:
        raise SystemExit(f"error: in {TABLES.name} but not in {DATA.name}: {', '.join(sorted(missing))}")
    for m in monitors:
        known = tables.get(m["key"])
        if known:
            m["chip"] = known["hand"]["chip"]
            if known["measured"]["overdrive"] != reference:
                m.setdefault("note", "its own overdrive table")
        if m["chip"] not in GROUPS:
            raise SystemExit(f"error: no group for chip {m['chip']}")
        if m["key"] not in PLACES or (m["chip"] == "MST9U4") != (PLACES[m["key"]][1] < 700):
            raise SystemExit(f"error: no place for {m['key']} in the group {m['chip']}")
    return monitors, data["relations"]


def shared_pairs(monitors: list[dict]) -> dict[tuple[str, str], str]:
    """Pairs whose chosen tables are the same wherever both were found, with words for what was found in both."""
    sharing = json.loads(SHARING.read_text(encoding="utf-8"))
    column = {name: i for i, name in enumerate(sharing["monitors"])}
    have = [m for m in monitors if "sharing" in m]
    out = {}
    for i, a in enumerate(have):
        for b in have[i + 1:]:
            kinds = []
            for rows in CHOSEN:
                both = [(sharing["rows"][r][column[a["sharing"]]], sharing["rows"][r][column[b["sharing"]]]) for r in rows]
                both = [(x, y) for x, y in both if x and y]
                if any(x != y for x, y in both):
                    break
                kinds.append(len(both))
            else:
                curves, corners = kinds
                if curves == 2:
                    out[a["key"], b["key"]] = "same backlight curves" + (" and panel corner points" if corners else "")
    return out


def picture() -> str:
    S = svg_module()
    monitors, relations = load()
    pairs = shared_pairs(monitors)
    if set(pairs) != {("ktc-m27p20p", "cooler-master-gp27u"), ("lg-28mq780", "lg-27gp950")}:
        raise SystemExit(f"error: the layout does not fit these pairs of shared tables: {sorted(pairs)}")
    s = S.Svg(760, 992, "Monitor family map: monitors by scaler chip and nearest relatives")

    def box(x, y, w, h, fill, stroke, dash=""):
        extra = f' stroke="{stroke}"' if stroke else ""
        extra += f' stroke-dasharray="{dash}"' if dash else ""
        s.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{fill}"{extra}/>')

    def words(x, y, lines, anchor="start", fill=S.SOFT, size=13):
        for i, line in enumerate(lines):
            s.text(x, y + 17 * i, line, size=size, anchor=anchor, fill=fill)

    s.text(16, 28, "Monitor family map", size=16, weight="bold")
    s.text(16, 48, "Boxes are grouped by scaler chip. Find a monitor, then look at what it is joined or framed with.", size=13, fill=S.SOFT)

    box(16, 62, 728, 596, "none", S.FAINT)
    s.text(28, 84, "MST9U4", size=15, weight="bold")
    s.text(96, 84, "(read in the code)", size=13, fill=S.SOFT)
    # Shaded frames: the pairs that share the tables chosen for a product.
    box(490, 230, 246, 194, SHADE, "")
    box(24, 428, 488, 108, SHADE, "")
    words(613, 416, [pairs["ktc-m27p20p", "cooler-master-gp27u"]], "middle", S.INK)
    words(268, 524, ["same maker; " + pairs["lg-28mq780", "lg-27gp950"]], "middle", S.INK)
    # Stated relations.
    said = {(r["a"], r["b"]): r["words"] for r in relations}
    s.path([(310, 166), (310, 188), (147, 188), (147, 238)], S.INK)
    words(157, 208, said["dell-up2718q", "dell-up3218k"])
    s.path([(450, 166), (450, 188), (613, 188), (613, 238)], S.INK)
    words(603, 207, said["dell-up2718q", "ktc-m27p20p"], "end")
    s.line(528, 304, 528, 332, S.INK, 2)
    words(538, 323, said["ktc-m27p20p", "cooler-master-gp27u"], fill=S.INK)

    s.text(28, 564, "MST9U4, no closer relative stated", size=13, fill=S.INK, weight="bold")

    for left, title in ((16, "MST9U5"), (260, "MST9U3"), (504, "Chip unknown")):
        box(left, 672, 240, 194, "none", S.FAINT)
        s.text(left + 10, 696, title, size=15, weight="bold")

    for m in monitors:
        x, y, w = PLACES[m["key"]]
        box(x, y, w, H, "#ffffff" if m["chip"] == "MST9U4" else FRAME, S.SOFT, "5 4" if m.get("inferred") else "")
        s.text(x + 10, y + 21, m["name"], size=14, weight="bold")
        s.text(x + 10, y + 40, m["versions"], size=13)
        if "note" in m:
            s.text(x + 10, y + 57, m["note"], size=13, fill=S.SOFT)

    box(16, 884, 18, 14, SHADE, "")
    words(42, 896, ["Shaded: same backlight curves, and same panel corner points where found"])
    s.line(16, 913, 34, 913, S.INK, 2)
    words(42, 918, ["Line: close or related programs, from reading the files"])
    box(16, 928, 18, 14, "none", S.SOFT, "4 3")
    words(42, 940, ["Dashed box: the chip or its maker is inferred"])
    words(16, 964, ["A shared program or table does not show that the hardware is the same or that a patch carries over.",
                    "Dell's addresses and patches do not work on any other monitor here."], fill=S.INK)
    return s.document()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="only compare the picture with the committed one")
    args = parser.parse_args(argv)
    drawn = picture()
    if args.check:
        same = PICTURE.is_file() and PICTURE.read_text(encoding="utf-8") == drawn
        print("up to date" if same else f"out of date: run {Path(__file__).name}")
        return 0 if same else 1
    PICTURE.parent.mkdir(parents=True, exist_ok=True)
    PICTURE.write_text(drawn, encoding="utf-8")
    print(f"wrote {PICTURE.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
