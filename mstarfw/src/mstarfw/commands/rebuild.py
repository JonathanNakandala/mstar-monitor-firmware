"""`mstarfw unpack` and `mstarfw pack`: image to an editable tree and back."""

from __future__ import annotations

from pathlib import Path

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.core.errors import RefusedError
from mstarfw.image import emulator_only, tree
from mstarfw.image.model import FirmwareImage
from mstarfw.image.writer import write_new
from mstarfw.report import Report, Table


def unpack_cmd(image: Path = typer.Argument(..., help="firmware image or ZIP"),
               directory: Path = typer.Argument(..., help="where to unpack; must be empty unless --force is given"),
               member: str = typer.Option(None, help="member of a ZIP"),
               force: bool = typer.Option(False, "--force", help="write into a non-empty directory"),
               fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Unpack IMAGE to DIRECTORY: application, resource partitions and manifest.json (boot area, opaque and key partitions are never written).

    Access: reads files; writes files into DIRECTORY.
    """
    with handled(as_json or fmt == "json"):
        img = FirmwareImage.read(image, member)
        man = tree.unpack(img, directory, source=str(Path(image).resolve()), force=force)
    rep = Report("unpack", f"unpacked {image} to {directory}", subject=str(image))
    rows = [[r["id"], r["codec"], r["offset"], r["length"], r.get("container") or "carried (not written)", r.get("sha256", "")[:16]]
            for r in man["partitions"]]
    rep.section("Partitions").tables.append(Table(["id", "codec", "offset", "stored", "tree", "sha256"], rows))
    rep.add("ok", "unpacked", f"application and {sum('file' in r for r in man['partitions'])} resource partitions written; "
            f"{sum(bool(r.get('carried')) for r in man['partitions'])} carried from the original", "[C]")
    rep.data = man
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def pack_cmd(directory: Path = typer.Argument(..., help="directory made by `unpack`"),
             image: Path = typer.Argument(..., help="the new image file; an existing one is refused"),
             base: Path = typer.Option(None, "--base", help="the original image (default: the path in the manifest)"),
             verify_original: Path = typer.Option(None, "--verify-original", help="ORIGINAL image: use it as the base and exit 1 unless the result is byte-identical"),
             member: str = typer.Option(None, help="member of a ZIP (base)"),
             acknowledge_possible_signature: bool = typer.Option(False, "--acknowledge-possible-signature",
                                                                help="allow editing an image with a signature-looking trailer (never recomputed)"),
             fit: bool = typer.Option(False, "--fit", help="if an edit overflows its slot with the stock compressor, try other valid DEFLATE encodings of the same content"),
             keep_layout: bool = typer.Option(False, "--keep-layout", help="error unless every partition stays where it is and the file length is unchanged (always on for a flash dump)"),
             fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Pack DIRECTORY into a NEW IMAGE (gzip 1.3.3, sizes, CRCs and trailer fixed; never overwrites).

    Access: reads files; writes a new image to IMAGE.
    """
    j = as_json or fmt == "json"
    with handled(j):
        man = tree.load_manifest(directory)
        src = verify_original or base or (Path(man["source"]["path"]) if man["source"].get("path") else None)
        if src is None or not Path(src).exists():
            raise RefusedError("the original image is needed for the boot area, opaque partitions and trailer: pass --base")
        original = Path(src).read_bytes()
        res = tree.pack(directory, FirmwareImage.read(src, member), acknowledge_possible_signature=acknowledge_possible_signature,
                        fit_enabled=fit, keep_layout=keep_layout)
        data = res.image.to_bytes()
        write_new(res.image, image)
        checks = res.image.checks()
    rep = Report("pack", f"packed {directory} to {image}", subject=str(image))
    rep.data = {"bytes": len(data), "checks": checks, "changes": res.changes, "unchanged": res.unchanged,
                "identical_to_original": data == original, "notes": res.notes}
    emulator_only.mark(rep, original, data)
    if not all(checks.values()):
        rep.add("fail", "checks", f"integrity checks failed: {checks}", "[C]")
    rep.add("ok" if res.changes else "info", "edits", f"{len(res.changes)} edited item(s), {len(res.unchanged)} unchanged", "[C]")
    if res.changes:
        rep.section("Changes").tables.append(Table(["target", "old", "new", "note"], [[c["target"], c["old_length"], c["new_length"], c["note"]] for c in res.changes]))
    for n in res.notes:
        rep.add("info", "application-fit", f"application stream {n['stream']} bytes ({n['method']}), slot {n['slot']}, gap left {n['gap']}", "[I]")
    if verify_original is not None:
        same = data == original
        rep.add("ok" if same else "fail", "verify-original", "byte-identical to the original" if same else "differs from the original", "[C]")
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.command("unpack")(unpack_cmd)
    app.command("pack")(pack_cmd)
