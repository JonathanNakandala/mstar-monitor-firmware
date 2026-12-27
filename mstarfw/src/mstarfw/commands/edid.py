"""`mstarfw edid`: find, decode, dump and read EDID blocks. Offline, read only on firmware; `dump` writes new files only.

* `edid IMAGE` (alias of `edid list IMAGE`): the EDID blocks found in an image (the inflated application, and the
  input chip partition 010F on the listed KTC, GP27U and Dough images; Secure R2, key partitions and the boot/PM area are
  never read, see `image/edidscan.py`).
* `edid dump IMAGE --index N`: write block N (base plus extensions) as a standard binary EDID file. Never overwrites, never
  writes into a tracked or non-ignored repository path; the default folder is `<repo>/.mstarfw/edid/` (git-ignored).
* `edid read FILE.bin`: decode a standalone EDID file with every checksum checked; truncated or invalid files are an input error.
* `edid read FILE.bin --share OUT.bin`: a copy without serial numbers and the like, see `commands/_edid_share.py`.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import typer
import typer.core

from mstarfw.commands._adapt import report_command
from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.commands._edid_report import fill
from mstarfw.commands._edid_share import share_report
from mstarfw.core.errors import MstarfwError, RefusedError
from mstarfw.formats import edid, edid_full
from mstarfw.image import edidscan
from mstarfw.image import identify as ident_mod
from mstarfw.image import library
from mstarfw.report import Report


class _ListByDefault(typer.core.TyperGroup):
    """`mstarfw edid IMAGE` keeps working: a first argument that is not a sub-command means `edid list`."""

    def resolve_command(self, ctx, args):
        if args and args[0] not in self.commands and args[0] not in ("--help", "-h"):
            args = ["list", *args]
        return super().resolve_command(ctx, args)


edid_app = typer.Typer(help="Find, decode, dump and read EDID blocks (list is the default).", cls=_ListByDefault, no_args_is_help=False)


def scan(path: Path, member: str | None, raw: bool) -> tuple[edidscan.Plan, list[edidscan.Hit]]:
    data = ident_mod.read_firmware(path, member)
    p = edidscan.raw_plan(data) if raw else edidscan.plan(data)
    found = edidscan.hits(p)
    n = 0
    for h in found:
        if h.edid.checksum_ok:
            h.edid.index, n = n, n + 1
    return p, found


@report_command("edid")
def list_cmd(path: Path = typer.Argument(..., help="firmware image or ZIP"), member: str = typer.Option(None, help="member of a ZIP"),
             as_json: bool = typer.Option(False, "--json"),
             every: bool = typer.Option(False, "--all", help="one line per block instead of one per distinct EDID"),
             raw: bool = typer.Option(False, "--raw", help="scan the whole file as stored, not only the application; the boot area and protected partitions are left out")) -> None:
    """List the EDID blocks in a firmware image: index, region, manufacturer, product, week/year, model name, first timing, extensions.

    Access: reads files only.
    """
    try:
        p, found = scan(path, member, raw)
    except (MstarfwError, OSError) as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2)
    rows = [e.edid.as_dict() for e in found if e.edid.checksum_ok] if every else edid.summary([h.edid for h in found])
    bad = sum(not h.edid.checksum_ok for h in found)
    if as_json:
        scanned = {"mode": p.mode, "regions": [r.name for r in p.regions], "skipped": p.skipped}
        typer.echo(json.dumps({"blocks": len(found), "bad_checksum": bad, "edids": rows, "scan": scanned}, indent=1))
        return
    typer.echo(f"{path}: {len(found)} EDID header matches, {bad} with a bad checksum (false matches, not shown); scan: {p.mode}")
    if p.skipped:
        typer.echo(f"  not read: {p.skipped_text()}")
    for r in rows:
        mode = r["timings"][0]["mode"] if r["timings"] else "-"
        n = f"x{r['count']} " if "count" in r else ""
        at = r["offsets"][0] if "offsets" in r else r["offset"]
        idx = r["indexes"] if "indexes" in r else [r.get("index")]
        typer.echo(f"  #{','.join(str(i) for i in idx[:6])} {n}{r['manufacturer']} {r['product']} week {r['week']} {r['year']} v{r['version']} "
                   f"{r['size_cm'][0]}x{r['size_cm'][1]} cm name {r['name'] or '-'} serial {r['serial_class']['class']} {mode} ext {r['extensions']} "
                   f"@ {r.get('region', '')} {at:#x}")


# ---- dump -----------------------------------------------------------------------------------------------------------


def _git(args: list[str], cwd: Path) -> int:
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, timeout=20).returncode
    except (OSError, subprocess.SubprocessError):
        return 128


def refuse_unsafe_target(target: Path) -> None:
    """A dump never goes to a tracked file or to a repository path that git does not ignore (EDIDs may carry serials)."""
    p = target.resolve()
    here = p.parent if p.parent.exists() else next(q for q in p.parents if q.exists())
    if _git(["rev-parse", "--show-toplevel"], here) != 0:
        return  # outside any work tree
    if _git(["ls-files", "--error-unmatch", str(p)], here) == 0:
        raise RefusedError(f"{p} is a tracked file; EDID dumps never go to tracked paths")
    if _git(["check-ignore", "-q", str(p)], here) != 0:
        raise RefusedError(f"{p} is inside a git work tree and not ignored; use the default folder (.mstarfw/edid) or a git-ignored path")


def write_new(path: Path, data: bytes, force: bool) -> dict:
    refuse_unsafe_target(path)
    if path.exists() and not force:
        raise RefusedError(f"{path} exists; pass --force to overwrite")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {"path": str(path), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


@edid_app.command("dump")
def dump_cmd(image: Path = typer.Argument(..., help="firmware image or ZIP"),
             index: int = typer.Option(..., "--index", help="block number as shown by `edid list` (checksum-valid blocks, scan order)"),
             output: Path = typer.Option(None, "-o", "--output", help="output .bin (default: <repo>/.mstarfw/edid/<image>_<index>.bin)"),
             split: bool = typer.Option(False, "--split", help="one file per block: FILE.base.bin, FILE.ext1.bin, ..."),
             force: bool = typer.Option(False, "--force", help="overwrite an existing file"),
             member: str = typer.Option(None, help="member of a ZIP"), raw: bool = typer.Option(False, "--raw", help="scan the whole file as stored; the boot area and protected partitions are left out"),
             fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Write EDID block INDEX of IMAGE as a standard binary EDID file (128 bytes, or 256+ with extensions).

    Access: reads files; writes the EDID block to a .bin file (by default under .mstarfw/edid/ in the repository).
    """
    with handled(as_json or fmt == "json"):
        _, found = scan(image, member, raw)
        pick = [h for h in found if h.edid.index == index]
        if not pick:
            raise MstarfwError(f"no EDID with index {index}: {sum(h.edid.checksum_ok for h in found)} valid blocks (0..n-1) in {image}")
        h = pick[0]
        if not h.complete:
            raise MstarfwError(f"EDID {index} announces {h.edid.extensions} extension(s) but its region ends after {len(h.blob)} of {h.edid.length} bytes")
        dec = edid_full.decode(h.blob)
        stem = f"{image.stem}_{index:03d}_{h.edid.manufacturer}{h.edid.product:04x}"
        target = output if output is not None else library.find_repo() / ".mstarfw" / "edid" / f"{stem}.bin"
        files = []
        if split:
            for k in range(1 + h.edid.extensions):
                name = target.with_name(f"{target.stem}.{'base' if k == 0 else f'ext{k}'}.bin")
                files.append({"block": k, **write_new(name, h.blob[128 * k : 128 * (k + 1)], force)})
        else:
            files.append({"block": "all", **write_new(target, h.blob, force)})
        rep = Report("edid dump", f"EDID #{index} of {image.name}: {len(h.blob)} bytes written to {files[0]['path']}", subject=str(image))
        rep.notes.append("output holds the EDID bytes as found in the firmware (serial fields included): keep it in a git-ignored folder")
        fill(rep, dec)
        rep.data.update({"index": index, "region": h.region, "offset": h.edid.offset, "files": files})
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@edid_app.command("read")
def read_cmd(file: Path = typer.Argument(..., help="binary EDID file"),
             share: Path = typer.Option(None, "--share", metavar="FILE", help="write a copy for other people to this file, without serial numbers, container id, free texts and the week of making; "
                                                             "an EDID with a part that the tool does not know is refused"),
             force: bool = typer.Option(False, "--force", help="with --share: overwrite an existing file"), fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET,
             no_color: bool = NO_COLOR) -> None:
    """Decode a standalone binary EDID file and check every block checksum; truncated or invalid files are an input error (exit 3).

    Access: reads files; with --share it writes the copy.
    """
    if force and share is None:
        raise typer.BadParameter("only goes with --share", param_hint="--force")
    if share is not None:
        with handled(as_json or fmt == "json"):
            rep = share_report(file, share, out, force, refuse_unsafe_target)
        emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)
    with handled(as_json or fmt == "json"):
        try:
            d = edid_full.read_file(file.read_bytes())
        except edid_full.EdidFileError as e:
            raise MstarfwError(f"{file}: {e}") from e
        rep = Report("edid read", f"{file.name}: EDID {d['version']} {d['manufacturer']} {d['product']} {d['name'] or ''} ({d['length']} bytes)".replace("  ", " "),
                     subject=str(file))
        if d["trailing_bytes"]:
            rep.add("warn", "trailing-bytes", f"{d['trailing_bytes']} byte(s) after the last announced block", "[C]")
        fill(rep, d)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    edid_app.command("list")(list_cmd)
    app.add_typer(edid_app, name="edid")
