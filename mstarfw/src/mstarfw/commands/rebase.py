"""`mstarfw rebase RECIPE --new-base IMG`: re-run a recipe (patch file or build manifest) against a new base image.

Writes NEW files only and only on request: the rebase report (`--report-file`, `mstarfw.rebase-report/1`) and the new
recipe (`--new-recipe`, written only when every row is `unchanged-location` or `moved` and every gate passed). Offline: reads the
recipe and images, contacts nothing, prints offsets, classes and hashes, never image bytes. Exit codes: 0 new recipe possible,
1 stopped (changed-context, missing or a failed layout or protected gate), 3 refused (family or image kind) or an input error.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Optional

import typer

from mstarfw.build import rebase as rb
from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled, write_new
from mstarfw.core.errors import FormatError
from mstarfw.image import anchor as anchor_mod
from mstarfw.image import identify as ident_mod
from mstarfw.image import patchfile
from mstarfw.report import Report, Table


def to_report(doc: dict) -> Report:
    c = doc["counts"]
    rep = Report("rebase", f"{doc['recipe']['name']}: {doc['outcome']} ({c['unchanged-location']} unchanged, {c['moved']} moved, "
                           f"{c['changed-context']} changed-context, {c['missing']} missing); rebase_id {doc['rebase_id'][:16]}", subject=doc["new_base"]["sha256_image"] or "")
    for g in doc["gates"]:
        rep.add("ok" if g["status"] == "pass" else "fail", f"rebase-gate-{g['id']}", f"{g['id']}: {g['detail']}", "[C]")
    for r in doc["patches"]:
        if r["class"] in ("changed-context", "missing"):
            rep.add("fail", "rebase-row", f"{r['id']} ({r['target']}) is {r['class']} (old {r['old_offset']})", "[C]")
    if doc["patches"]:
        rep.section("Rows").tables.append(Table(["id", "target", "old", "new", "delta", "class", "anchor", "protected"],
            [[r["id"], r["target"], r["old_offset"] or "", r["new_offset"] or "", "" if r["delta"] is None else str(r["delta"]), r["class"], r["anchor"]["kind"], r["protected"]]
             for r in doc["patches"]]))
    rep.notes += doc["unknowns"]
    rep.data = doc
    return rep


def rebase_cmd(recipe: Path = typer.Argument(..., help="a patch file (.toml) or a build manifest (.json)"),
               new_base: Path = typer.Option(..., "--new-base", help="the new base image (library entry)"),
               new_family_id: Optional[str] = typer.Option(None, "--new-family-id", help="library family_id of the new base (required when the recipe names one)"),
               new_version: Optional[str] = typer.Option(None, "--new-version", help="library version of the new base"),
               new_library_id: Optional[str] = typer.Option(None, "--new-library-id", help="library id of the new base"),
               new_image_kind: Optional[str] = typer.Option(None, "--new-image-kind", help="full-dump or update-image (default: inferred from the size for a manifest)"),
               old_base: Optional[Path] = typer.Option(None, "--old-base", help="the image the recipe was made for (optional: gives old context windows and the old signature family)"),
               new_recipe: Optional[Path] = typer.Option(None, "--new-recipe", help="write the rebased recipe to this NEW file (only when every row is unchanged-location or moved)"),
               report_file: Optional[Path] = typer.Option(None, "--report-file", help="write the mstarfw.rebase-report/1 JSON to this NEW file"),
               threshold: float = typer.Option(anchor_mod.DEFAULT_THRESHOLD, "--anchor-threshold", help="shape-anchor score floor"),
               member: Optional[str] = typer.Option(None, help="member of a ZIP image"),
               fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Classify every edit or region of RECIPE against NEW_BASE (unchanged-location, moved, changed-context, missing), run the family, image-kind, layout and protected gates, and write a new recipe only if all is clean.

    Access: reads files; writes only with --new-recipe or --report-file.
    """
    with handled(as_json or fmt == "json"):
        if new_image_kind not in (None, *rb.IMAGE_KINDS):
            raise FormatError(f"--new-image-kind: one of {', '.join(rb.IMAGE_KINDS)}")
        raw = recipe.read_bytes()
        rsha = hashlib.sha256(raw).hexdigest()
        new_data = ident_mod.read_firmware(new_base, member)
        old_data = ident_mod.read_firmware(old_base, member) if old_base else None
        meta = rb.BaseMeta(version=new_version, library_id=new_library_id, image_kind=new_image_kind, family_id=new_family_id)
        fname = new_recipe.name if new_recipe else ""
        if recipe.suffix.lower() == ".json":
            import json

            result = rb.rebase_manifest(json.loads(raw.decode("utf-8")), new_data, recipe_sha256=rsha, recipe_file=fname, new_meta=meta, old_data=old_data)
        else:
            result = rb.rebase_patch(patchfile.parse(raw.decode("utf-8"), recipe.name), new_data, recipe_sha256=rsha, recipe_file=fname, new_meta=meta,
                                     old_data=old_data, threshold=threshold)
        if report_file is not None:
            write_new(report_file, rb.render_json(result.report).encode("utf-8"))
        if new_recipe is not None and result.recipe_text is not None:
            write_new(new_recipe, result.recipe_text.encode("utf-8"))
    emit(to_report(result.report), fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color, exit_code=result.exit_code)


def register(app: typer.Typer) -> None:
    app.command("rebase")(rebase_cmd)
