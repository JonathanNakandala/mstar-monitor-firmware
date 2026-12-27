#!/usr/bin/env python3
"""Write the tables of firmware-library/FIRMWARE_SOURCES.md from the catalogue beside it. Reads no firmware, opens no device.

  poetry run python scripts/gen_firmware_tables.py            write the tables
  poetry run python scripts/gen_firmware_tables.py --check    write nothing; exit 1 if a table is out of date

Only the records that came with the project are listed (`"published": true`), never your own files.
"""

import argparse
import re
import sys
from pathlib import Path

import docblocks

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "mstarfw" / "src"))

from mstarfw.image import libtree  # noqa: E402
from mstarfw.image.library import CATALOG_NAME, LIB_DIR, Catalog  # noqa: E402

COMMAND = "poetry run python scripts/gen_firmware_tables.py"
WHAT = {"update-image": "Firmware image", "update-package": "Package", "usb-update-package": "Package for the USB chip",
        "package-image": "Update file with several images", "hub-image": "Image for the USB hub",
        "pd-image": "Image for the USB-C controller", "hid-image": "Image for the second processor"}


def natural(text: str) -> list[tuple[int, int | str]]:
    return [(0, int(t)) if t.isdigit() else (1, t.lower()) for t in re.split(r"(\d+)", text) if t]


def tables(root: Path) -> dict[str, str]:
    """Monitor id -> table. Every published record must belong to one monitor."""
    cat, manual = Catalog.load(root / LIB_DIR / CATALOG_NAME), libtree.load_manual(root)
    rows: dict[str, list[tuple]] = {m["id"]: [] for m in manual["monitors"]}
    for rec in cat.records.values():
        if not rec.get("published"):
            continue
        mon = libtree.monitor_for(rec, cat, manual)
        if mon is None:
            raise SystemExit(f"error: {rec['name']} belongs to no monitor in {libtree.MANUAL_NAME}")
        board = libtree.board_of(rec, cat) if mon.get("board_in_name") else ""
        version = re.sub(r"^[vV]\.?(?=\d)", "", rec.get("version") or "not stated")
        what = WHAT[libtree.kind_of(rec, libtree.role_of(rec))]
        rows[mon["id"]].append((natural(board), natural(version), what, rec["sha256"],
                                [f"{board} {version}".strip(), what, f"`{rec['sha256']}`", f"`{rec['name']}`"]))
    return {name: docblocks.table(["Version", "What", "SHA-256", "File name"], [r[-1] for r in sorted(found)])
            for name, found in rows.items()}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 if a table is out of date")
    ap.add_argument("--root", type=Path, default=REPO, help="repository to work in (default: this one)")
    args = ap.parse_args(argv)
    page = args.root / LIB_DIR / "FIRMWARE_SOURCES.md"
    text = page.read_text(encoding="utf-8")
    for name, body in tables(args.root).items():
        text = docblocks.replace(text, name, body)
    return docblocks.finish({page: text}, args.check, args.root, COMMAND)


if __name__ == "__main__":
    sys.exit(main())
