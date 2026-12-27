"""`mstarfw build run|init`: assemble an image from a `mstarfw.build/1` manifest (computed fields, author payloads, sealed regions copied from the base image).

Writes NEW files only. Never signs and never alters a signature: the signature tail is a sealed region carried unchanged and
reported stale when anything in its signed range changed. The report shows offsets, lengths and 16-hex hashes, never sealed bytes.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer

from mstarfw.build import assemble as asm
from mstarfw.build import manifest as man
from mstarfw.build import sealed
from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled, write_new
from mstarfw.image import emulator_only
from mstarfw.image import identify as ident_mod
from mstarfw.report import Report, Table

build_app = typer.Typer(help="Assemble an image from a build manifest (mstarfw.build/1). Writes new files only; never signs or alters a signature.", no_args_is_help=True)


def _report(doc: dict, b: asm.Built, dest: Path | None) -> Report:
    ok = not b.problems
    rep = Report("build", f"{doc['name']}: " + ("image assembled" if ok else "NOT written, " + f"{len(b.problems)} problem(s)"), subject=str(dest or ""))
    for m in b.problems:
        rep.add("fail", "build-" + m.split(":")[0].lower().replace(" ", "-"), m, "[C]")
    rep.notes += b.notes
    if not b.info:
        return rep
    i = b.info
    rep.section("Fields (stored in the placed regions -> computed)").tables.append(
        Table(["field", "offset", "old", "new", "changed"], [[f["field"], f"{f['offset']:#x}", f["old"], f["new"], "yes" if f["changed"] else ""] for f in i["fields"]]))
    rep.section("Payload slots").tables.append(Table(["region", "start", "slot", "sha256_16"], [[s["region"], s["start"], f"{s['slot']:#x}", s["sha256_16"]] for s in i["slots"]]))
    rep.section("Sealed regions (by hash)").tables.append(Table(["id", "start", "length", "sha256_16"], [[s["id"], s["start"], s["length"], s["sha256_16"]] for s in i["sealed"]]))
    for s in i["signature"]:
        rep.add("warn" if s["status"].startswith("stale") else "info", "build-signature", f"signature {s['carried']} in {s['region']} (signed range {s['signed_range'][0]}..{s['signed_range'][1]}): {s['status']}; carried, never recomputed", "[C]")
    fp = i["footprint"]
    rep.section("Footprint").text = f"{fp['sectors']} changed 4 KiB sector(s) against the base: {', '.join(fp['offsets'][:16])}" + (" ..." if fp["sectors"] > 16 else "")
    if ok:
        rep.add("ok", "build-ok", f"built {i['size']:#x} bytes, sha256 {i['output_sha256']}; invariants {json.dumps(i['invariants'])}", "[C]")
    rep.data = {**i, "written": bool(dest) and ok}
    return rep


@build_app.command("run")
def run_cmd(manifest: Path = typer.Argument(..., help="build.manifest.json"), output: Optional[Path] = typer.Argument(None, help="the NEW image file to write (omit for a dry run)"),
            base: Optional[Path] = typer.Option(None, "--base", help="the base image (payloads from `base`, sealed regions, footprint, relocation and signature checks)"),
            no_base: bool = typer.Option(False, "--no-base", help="build without a base image: footprint, signature, relocation and protected-domain checks are NOT done; refused when the manifest has sealed regions, which only the base image has"),
            member: Optional[str] = typer.Option(None, help="member of a ZIP base"),
            fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Assemble the image, check the invariants and the manifest's `expect`; write OUTPUT (never over a file) only when everything holds.

    Access: reads files; writes a new image to OUTPUT; without OUTPUT it is a dry run. Flashes nothing.
    """
    with handled(as_json or fmt == "json"):
        doc = man.load(manifest)
        data = ident_mod.read_firmware(base, member) if base else None
        b = asm.assemble(doc, sealed.FromBase(data), base=data, no_base=no_base, manifest_dir=manifest.parent)
        if output is not None and not b.problems:
            write_new(output, b.data)
    rep = _report(doc, b, output)
    if b.data and not b.problems:
        if data is not None:
            emulator_only.mark(rep, data, b.data)
        elif doc.get(emulator_only.KEY):  # built without the original: what the manifest says about it
            rep.add("info", "emulator-only", doc[emulator_only.KEY], "[C]")
            rep.data[emulator_only.KEY] = doc[emulator_only.KEY]
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@build_app.command("init")
def init_cmd(image: Path = typer.Argument(..., help="an image to describe"), output: Path = typer.Argument(..., help="the NEW manifest file"),
             name: Optional[str] = typer.Option(None, help="manifest name (default: the file name)"), member: Optional[str] = typer.Option(None, help="member of a ZIP"),
             fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Write the stock manifest of an image: regions by kind, sealed ones by hash, payloads and sealed regions taken from the base when it is built.

    Access: reads files; writes a new manifest file to OUTPUT.
    """
    with handled(as_json or fmt == "json"):
        data = ident_mod.read_firmware(image, member)
        doc = man.from_image(data, name or image.stem)
        write_new(output, (json.dumps(doc, indent=1) + "\n").encode())
    rep = Report("build init", f"manifest {output} written: {len(doc['sealed'])} sealed, {len(doc['payload'])} payload, {len(doc['computed'])} computed region(s)", subject=str(image))
    rep.data = {"manifest": str(output), "base_sha256": man.base_sha256(doc), "sealed": [{k: s[k] for k in ("id", "start", "length")} for s in doc["sealed"]]}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.add_typer(build_app, name="build")
