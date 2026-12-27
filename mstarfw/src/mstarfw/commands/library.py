"""`mstarfw library`: the firmware library catalogue (hash, identify, look up, verify) and, in library_tree.py, the organised copy tree and monitor tracker.

Never moves or edits firmware. Only `scan --write`, `add --write`, `organise --write` and `monitors --write` write anything (catalogue, copies, generated docs).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.image import libtree, monitors
from mstarfw.image import library as lib
from mstarfw.report import Report, Section, Table

library_app = typer.Typer(help="Firmware library: catalogue by SHA-256, copy into the organised tree, track monitors. Never moves or deletes firmware.",
                          no_args_is_help=True)

REPO = typer.Option(None, "--repo", help="repository root (default: found from the current folder)")
CATALOG = typer.Option(None, "--catalog", help="catalogue file (default: <repo>/firmware-library/catalog.json)")


def _paths(repo: Optional[Path], catalog: Optional[Path]) -> tuple[Path, Path]:
    r = (repo or lib.find_repo()).resolve()
    return r, (catalog or r / lib.LIB_DIR / lib.CATALOG_NAME)


def _row(r: dict) -> list:
    loc = lib.primary_location(r) or {"path": "(no copy here)"}
    return [r["sha256"][:12], r["size"], r["kind"], r.get("family") or "", r.get("model") or ", ".join(r.get("models", [])),
            r.get("version") or "", r.get("build_date") or "", r["name"], loc["path"]]


COLS = ["sha256", "size", "kind", "family", "model", "version", "built", "name", "path"]


def _table_report(command: str, title: str, recs: list[dict]) -> Report:
    rep = Report(command, title, subject="firmware library")
    rep.sections.append(Section("images", tables=[Table(COLS, [_row(r) for r in recs])]))
    rep.data = {"count": len(recs), "images": [{k: r.get(k) for k in ("sha256", "size", "kind", "family", "model", "version", "name")} for r in recs]}
    return rep


@library_app.command("scan")
def scan_cmd(paths: list[Path] = typer.Argument(None, help="files or folders; default: every root in firmware-library/sources.json"),
             write: bool = typer.Option(False, "--write", help="update the catalogue (default: dry run, nothing is written)"),
             deep: bool = typer.Option(False, "--deep", help="also rebuild every MStar image to check it is reproduced byte-identical (slow)"),
             markdown: bool = typer.Option(False, "--markdown", help="with --write: also regenerate CATALOG.md"),
             repo: Optional[Path] = REPO, catalog: Optional[Path] = CATALOG, fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT,
             quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Hash and identify files into the catalogue. Dry run unless --write.

    Access: reads files; writes the catalogue only with --write.
    """
    with handled(as_json or fmt == "json"):
        r, cpath = _paths(repo, catalog)
        cat = lib.Catalog.load(cpath)
        before = cat.dumps()
        old = {r["sha256"]: json.dumps(r, sort_keys=True) for r in json.loads(before)["images"]}
        res = lib.scan(cat, r, [p.resolve() if not p.is_symlink() else p for p in paths] if paths else None, deep=deep)
        changed = cat.dumps() != before
        added = sorted(k for k in cat.records if k not in old)
        updated = sorted(k for k in cat.records if k in old and json.dumps(cat.records[k], sort_keys=True) != old[k])
        if write and changed:
            cat.save(cpath)
        if write and markdown:
            cpath.with_name("CATALOG.md").write_text(lib.render_markdown(cat), encoding="utf-8")
    rep = Report("library scan", f"{len(cat.records)} records ({len(added)} new, {len(updated)} changed)"
                 + ("" if write else "; dry run, catalogue not written"), subject=str(cpath))
    for sha in added:
        rec = cat.records[sha]
        rep.add("info", "added", f"{rec['name']} ({rec['kind']}, {rec.get('family')})", "[C]", sha[:12])
    for path, why in res.skipped:
        rep.add("info", "skipped", f"{path}: {why}", "[C]")
    for sha, ps in res.duplicates:
        rep.add("info", "duplicate", f"same bytes in {len(ps)} places: " + "; ".join(ps), "[C]", sha[:12])
    for path, msg in res.errors:
        rep.add("warn", "error", msg, "[C]", path)
    for e in lib.check_catalog(cat):
        rep.add("warn", "catalog", e, "[C]")
    rep.data = {"records": len(cat.records), "added": added, "updated": updated, "written": bool(write and changed),
                "duplicates": [{"sha256": s, "paths": p} for s, p in res.duplicates], "errors": [{"path": p, "message": m} for p, m in res.errors]}
    rep.result = "result: " + ("catalogue written" if write and changed else "catalogue unchanged" if write else "dry run")
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@library_app.command("list")
def list_cmd(kind: Optional[str] = typer.Option(None, "--kind", help="only records of this kind"), repo: Optional[Path] = REPO, catalog: Optional[Path] = CATALOG,
             fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """List every catalogued image.

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        _, cpath = _paths(repo, catalog)
        recs = lib.Catalog.load(cpath).find(kind=kind)
    emit(_table_report("library list", f"{len(recs)} images", recs), fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@library_app.command("show")
def show_cmd(prefix: str = typer.Argument(..., help="SHA-256 or any unique prefix of 4+ hex characters"), repo: Optional[Path] = REPO,
             catalog: Optional[Path] = CATALOG, fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET,
             no_color: bool = NO_COLOR) -> None:
    """Show one record, found by hash prefix (like git).

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        _, cpath = _paths(repo, catalog)
        cat = lib.Catalog.load(cpath)
        r = cat.resolve(prefix)
    rep = Report("library show", f"{r['name']}: sha256 {r['sha256']}", subject=r["sha256"])
    simple = [[k, r[k]] for k in ("sha256", "sha1", "md5", "size", "kind", "family", "vendor", "model", "models", "version", "version_source",
                                  "build_date", "parent", "children", "flash_size") if r.get(k) not in (None, [], "")]
    for k in ("library", "trailer_tag", "boot", "checks", "signature_tail", "provenance"):
        if r.get(k):
            simple.append([k, ", ".join(f"{a}={b}" for a, b in r[k].items())])
    rep.section("identity").tables.append(Table(["field", "value"], simple))
    rep.section("locations").tables.append(Table(["path", "primary", "member of"], [
        [x["path"] + (f"::{x['member']}" if x.get("member") else ""), x.get("primary", False), (x.get("member_of") or "")[:12]] for x in r["locations"]]))
    if r.get("partitions"):
        rep.section("partitions").tables.append(Table(["id", "size", "opaque", "hash status"], [
            [p["id"], p["size"], p.get("opaque", False), p.get("hash_status", "")] for p in r["partitions"]]))
    rep.data = {"image": r}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@library_app.command("find")
def find_cmd(sha256: Optional[str] = typer.Option(None, "--sha256", help="hash prefix"),
             version: Optional[str] = typer.Option(None, "--version", help="part of the version (substring)"),
             model: Optional[str] = typer.Option(None, "--model", help="part of the model name (substring)"), family: Optional[str] = typer.Option(None, "--family",
             help="part of the family name (substring)"),
             repo: Optional[Path] = REPO, catalog: Optional[Path] = CATALOG, fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT,
             quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Find images by hash prefix, version, model or family (substring, case-insensitive). Exit 1 when nothing matches.

    Access: reads files only.
    """
    if not (sha256 or version or model or family):
        raise typer.BadParameter("give at least one of --sha256, --version, --model, --family")
    with handled(as_json or fmt == "json"):
        _, cpath = _paths(repo, catalog)
        recs = lib.Catalog.load(cpath).find(sha256=sha256, version=version, model=model, family=family)
    rep = _table_report("library find", f"{len(recs)} matching images", recs)
    if not recs:
        rep.add("warn", "no-match", "nothing in the catalogue matches", "[C]")
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@library_app.command("lookup")
def lookup_cmd(file: Path = typer.Argument(..., help="any file"), repo: Optional[Path] = REPO, catalog: Optional[Path] = CATALOG,
               fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Is this file in the catalogue (by hash)? If not, which known image is closest by model, version and family. Exit 1 if unknown.

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        _, cpath = _paths(repo, catalog)
        cat = lib.Catalog.load(cpath)
        h = lib.hash_file(file)
        hit = cat.by_any_hash(h)
        probe = None
        if hit is None:
            data = file.read_bytes() if h["size"] <= 64 << 20 else b""
            probe = {**h, **(lib.describe_blob(data, file.name) if data else {})}
    rep = Report("library lookup", f"{file.name}: sha256 {h['sha256']}", subject=str(file))
    if hit:
        rep.add("ok", "known", f"already in the catalogue as {hit['name']} ({hit['kind']}, version {hit.get('version') or '-'})", "[C]", hit["sha256"][:12])
        rep.data = {"known": True, "sha256": h["sha256"], "match": hit["sha256"]}
    else:
        rep.add("warn", "unknown", "not in the catalogue (no hash match)", "[C]")
        near = cat.closest(probe or {})[:5]
        if near:
            rep.section("closest known images").tables.append(Table(["score", "sha256", "name", "version", "shared"], [
                [s, r["sha256"][:12], r["name"], r.get("version") or "", ", ".join(w)] for s, r, w in near]))
        rep.data = {"known": False, "sha256": h["sha256"], "identified_as": {k: probe.get(k) for k in ("family", "kind", "model", "version")},
                    "closest": [{"sha256": r["sha256"], "score": s, "shared": w} for s, r, w in near]}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@library_app.command("verify")
def verify_cmd(repo: Optional[Path] = REPO, catalog: Optional[Path] = CATALOG, fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT,
               quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Re-hash every file at its recorded location (or its library location once moved). Exit 1 on missing or changed files.

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        r, cpath = _paths(repo, catalog)
        cat = lib.Catalog.load(cpath)
        checks = lib.verify(cat, r)
        try:  # sha256_file of versions that declare one (absent manual file: nothing to check)
            fchecks = monitors.verify_fields(r, cat, libtree.load_manual(r))
        except lib.LibraryError:
            fchecks = []
    n = {s: sum(c.state == s for c in checks) for s in ("ok", "missing", "changed", "skipped")}
    rep = Report("library verify", f"{n['ok']} ok, {n['missing']} missing, {n['changed']} changed, {n['skipped']} skipped", subject=str(cpath))
    for c in checks:
        if c.state in ("missing", "changed"):
            rep.add("warn" if c.state == "missing" else "fail", c.state, f"{c.name}: {c.detail}", "[C]", c.path)
    for mon, sha12, state, detail in fchecks:
        if state in ("changed", "unrecorded"):
            rep.add("fail" if state == "changed" else "warn", f"sha256-file-{state}", f"{mon} {sha12}: {detail}", "[C]", mon)
    rep.section("locations").tables.append(Table(["sha256", "state", "path", "read at"], [[c.sha256[:12], c.state, c.path, c.where] for c in checks]))
    rep.data = {"counts": n, "locations": [{"sha256": c.sha256, "path": c.path, "state": c.state} for c in checks]}
    if fchecks:
        rep.data["sha256_file"] = [{"monitor": m, "version": v, "state": st} for m, v, st, _ in fchecks]
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@library_app.command("add")
def add_cmd(file: Path = typer.Argument(..., help="the firmware file to catalogue"), source: str = typer.Option(..., "--source", help="where it came from"),
            note: Optional[str] = typer.Option(None, "--note", help="free text kept in the record"), vendor: Optional[str] = typer.Option(None, "--vendor",
            help="monitor vendor name"),
            model: Optional[str] = typer.Option(None, "--model", help="monitor model name"), version: Optional[str] = typer.Option(None, "--version",
            help="firmware version"),
            obtained: str = typer.Option("vendor-package", "--obtained", help="vendor-package, own-device-read, third-party-archive, extracted-from-package"),
            url: Optional[str] = typer.Option(None, "--url", help="download address"), write: bool = typer.Option(False, "--write",
            help="update the catalogue (default: dry run)"),
            repo: Optional[Path] = REPO, catalog: Optional[Path] = CATALOG, fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT,
            quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Catalogue one file with explicit provenance (hash + identify; the file is not copied or moved).

    Access: reads files; writes the catalogue only with --write.
    """
    with handled(as_json or fmt == "json"):
        r, cpath = _paths(repo, catalog)
        cat = lib.Catalog.load(cpath)
        sha = lib.add_file(cat, r, file.absolute(), source=source, note=note, vendor=vendor, model=model, version=version, obtained=obtained, url=url)
        if write:
            cat.save(cpath)
        rec = cat.records[sha]
    rep = Report("library add", f"{rec['name']}: sha256 {sha}" + ("" if write else " (dry run, catalogue not written)"), subject=str(file))
    rep.add("info", "recorded", f"{rec['kind']}, {rec.get('family')}, model {rec.get('model') or '-'}, version {rec.get('version') or '-'}", "[C]", sha[:12])
    rep.data = {"sha256": sha, "written": write}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    from mstarfw.commands.library_tree import add_tree_commands

    add_tree_commands(library_app)
    app.add_typer(library_app, name="library")
