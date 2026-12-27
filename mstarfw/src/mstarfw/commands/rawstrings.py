"""`mstarfw rawstrings`: printable strings of a firmware image YOU supplied, read only from regions the classification allows.

    mstarfw rawstrings IMAGE|SHA-PREFIX [--min N] [--region R ...] [--enc ascii,utf8,utf16le] [--as text|json|tsv] [-o OUT] [--grep RE]
    mstarfw rawstrings diff A B [--by-region]            strings present in one image and absent in the other
    mstarfw rawstrings diff --versions MONITOR           first and last library version each string appears in

The allowed-range list is computed first from `mstarfw.classification` and `mstarfw.protected`; only those ranges reach the scanner
(see `mstarfw.image.rawstrings`). Protected, provisional and unknown regions, the boot area, PM key window, Secure R2 and the HDCP key
partitions are listed as skipped (name, offset, length) and never read. There is no option to read them. The output holds firmware
text, so it goes to the git-ignored `.mstarfw/strings/` by default and is never written to a tracked or non-ignored path or over a file.
`--record FILE` writes a small `.cmd` record (command line, input hash from the catalogue, output hash) that is safe to commit.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import List, Optional

import typer

from mstarfw import __version__ as _VERSION  # noqa: N812
from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.core.errors import MstarfwError, RefusedError
from mstarfw.image import library as lib
from mstarfw.image import rawstrings as rs
from mstarfw.report import Report, Table

CONTENT_FORMATS = ("text", "json", "tsv")
KINDS = ("firmware-image", "full-flash-dump")


# ---- input resolution -------------------------------------------------------------------------------------------


def _catalog(repo: Path) -> lib.Catalog:
    return lib.Catalog.load(repo / lib.LIB_DIR / lib.CATALOG_NAME)


def _record_path(repo: Path, rec: dict) -> Path | None:
    for loc in rec.get("locations", []):
        if loc.get("member"):
            continue
        p = repo / loc["path"]
        if p.is_file():
            return p
    return None


def resolve_input(arg: str, repo: Path) -> tuple[Path, str | None]:
    """(file, catalogue sha256 or None). A file path wins; otherwise a hex prefix of 4+ characters is looked up in the catalogue."""
    p = Path(arg)
    sha = None
    cat = None
    if p.is_file():
        cat = _catalog(repo)
        here = p.resolve()
        for r in cat.records.values():  # location paths only: the file is not hashed
            if any(not loc.get("member") and (repo / loc["path"]).resolve() == here for loc in r.get("locations", [])):
                sha = r["sha256"]
                break
        return p, sha
    if re.fullmatch(r"[0-9a-fA-F]{4,64}", arg):
        rec = _catalog(repo).resolve(arg)
        got = _record_path(repo, rec)
        if got is None:
            raise MstarfwError(f"{rec['sha256'][:12]} is in the catalogue but no file is present on this machine: add it with `mstarfw library add` (bring your own firmware)")
        return got, rec["sha256"]
    raise MstarfwError(f"{arg}: not a file and not a hex SHA-256 prefix")


# ---- output guard (the `edid dump` guard) -----------------------------------------------------------------------


def _git(args: list[str], cwd: Path) -> int:
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, timeout=20).returncode
    except (OSError, subprocess.SubprocessError):
        return 128


def refuse_unsafe_target(target: Path) -> None:
    """Strings never go to a tracked file, to a repository path that git does not ignore, or over an existing file."""
    p = target.resolve()
    if p.exists():
        raise RefusedError(f"{p} exists; rawstrings never overwrites")
    here = p.parent if p.parent.exists() else next(q for q in p.parents if q.exists())
    if _git(["rev-parse", "--show-toplevel"], here) != 0:
        return  # outside any work tree
    if _git(["ls-files", "--error-unmatch", str(p)], here) == 0:
        raise RefusedError(f"{p} is a tracked file; firmware strings never go to tracked paths")
    if _git(["check-ignore", "-q", str(p)], here) != 0:
        raise RefusedError(f"{p} is inside a git work tree and not ignored; use the default folder (.mstarfw/strings) or a git-ignored path")


def write_new(path: Path, text: str) -> dict:
    refuse_unsafe_target(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    with open(path, "xb") as fh:  # exclusive create: never overwrites, even in a race
        fh.write(data)
    return {"path": str(path), "bytes": len(data), "lines": text.count("\n"), "sha256_16": hashlib.sha256(data).hexdigest()[:16]}


def _write_record(path: Path, rec: dict) -> None:
    """The `.cmd` record is meant to be committed: new file only (never overwritten), anywhere that is not a tracked file."""
    if path.exists():
        raise RefusedError(f"{path} exists; never overwritten")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "xb") as fh:
        fh.write((json.dumps(rec, indent=1) + "\n").encode("utf-8"))


# ---- helpers ---------------------------------------------------------------------------------------------------


def _encs(text: str) -> tuple[str, ...]:
    got = tuple(x.strip().lower().replace("-", "") for x in text.split(",") if x.strip())
    bad = [x for x in got if x not in rs.ENCODINGS]
    if bad or not got:
        raise typer.BadParameter(f"--enc must be a list of {', '.join(rs.ENCODINGS)}", param_hint="--enc")
    return got


def _grep(pattern: str | None) -> re.Pattern | None:
    try:
        return re.compile(pattern) if pattern else None
    except re.error as e:
        raise typer.BadParameter(f"not a regular expression: {e}", param_hint="--grep") from e


def _skipped_table(plan: rs.Plan) -> Table:
    return Table(["region", "start", "length", "reason"], [[s["region"], f"{s['start']:#x}", s["length"], s["reason"]] for s in plan.skipped],
                 caption="skipped regions (never read): name, offset and length only")


def _allowed_table(plan: rs.Plan) -> Table:
    return Table(["region", "start", "end", "kind"], [[s.name, f"{s.start:#x}", f"{s.end:#x}", s.kind] for s in plan.allowed], caption="regions that may be read")


def _out_path(repo: Path, stem: str, tag: str, fmt: str) -> Path:
    ext = {"text": "txt", "json": "json", "tsv": "tsv"}[fmt]
    return repo / ".mstarfw" / "strings" / f"{stem}{('.' + tag) if tag else ''}.{ext}"


def _command_line(parts: list[str]) -> str:
    return "mstarfw rawstrings " + " ".join(p if re.fullmatch(r"[\w./:=,+-]+", p) else repr(p) for p in parts)


def _deliver(rep: Report, text: str, fmt: str, output: Optional[Path], repo: Path, stem: str, tag: str, record: Optional[Path], cmdline: str,
             inputs: list[dict], regions_read: list[str], skipped: int) -> dict | None:
    if output is not None and str(output) == "-":
        typer.echo(text, nl=False)
        info = None
    else:
        target = output if output is not None else _out_path(repo, stem, tag, fmt)
        info = write_new(target, text)
        rep.notes.append(f"wrote {info['lines']} lines to {info['path']} (the maker's text: keep it out of git and do not publish it; `-o -` prints it instead of writing a file)")
    if record is not None:
        if info is None:
            raise typer.BadParameter("--record needs the strings in a file, not -o -", param_hint="--record")
        _write_record(record, {"schema": "mstarfw.rawstrings-cmd/1", "command": cmdline, "tool_version": _VERSION, "inputs": inputs,
                               "output": {"format": fmt, "lines": info["lines"], "bytes": info["bytes"], "sha256_16": info["sha256_16"]},
                               "regions_read": regions_read, "regions_skipped": skipped})
        rep.notes.append(f"recorded the command line in {record}")
    return info


def _scan_one(arg: str, repo: Path, *, family, allow_unclassified, regions, encs, minlen, grep) -> tuple[Path, str | None, rs.Plan, list[rs.Hit]]:
    path, sha = resolve_input(arg, repo)
    plan = rs.build_plan(path, family=family, sha256=sha, allow_unclassified=allow_unclassified, regions=regions)
    return path, sha, plan, rs.scan_path(path, plan, encs, minlen, grep)


# ---- the command -----------------------------------------------------------------------------------------------


def rawstrings(targets: List[str] = typer.Argument(..., help="IMAGE (file or library SHA-256 prefix), or `diff A B`, or `diff --versions MONITOR`"),
               min_len: Optional[int] = typer.Option(None, "--min", min=1, help="minimum characters (default 6 ascii, 4 utf8 and utf16le)"),
               region: Optional[List[str]] = typer.Option(None, "--region", "--partition", help="only this region: a partition id like 0110, or app, or head (repeatable)"),
               enc: str = typer.Option("ascii", "--enc", help="comma list of ascii, utf8, utf16le"),
               as_: str = typer.Option("text", "--as", help="format of the strings file: text, json or tsv"),
               output: Optional[Path] = typer.Option(None, "-o", "--output", help="strings file (a NEW git-ignored path; default <repo>/.mstarfw/strings/); `-` prints the strings to stdout"),
               no_dedup: bool = typer.Option(False, "--no-dedup", help="list every hit instead of folding identical strings"),
               grep: Optional[str] = typer.Option(None, "--grep", help="keep only strings matching this regular expression"),
               family: Optional[str] = typer.Option(None, "--family", help="treat an image that is not in the data as this family (its class records apply)"),
               allow_unclassified: bool = typer.Option(False, "--allow-unclassified", help="accepted for older scripts: an image that is not listed is read for exploration without it"),
               by_region: bool = typer.Option(False, "--by-region", help="diff: compare per region"),
               versions: Optional[str] = typer.Option(None, "--versions", help="diff: walk the library versions of this monitor (model or monitor name)"),
               list_regions: bool = typer.Option(False, "--list-regions", help="print the allowed and skipped regions and read nothing"),
               record: Optional[Path] = typer.Option(None, "--record", help="write a .cmd record (command line, input hash, output hash) to this NEW file"),
               repo: Optional[Path] = typer.Option(None, "--repo", help="repository root (default: found from the current folder)"),
               fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Printable strings of an image you supplied, from the regions the classification allows (never protected or unknown ones). Also: `rawstrings diff A B`, which writes its result to a file in the same way.

    Access: reads files; writes the strings to a new file (by default under .mstarfw/strings/ in the repository). With `-o -` or --list-regions it writes no strings file.
    """
    with handled(as_json or fmt == "json"):
        if as_ not in CONTENT_FORMATS:
            raise typer.BadParameter(f"--as must be one of {', '.join(CONTENT_FORMATS)}", param_hint="--as")
        encs, rx = _encs(enc), _grep(grep)
        root = (repo or lib.find_repo()).resolve()
        regions = list(region or []) or None
        kw = dict(family=family, allow_unclassified=allow_unclassified, regions=regions, encs=encs, minlen=min_len, grep=rx)
        argv = [*targets, *(["--min", str(min_len)] if min_len else []), *[x for r in (region or []) for x in ("--region", r)], "--enc", enc, "--as", as_,
                *(["--no-dedup"] if no_dedup else []), *(["--grep", grep] if grep else []), *(["--family", family] if family else []),
                *(["--allow-unclassified"] if allow_unclassified else []), *(["--by-region"] if by_region else []), *(["--versions", versions] if versions else [])]
        if targets[0] == "diff":
            rep = _diff(targets[1:], versions, by_region, as_, output, no_dedup, record, root, _command_line(argv), kw)
        elif len(targets) != 1:
            raise typer.BadParameter("give one IMAGE, or `diff A B`", param_hint="TARGETS")
        elif list_regions:
            path, sha = resolve_input(targets[0], root)
            plan = rs.build_plan(path, family=family, sha256=sha, allow_unclassified=allow_unclassified, regions=regions)
            rep = Report("rawstrings", "regions of the image that may and may not be read (nothing was read)", subject=path.name)
            rep.section("allowed", f"{len(plan.allowed)} span(s)").tables.append(_allowed_table(plan))
            rep.section("skipped", f"{len(plan.skipped)} region(s)").tables.append(_skipped_table(plan))
            rep.notes += plan.notes
            rep.data = {"schema": rs.SCHEMA, "family": plan.family, "basis": plan.basis, "allowed": [{"region": s.name, "start": s.start, "end": s.end} for s in plan.allowed],
                        "skipped": plan.skipped}
        else:
            path, sha, plan, hits = _scan_one(targets[0], root, **kw)
            rows = rs.undeduped(hits) if no_dedup else rs.dedup(hits)
            meta = {"image": {"name": path.name, "sha256_16": (sha or "")[:16] or None, "size": plan.size}, "family": plan.family, "basis": plan.basis,
                    "encodings": list(encs), "regions_read": [s.name for s in plan.allowed], "skipped": plan.skipped, "hits": len(hits), "strings": len(rows)}
            text = rs.render_strings(rows, as_, meta)
            rep = Report("rawstrings", f"{len(rows)} string(s) ({len(hits)} hit(s)) from {len(plan.allowed)} allowed span(s) of {path.name}", subject=path.name)
            stem = (sha or path.stem)[:12]
            info = _deliver(rep, text, as_, output, root, stem, "+".join(regions or []), record, _command_line(argv),
                            [{"name": path.name, "sha256_16": (sha or "")[:16] or None}], [s.name for s in plan.allowed], len(plan.skipped))
            rep.section("read", f"family {plan.family or 'none'} ({plan.basis})").tables.append(_allowed_table(plan))
            rep.section("skipped", f"{len(plan.skipped)} region(s) not read").tables.append(_skipped_table(plan))
            rep.notes += plan.notes
            rep.data = {**meta, "output": info}
            if not plan.allowed:
                rep.add("warn", "nothing-scanned", "no region of this image may be read, so nothing was scanned (unknown and protected regions stay closed)", "[C]")
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def _diff(args: list[str], versions: Optional[str], by_region: bool, as_: str, output: Optional[Path], no_dedup: bool, record: Optional[Path], root: Path,
          cmdline: str, kw: dict) -> Report:
    if versions:
        return _versions(versions, as_, output, record, root, cmdline, kw)
    if len(args) != 2:
        raise typer.BadParameter("`diff` needs two images, or --versions MONITOR", param_hint="TARGETS")
    pa, sa, plan_a, ha = _scan_one(args[0], root, **kw)
    pb, sb, plan_b, hb = _scan_one(args[1], root, **kw)
    d = rs.diff_sets(ha, hb, by_region)
    rows = [{"side": "only_in_a", **r} for r in rs.undeduped(d["only_in_a"])] + [{"side": "only_in_b", **r} for r in rs.undeduped(d["only_in_b"])]
    meta = {"a": {"name": pa.name, "sha256_16": (sa or "")[:16] or None}, "b": {"name": pb.name, "sha256_16": (sb or "")[:16] or None},
            "only_in_a": len(d["only_in_a"]), "only_in_b": len(d["only_in_b"]), "common": d["common"],
            "skipped_a": plan_a.skipped, "skipped_b": plan_b.skipped}
    if as_ == "json":
        text = json.dumps({"schema": rs.SCHEMA + "-diff", **meta, "strings": rows}, indent=1, ensure_ascii=False) + "\n"
    elif as_ == "tsv":
        text = "side\tregion\toffset\tenc\ttext\n" + "".join(f"{r['side']}\t{r['region']}\t{r['offset']:#x}\t{r['enc']}\t{rs._esc(r['text'])}\n" for r in rows)
    else:
        text = "".join(f"{'<' if r['side'] == 'only_in_a' else '>'} {r['region']}:{r['offset']:#x}  {rs._esc(r['text'])}\n" for r in rows)
    rep = Report("rawstrings", f"{meta['only_in_a']} string(s) only in A, {meta['only_in_b']} only in B, {d['common']} in both", subject=f"{pa.name} {pb.name}")
    stem = f"diff_{(sa or pa.stem)[:12]}_{(sb or pb.stem)[:12]}"
    info = _deliver(rep, text, as_, output, root, stem, "", record, cmdline,
                    [{"name": pa.name, "sha256_16": (sa or "")[:16] or None}, {"name": pb.name, "sha256_16": (sb or "")[:16] or None}],
                    sorted({s.name for s in plan_a.allowed + plan_b.allowed}), len(plan_a.skipped) + len(plan_b.skipped))
    rep.section("skipped in A", f"{len(plan_a.skipped)} region(s) not read").tables.append(_skipped_table(plan_a))
    rep.section("skipped in B", f"{len(plan_b.skipped)} region(s) not read").tables.append(_skipped_table(plan_b))
    rep.data = {**meta, "output": info}
    return rep


def _versions(monitor: str, as_: str, output: Optional[Path], record: Optional[Path], root: Path, cmdline: str, kw: dict) -> Report:
    cat = _catalog(root)
    want = monitor.lower()
    recs = [r for r in cat.records.values() if r.get("kind") in KINDS and (want in str(r.get("model") or "").lower() or any(want in str(m).lower() for m in r.get("models", []))
                                                                         or want in str((r.get("library") or {}).get("monitor") or "").lower())]
    recs.sort(key=lambda r: (rs.version_key(r.get("version")), r["sha256"]))
    per, used, skipped = [], [], []
    for r in recs:
        p = _record_path(root, r)
        if p is None:
            skipped.append({"sha256_16": r["sha256"][:16], "version": r.get("version"), "reason": "file not present on this machine"})
            continue
        try:
            plan = rs.build_plan(p, family=kw["family"], sha256=r["sha256"], allow_unclassified=kw["allow_unclassified"], regions=kw["regions"])
        except RefusedError as e:
            skipped.append({"sha256_16": r["sha256"][:16], "version": r.get("version"), "reason": str(e)[:80]})
            continue
        per.append((str(r.get("version") or r["sha256"][:8]), rs.scan_path(p, plan, kw["encs"], kw["minlen"], kw["grep"])))
        used.append({"sha256_16": r["sha256"][:16], "version": r.get("version"), "regions_read": [s.name for s in plan.allowed]})
    rows = rs.walk_versions(per)
    meta = {"monitor": monitor, "versions": [u["version"] for u in used], "images": used, "not_scanned": skipped, "strings": len(rows)}
    if as_ == "json":
        text = json.dumps({"schema": rs.SCHEMA + "-versions", **meta, "strings": rows}, indent=1, ensure_ascii=False) + "\n"
    elif as_ == "tsv":
        text = "first_version\tlast_version\tversions\ttext\n" + "".join(f"{r['first_version']}\t{r['last_version']}\t{r['versions']}\t{rs._esc(r['text'])}\n" for r in rows)
    else:
        text = "".join(f"{r['first_version']}..{r['last_version']} ({r['versions']})  {rs._esc(r['text'])}\n" for r in rows)
    rep = Report("rawstrings", f"{len(rows)} string(s) across {len(used)} version(s) of {monitor}; {len(skipped)} image(s) not scanned", subject=monitor)
    info = _deliver(rep, text, as_, output, root, f"versions_{re.sub(r'[^A-Za-z0-9_.-]', '_', monitor)}", "", record, cmdline,
                    [{"sha256_16": u["sha256_16"], "version": u["version"]} for u in used], sorted({x for u in used for x in u["regions_read"]}), 0)
    rep.section("images", f"{len(used)} scanned").tables.append(Table(["version", "sha256_16", "regions read"], [[u["version"], u["sha256_16"], ",".join(u["regions_read"])] for u in used]))
    if skipped:
        rep.section("not scanned", f"{len(skipped)} image(s)").tables.append(Table(["version", "sha256_16", "reason"], [[s["version"], s["sha256_16"], s["reason"]] for s in skipped]))
    if not used:
        rep.add("warn", "no-images", f"no scannable library image for {monitor!r}", "[C]")
    rep.data = {**meta, "output": info}
    return rep


def register(app: typer.Typer) -> None:
    app.command("rawstrings")(rawstrings)
