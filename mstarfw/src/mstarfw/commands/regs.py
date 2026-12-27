"""`mstarfw regs who-touches`: which firmwares and call sites touch a register (cross-reference; static data, read only)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.image import regxref as lib
from mstarfw.image.aliases import ALIAS_FILE_HELP, ALIAS_OPTION_HELP, Aliases
from mstarfw.report import Report, Table

regs_app = typer.Typer(help="Register cross-reference over the firmware listings (static data).", no_args_is_help=True)


def build_report(text: str, family: Optional[str] = None, data: Optional[lib.Data] = None, limit: int = 0, aliases: Aliases | None = None) -> Report:
    d = data or lib.load()
    q = lib.parse_query(text, d)
    sites = lib.touches(q, d)
    if family:
        sites = [s for s in sites if s.fw == family or lib.family(s.fw).lower().startswith(family.lower())]
    span = f"{q.lo:#x}" if q.lo == q.hi else f"{q.lo:#x}-{q.hi:#x}"
    fws = sorted({s.fw for s in sites}, key=lib.FAMILY_ORDER.index)
    rep = Report("regs who-touches", f"register {span}: {len(sites)} sites in {len(fws)} firmwares", subject=text)
    oos = sorted({h: lib.out_of_scope(h, d) for h in {s.handle for s in sites} | ({q.lo} if q.lo == q.hi else set())}.items())
    flagged = [(h, r) for h, r in oos if r]
    for h, r in flagged[:1] if q.lo != q.hi else flagged:
        rep.add("warn", "out-of-scope", f"{h:#x}: {r}", "[C]", f"{h:#x}")
    if len(flagged) > 1 and q.lo != q.hi:
        rep.add("warn", "out-of-scope", f"{len(flagged)} of the matched handles are outside the HDMI census (banks 0x172c/0x172d)", "[C]")
    if not sites:
        rep.add("info", "no-sites", "no constant reference to this register in any listed firmware (does not exclude another route)", "[I]")
    facts = lib.spec_rows(q, d)
    if facts:
        rep.section("Named bits (names from this project)").tables.append(Table(
            ["handle", "register", "width", "access", "bits", "field", "meaning", "tag"],
            [[f["handle"], f["id"], f["width_bits"], f["access"], fl["bits"], fl["name"], fl["meaning"], fl["tag"]] for f in facts for fl in (f["fields"] or [{"bits": "", "name": "", "meaning": "", "tag": ""}])]))
        seq = [[f["id"], s["seq"], s["fn"], s["op"]] for f in facts for s in f["sequences"]]
        if seq:
            cols = ["register", "sequence", "function", "operation"]
            if aliases is not None:
                cols.append("alias")
                seq = [r + [aliases.text(r[2]) or "-"] for r in seq]
            rep.section("Dell bring-up sequence steps that name it").tables.append(Table(cols, seq))
    summ = [[lib.family(fw), fw, len(ss), len({s.callee for s in ss if s.callee}), len({s.handle for s in ss})] for fw in fws for ss in [[s for s in sites if s.fw == fw]]]
    rep.section("Per firmware").tables.append(Table(["family", "firmware", "sites", "accessor functions", "handles"], summ))
    shown = sites[:limit] if limit else sites
    rep.section("Sites").tables.append(Table(
        ["firmware", "handle", "site", "kind", "accessor", "args"],
        [[s.fw, f"{s.handle:#x}", f"{s.addr:#x}", s.kind, f"{int(s.callee, 16):#x}" if s.callee else "-", s.args or "-"] for s in shown],
        caption=f"{len(shown)} of {len(sites)} sites; `site` is the instruction that builds the constant, `accessor` the function called next [C]"))
    if aliases is not None:
        facts = [{**f, "sequences": [{**s, "alias": aliases.text(s["fn"]), "alias_pointer": aliases.pointer(s["fn"])} for s in f["sequences"]]} for f in facts]
    rep.notes += ["facts only: sites are constants built in the firmware listings; the access direction and per-port offsets added at run time are not known [I]",
                  "vendor names are not used; bit names are this project's"]
    rep.data = {"query": text, "range": [q.lo, q.hi], "spec_id": q.spec_id, "out_of_scope": [{"handle": h, "reason": r} for h, r in flagged],
                "named_bits": facts, "sites": [{"firmware": s.fw, "family": lib.family(s.fw), "handle": s.handle, "site": s.addr, "kind": s.kind,
                                                "accessor": int(s.callee, 16) if s.callee else None, "args": s.args} for s in shown], "site_count": len(sites)}
    return rep


def who_touches_cmd(addr: str = typer.Argument(..., help="register handle (0x173002), a bank (0x1702xx) or a spec id (hdmi.hpd)"),
                    all_families: bool = typer.Option(True, "--all-families", help="list every firmware family (the default; narrow with --family)"),
                    family: Optional[str] = typer.Option(None, "--family", help="firmware label (dell, ktc, gp27u, lg, d102 ...) or family name prefix"),
                    limit: int = typer.Option(0, "--limit", help="show at most this many sites (0 = all)"),
                    alias: bool = typer.Option(False, "--alias", help=ALIAS_OPTION_HELP),
                    alias_file: Optional[Path] = typer.Option(None, "--alias-file", help=ALIAS_FILE_HELP),
                    data_dir: Optional[Path] = typer.Option(None, "--data-dir", hidden=True,
                    help="directory with the register data (default: the data shipped with mstarfw)"),
                    fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Which firmwares touch a register, at which call sites and through which accessor, with its named bits. Handles of banks 0x172c/0x172d are flagged out of scope.

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        rep = build_report(addr, family, lib.load(data_dir) if data_dir else None, limit,
                           Aliases.load(alias_file) if alias or alias_file else None)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    regs_app.command("who-touches")(who_touches_cmd)
    app.add_typer(regs_app, name="regs")
