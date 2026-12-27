"""Compares the picture tables of up to eight firmwares: build a report, export the tables, validate a table file."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from mstarfw.picture import loader, schema
from mstarfw.picture.export import FORMATS, export
from mstarfw.picture.model import PictureSet
from mstarfw.picture.render.page import build_html


def _load_all(paths: list[str], labels: list[str] | None, member: str | None) -> list[PictureSet]:
    sets, used = [], set()
    for i, p in enumerate(paths):
        doc = loader.load_document(Path(p), labels[i] if labels and i < len(labels) else None, member)
        ps = loader.from_document(doc)
        n = 2
        base = ps.firmware.id
        while ps.firmware.id in used:  # two images with the same guessed name
            ps.firmware.id, n = f"{base}-{n}", n + 1
        used.add(ps.firmware.id)
        sets.append(ps)
    return sets


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--firmware", "-f", nargs="+", required=True, metavar="PATH",
                   help="picture-set JSON, an `mstarfw tables extract --format json` directory, or a firmware image / ZIP")
    p.add_argument("--label", nargs="*", help="display names, in the order of --firmware")
    p.add_argument("--member", help="member of a ZIP (passed to mstarfw)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="picture-viewer", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="write a self-contained HTML report")
    _common(b)
    b.add_argument("--out", required=True, type=Path)
    b.add_argument("--title", default="Picture-data comparison")
    e = sub.add_parser("export", help="export tables to .cube, CLF, ICC or canonical JSON")
    _common(e)
    e.add_argument("--format", required=True, choices=FORMATS)
    e.add_argument("--out", required=True, type=Path, help="output directory")
    e.add_argument("--only", nargs="*", help="table ids")
    e.add_argument("--trc", default="degamma_2.2", help="icc: the gamma table used as tone response curve")
    e.add_argument("--size", type=int, help="cube/clf: resample to this many entries")
    v = sub.add_parser("validate", help="check inputs against the picture-set schema")
    _common(v)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "validate":
            bad = 0
            for i, p in enumerate(a.firmware):
                doc = loader.load_document(Path(p), a.label[i] if a.label and i < len(a.label) else None, a.member)
                errs = schema.validate(doc)
                print(f"{p}: {'ok, ' + str(len(doc['tables'])) + ' tables' if not errs else str(len(errs)) + ' errors'}")
                for er in errs[:10]:
                    print("  " + er)
                bad += bool(errs)
            return 1 if bad else 0
        sets = _load_all(a.firmware, a.label, a.member)
        if a.cmd == "build":
            if a.out.exists():
                raise ValueError(f"{a.out} exists; it is not overwritten")
            a.out.parent.mkdir(parents=True, exist_ok=True)
            a.out.write_text(build_html(sets, a.title), encoding="utf-8")
            print(f"wrote {a.out} ({a.out.stat().st_size} bytes) for {len(sets)} firmware(s)")
        else:
            n = 0
            for ps in sets:
                files = export(ps, a.format, a.out, set(a.only) if a.only else None, a.trc, a.size)
                n += len(files)
            print(f"wrote {n} files to {a.out}")
        return 0
    except (loader.LoadError, ValueError, OSError, json.JSONDecodeError) as ex:
        print(f"error: {ex}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
