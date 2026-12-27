"""`mstarfw names transfer`: propose function names for one firmware from another's index.

Offline and read only. Matches the functions of a function index (a TSV file: label = run-time address
- 0x3800) against a second firmware's application with relocation-masked instruction n-grams (needs text listings of both
applications, `--from-listing` / `--to-listing`, written by a disassembler) or, without
listings, the byte-window vote. Writes a PROPOSAL TSV to a new file: match score, confidence, evidence tag [I] and a
collision check. Nothing is merged into any index and no image is touched.
"""

from __future__ import annotations

from pathlib import Path

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.core.errors import MstarfwError
from mstarfw.image import transfer_names as tn
from mstarfw.image.aliases import ALIAS_FILE_HELP, ALIAS_OPTION_HELP, Aliases
from mstarfw.image import leftout
from mstarfw.image.codescan import header_base
from mstarfw.image.model import FirmwareImage
from mstarfw.image.transfer import CONFIDENCE_ORDER, Listing
from mstarfw.report import Report, Table

names_app = typer.Typer(help="Function-name work across firmwares (offline, proposals only).", no_args_is_help=True)


def build_report(src_path, dst_path, summ: dict, rows: list[tn.Row], tsv: Path | None, mode: str, args: dict, aliases: Aliases | None = None) -> Report:
    rep = Report("names transfer", f"name transfer {src_path} -> {dst_path}: {summ['proposal_rows']} proposal row(s) from {summ['matched']} "
                 f"matched of {summ['functions_compared']} functions", subject=str(dst_path))
    rep.notes += [f"method: {mode}", "evidence [I]: a name carried over by structural similarity is an inference about the target; review before use. "
                  "Nothing is merged into any index."]
    sec = rep.section("Result")
    sec.tables.append(Table(["status", "rows"], [[k, v] for k, v in summ["by_status"].items()], "by status"))
    sec.tables.append(Table(["confidence", "rows"], [[k, v] for k, v in summ["by_confidence"].items()], "by confidence (all matched named functions)"))
    review = tn.review_rows(rows) if mode.startswith("shingle") else []
    shown = [r for r in rows if r.status in ("proposed", "collision")][:20]
    if shown:
        cols = ["target", "name", "score", "confidence", "status", "collisions"]
        body = [[f"0x{r.match.other_label:08x}", r.func.name, r.match.coverage, r.match.confidence, r.status, ";".join(r.collisions)] for r in shown]
        if aliases is not None:
            cols.append("alias")
            body = [b + [aliases.text(r.func.name)] for b, r in zip(body, shown)]
        rep.section("First rows").tables.append(Table(cols, body))
    if review:
        cols = ["target", "name", "score", "confidence", "status", "collisions", "note"]
        body = [[f"0x{r.match.other_label:08x}", r.func.name, r.match.coverage, r.match.confidence, r.status, ";".join(r.collisions), r.note]
                for r in review[:50]]
        if aliases is not None:
            cols.append("alias")
            body = [b + [aliases.text(r.func.name)] for b, r in zip(body, review)]
        rep.section("Review").tables.append(Table(cols, body, f"review table: {len(review)} row(s) for a person; none is applied"))
    if tsv:
        rep.notes.append(f"proposal TSV: {tsv}")
    if summ["by_status"].get("collision"):
        rep.add("warn", "collision", f"{summ['by_status']['collision']} proposal(s) collide (overlapping target, reused name or conflicting target index); see the collisions column", "[I]")
    rep.data = {**summ, "method": mode, "options": args, "evidence": "[I]", "tsv": str(tsv) if tsv else None,
                "rows": [dict(zip(tn.COLUMNS, r.as_list())) for r in rows[:200]]}
    if review:
        rep.data["review"] = [dict(zip(tn.COLUMNS, r.as_list())) for r in review[:200]]
        rep.data["review_rows"] = len(review)
    if aliases is not None:
        rep.data["alias"] = True
        for d, r in zip(rep.data["rows"], rows):
            d["alias"], d["alias_pointer"] = aliases.text(r.func.name), aliases.pointer(r.func.name)
    return rep


def _open_rows(rows: list[dict], areas: list[leftout.Area], base: int) -> tuple[list[dict], int]:
    """The index rows that touch no left-out area, and how many were dropped. Their bytes are zeros now, and zeros match zeros.
    `base`: the label of the application's first byte."""
    keep = [r for r in rows if leftout.at(areas, leftout.APPLICATION, r["label"] - base, r["label"] - base + max(r["size"], 1)) is None]
    return keep, len(rows) - len(keep)


@names_app.command("transfer")
def transfer_cmd(src: Path = typer.Option(..., "--from", help="source firmware image (the one the index describes)"),
                 index: Path = typer.Option(..., "--index", help="source function index TSV (address, size, name, subsystem)"),
                 dst: Path = typer.Option(..., "--to", help="target firmware image"),
                 from_listing: Path = typer.Option(None, "--from-listing", help="text listing of the source application (run-time addresses); with --to-listing selects the instruction matcher"),
                 to_listing: Path = typer.Option(None, "--to-listing", help="text listing of the target application"),
                 to_index: Path = typer.Option(None, "--to-index", help="the target's own index TSV, for the collision check"),
                 tsv: Path = typer.Option(None, "--tsv", help="write the proposal TSV to this NEW file (never overwritten)"),
                 min_score: float = typer.Option(0.6, "--min-score", help="least alignment coverage / vote fraction for a proposal"),
                 min_confidence: str = typer.Option("medium", "--min-confidence", help="high, medium, context or low"),
                 min_coverage: float = typer.Option(0.25, "--min-coverage", help="matcher floor"),
                 include_default_names: bool = typer.Option(False, "--include-default-names", help="also carry FUN_xxxxxxxx names"),
                 include_rejected: bool = typer.Option(False, "--include-rejected", help="also write rows below the thresholds"),
                 method: str = typer.Option("auto", "--method", help="auto (listings if given, else byte-window vote) or shingle (opcode-skeleton shingles; review table)"),
                 stage: int = typer.Option(None, "--stage", help="with a stage 1/2 names table as --index: only this stage"),
                 from_raw: Path = typer.Option(None, "--from-raw", help="shingle method: a raw code file (read from byte 0) instead of --from's application"),
                 to_raw: Path = typer.Option(None, "--to-raw", help="shingle method: a raw code file instead of --to's application"),
                 member: str = typer.Option(None, help="member of a ZIP (for --from and --to)"),
                 alias: bool = typer.Option(False, "--alias", help=ALIAS_OPTION_HELP),
                 alias_file: Path = typer.Option(None, "--alias-file", help=ALIAS_FILE_HELP),
                 as_json: bool = JSON, fmt: str = FORMAT, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Propose names for the TARGET image from the SOURCE image's function index. Proposals only: no merge, no image written.

    Access: reads files; writes a proposal table only with --tsv.
    """
    if min_confidence not in CONFIDENCE_ORDER:
        raise typer.BadParameter(f"--min-confidence must be one of {', '.join(CONFIDENCE_ORDER)}", param_hint="--min-confidence")
    if method not in ("auto", "shingle"):
        raise typer.BadParameter("--method must be auto or shingle", param_hint="--method")
    if bool(from_listing) != bool(to_listing):
        raise typer.BadParameter("give both --from-listing and --to-listing, or neither", param_hint="--from-listing")
    with handled(as_json or fmt == "json"):
        aliases = Aliases.load(alias_file) if alias or alias_file else None
        rows_in = tn.read_index(index, stage)
        held: dict[str, list[leftout.Area]] = {}
        dropped = 0
        start = {"from": tn.LABEL_BASE, "to": tn.LABEL_BASE}  # the label of offset 0; a raw code file is read as if it began there

        def open_app(path: Path, label: str) -> bytes:
            img = FirmwareImage.read(path, member)
            held[label], start[label] = leftout.of_image(img), header_base(img) - tn.LABEL_SHIFT
            return leftout.blank(img.app.content, held[label])

        tidx = tn.read_index(to_index) if to_index else None
        if tsv is not None and tsv.exists():
            raise MstarfwError(f"{tsv} exists; never overwritten")
        if method == "shingle":
            sa = from_raw.read_bytes() if from_raw else open_app(src, "from")
            sb = to_raw.read_bytes() if to_raw else open_app(dst, "to")
            rows_in, dropped = _open_rows(rows_in, held.get("from", []), start["from"])
            matches = tn.match_shingles(sa, rows_in, sb, base=start["from"], other_base=start["to"])
            mode = "shingle: opcode-skeleton shingle vote + Jaccard score, graded confidence, review table"
        elif from_listing:
            matches = tn.match_listings(Listing.read(from_listing), rows_in, Listing.read(to_listing), min_coverage)
            mode = "relocation-masked instruction 4-grams + alignment + call graph"
        else:
            a, b = open_app(src, "from"), open_app(dst, "to")
            rows_in, dropped = _open_rows(rows_in, held["from"], start["from"])
            matches = tn.match_bytes(a, rows_in, b, base=start["from"], other_base=start["to"])
            mode = "byte-window vote (no listings given; fewer matches than the instruction matcher)"
        props = (tn.propose_shingle if method == "shingle" else tn.propose)(rows_in, matches, min_score=min_score, min_confidence=min_confidence,
                           include_default_names=include_default_names, target_index=tidx)
        if tsv is not None:
            tn.write_tsv(props, tsv, include_rejected, aliases)
    args = {"min_score": min_score, "min_confidence": min_confidence, "min_coverage": min_coverage,
            "include_default_names": include_default_names}
    if method == "shingle":
        args["method"] = method
    rep = build_report(src, dst, tn.summary(props, matches, len(tn.comparable(rows_in))), props, tsv, mode, args, aliases)
    rep.data["left_out"] = {label: leftout.show(rep, areas, start[label] + tn.LABEL_SHIFT, label) for label, areas in held.items()}
    if dropped:
        rep.add("info", "functions-left-out", f"{dropped} row(s) of the index lie in left-out areas and were not compared", "[C]")
    rep.data["functions_left_out"] = dropped
    if from_listing or from_raw or to_raw:
        rep.notes.append("A listing or a raw code file is read as it is: mstarfw cannot tell which areas of it hold copy protection.")
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.add_typer(names_app, name="names")
