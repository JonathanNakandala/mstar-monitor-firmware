"""`mstarfw edid read FILE --share COPY`: write a copy of an EDID that other people may see, and say what was done.

`formats/edid_share.py` makes and checks the bytes; this file writes them. The copy first gets a temporary name in the same
folder, is read back and checked there, and only then gets its own name, so a refusal leaves no file behind. The report is
made from the copy, never from the original, so it cannot show a blanked value.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable
from pathlib import Path

from mstarfw.core.errors import MstarfwError, RefusedError
from mstarfw.formats import edid_full, edid_share
from mstarfw.report import Report, Table


def _same(a: Path, b: Path) -> bool:
    return os.path.realpath(a) == os.path.realpath(b) or (a.exists() and b.exists() and os.path.samefile(a, b))


def _write_checked(target: Path, blob: bytes, result: edid_share.Scrubbed, force: bool) -> dict:
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=".edid-share-", suffix=".bin", dir=target.parent)
    temporary = Path(name)
    try:
        with os.fdopen(handle, "wb") as f:
            f.write(result.data)
        decoded = edid_share.verify(blob, result, temporary.read_bytes())
        if os.path.lexists(target) and not force:  # it may have appeared meanwhile
            raise RefusedError(f"{target} exists; pass --force to overwrite")
        temporary.chmod(0o644)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return decoded


def resolutions(d: dict) -> list[str]:
    """The picture sizes in a decoded EDID, each once: detailed timings, CTA-861 video codes, standard and old timings."""
    out = []
    for t in d["dtds"] + [t for x in d["ext_blocks"] for t in x.get("dtds", [])]:
        out.append(f"{t['h']}x{t['v']}{'i' if t['interlaced'] else ''}@{t['refresh_hz']:g}")
    out += [edid_full.VIC.get(v, f"video code {v}") for x in d["ext_blocks"] for v in x.get("vics", [])]
    return list(dict.fromkeys(out + d["standard"] + d["established"]))


def share_report(file: Path, target: Path, report_to: Path | None, force: bool, check_target: Callable[[Path], None]) -> Report:
    if _same(file, target):
        raise RefusedError("the copy and the original are the same file; give --share another name")
    if report_to is not None and (_same(report_to, target) or _same(report_to, file)):
        raise RefusedError("--out is for the report; give it another name than the EDID files")
    check_target(target)
    if target.is_dir():
        raise RefusedError(f"{target} is a folder; give --share a file name")
    if os.path.lexists(target) and not force:
        raise RefusedError(f"{target} exists; pass --force to overwrite")
    blob = file.read_bytes()
    try:
        result = edid_share.scrub(blob)
    except edid_full.EdidFileError as e:
        raise MstarfwError(f"{file}: {e}") from e
    edid_share.verify(blob, result, bytes(result.data))
    d = _write_checked(target, blob, result, force)

    rep = Report("edid read", f"{target}: copy without serial numbers written and checked ({len(blob)} bytes)", subject=str(target))
    rows = [[b["block"], b["kind"], b["place"]] for b in result.blanked]
    blanked = rep.section("Blanked (values are not shown)")
    if rows:
        blanked.tables.append(Table(["block", "what", "where"], rows))
    else:
        blanked.text = "nothing: no field that identifies one unit was filled in"
    names = list(dict.fromkeys(n for n in result.names if n))
    modes = resolutions(d)
    kept = [["maker / product code", f"{d['manufacturer']} {d['product']}"], ["model name", ", ".join(names) or "-"], ["year", d["year"]],
            ["resolutions", ", ".join(modes) or "-"], ["everything else", "as in the original; checksums made right again"]]
    rep.section("Still in the file").tables.append(Table(["what", "value"], kept))
    rep.notes += result.notes
    rep.notes.append("look at the model name before you share the file: it is the one text that stays")
    rep.data.update({"share": {"path": str(target), "bytes": len(blob), "blanked": result.blanked, "names": names, "resolutions": modes}, "edid": d})
    return rep
