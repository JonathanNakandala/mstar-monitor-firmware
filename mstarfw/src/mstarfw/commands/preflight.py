"""`mstarfw preflight`: go/no-go before any flash. Reads files, writes nothing, contacts nothing."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled, refuse_existing, write_new
from mstarfw.core.errors import FormatError, RefusedError
from mstarfw.core.io import sha256
from mstarfw.image import identify as ident_mod
from mstarfw.image import emulator_only, flashplan
from mstarfw.image import preflight as lib
from mstarfw.report import Report, Table

_SEV = {lib.PASS: "ok", lib.WARN: "warn", lib.FAIL: "fail", lib.SKIP: "info"}


def build_report(path: Path, data: bytes, checks: list[lib.Check], reference: Path | None, ref_data: bytes | None = None) -> Report:
    fails = sum(c.status == lib.FAIL for c in checks)
    verdict = "NO-GO" if fails else "GO"
    rep = Report("preflight", f"{path}: {verdict} ({len(checks)} checks, {fails} failed), {len(data)} bytes, sha256 {sha256(data)}",
                 subject=str(path), result=f"result: {verdict}")
    for c in checks:
        rep.add(_SEV[c.status], c.id, f"{c.status}: {c.detail}", c.evidence)
    sig = lib.signature_shape(data)
    if sig is not None:
        rep.add("info", "signature-family", sig.message(), "[C]")
        if sig.family == "rsa2048-786":
            rep.add("warn", "family-read-only", "this tail is checked by the boot stage 2: the HP family profile is read-only (levels L0, signature policy read-only). "
                    "GO above means the file is internally consistent, not that any write is allowed; no write path exists for it", "[C]")
    sec = rep.section("Checks")
    sec.tables.append(Table(["check", "status", "detail"], [[c.id, c.status, c.detail] for c in checks]))
    rep.section("What each check protects against").tables.append(
        Table(["check", "protects against"], [[c.id, c.protects] for c in checks]))
    if reference is None:
        rep.notes.append("no --reference: opaque-partition, write-plan and signature checks were skipped and size budgets are not compared; "
                         "pass the original image for a full preflight")
    if reference is not None and ref_data is not None:
        rep.notes.append(f"base (--reference) sha256 {sha256(ref_data)}")
    rep.notes.append("preflight reads two files and prints offsets, lengths and short hashes only; nothing was written or contacted")
    rep.data = {"verdict": verdict, "reference": str(reference) if reference else None,
                "reference_sha256": sha256(ref_data) if ref_data is not None else None, "checks": [c.as_dict() for c in checks],
                "signature": sig.as_dict() if sig is not None else None}
    return rep


def build_usb_report(path: Path, doc: dict, sheet: dict | None = None, sheet_path: Path | None = None, base_sha256: str | None = None) -> Report:
    """The `--target usb` report: one row per gate check; `data` is the whole `mstarfw.preflight-usb/1` document."""
    verdict = doc["verdict"] or "unknown"
    ok = doc["offline_ok"]
    rep = Report("preflight", f"{path}: usb {verdict}; offline gates {'PASS' if ok else 'NOT satisfied'}; write authorised: no (G4-G6 need evidence or a live chip)",
                 subject=str(path), result=f"result: {'GO (offline)' if ok else 'NO-GO'}")
    sev = {"pass": "ok", "warn": "warn", "fail": "fail", "deferred": "info", "info": "info"}
    for g in doc["gates"]:
        for c in g["checks"]:
            rep.add(sev.get(c["status"], "info"), f"{g['id']}-{c['check']}", f"{g['id']} {g['title']}: {c['status']}: {c['detail']}", c["evidence"])
    rep.section("Gates").tables.append(Table(["gate", "title", "status"], [[g["id"], g["title"], g["status"]] for g in doc["gates"]]))
    if doc["sectors"]:
        rep.section("Changed sectors").tables.append(Table(["sector", "class", "page mode", "pages", "touches"],
                                                           [[f"{s['address']:#x}", s["class"], s["page_mode"], s["pages"], ", ".join(s["touches"])] for s in doc["sectors"][:64]]))
    for r in doc["requires"]:
        rep.notes.append("requires: " + r)
    rep.notes.append(doc["statement"])
    if base_sha256:
        rep.notes.append(f"base (--reference) sha256 {base_sha256}")
    if doc.get("signature_shape"):
        rep.notes.append(f"signature tail shape (never verified, recomputed, stripped or forged): {doc['signature_shape']['family']}, signature at {doc['signature_shape']['signature_at']:#x}, tail {doc['signature_shape']['tail_len']} bytes")
    if sheet is not None:
        rep.notes.append(f"programmer sheet {sheet['plan_id']} ({sheet['verdict']}) written to {sheet_path}")
    rep.notes.append("preflight reads files and prints offsets, lengths and short hashes only; nothing was written or contacted")
    rep.data = doc if sheet is None else {**doc, "programmer_sheet": sheet}
    return rep


def preflight_cmd(path: Path = typer.Argument(..., help="the image you want to flash (or a ZIP)"),
                  reference: Path = typer.Option(None, "--reference", help="the original (known-good) image to compare with; the base of the write plan"),
                  member: str = typer.Option(None, help="member of a ZIP"),
                  target: str = typer.Option(None, "--target", help="`usb`: the seven checks (G0 to G6) for a USB write of PATH over --reference (machine-readable report in `data`)"),
                  family: str = typer.Option(None, "--family", help="--target usb: the device family (required unless --manifest names it); only allowlisted families can pass"),
                  manifest: Path = typer.Option(None, "--manifest", help="--target usb: the build manifest (family, `expect` footprint)"),
                  ledger: Path = typer.Option(None, "--ledger", help="--target usb: JSON list of evidence record ids (or {records: [{id}]}); without it that check is deferred"),
                  strict_landing_page: bool = typer.Option(False, "--strict-landing-page", help="--target usb: also fail where a lost a2 byte could program a refused range"),
                  sheet: Path = typer.Option(None, "--sheet",
                  help="--target usb: also write the programmer sheet (markdown; an existing one is refused) for an external SPI programmer; refused for read-only families such as HP"),
                  fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Go/no-go before flashing: table, CRCs, boot range, opaque partitions, write plan, sizes, signature. Exit 1 on any FAIL. `--target usb`: the gate report for a USB write.

    Access: reads files; writes new files only, a programmer sheet with --sheet and the report with --out; an existing file is refused. Flashes nothing.
    """
    with handled(as_json or fmt == "json"):
        if target not in (None, "usb"):
            raise FormatError(f"--target must be 'usb', got {target!r}")
        data = ident_mod.read_firmware(path, member)
        ref = ident_mod.read_firmware(reference) if reference else None
        if target == "usb":
            if ref is None:
                raise FormatError("--target usb needs --reference: the base image the chip holds (the plan is the sector diff against it)")
            doc_m = json.loads(manifest.read_text(encoding="utf-8")) if manifest else None
            recs = None
            if ledger:
                raw = json.loads(ledger.read_text(encoding="utf-8"))
                recs = {r["id"] if isinstance(r, dict) else r for r in (raw["records"] if isinstance(raw, dict) else raw)}
            refuse_existing(*(p for p in (sheet, out) if p is not None))  # both, before the sheet is written
            usb = lib.usb_preflight(ref, data, family=family or (doc_m or {}).get("target", {}).get("family"), manifest=doc_m, ledger=recs,
                                    strict_landing_page=strict_landing_page)
            fam = family or (doc_m or {}).get("target", {}).get("family")
            sh = None
            if sheet is not None:
                if usb["verdict"] is not None and usb["gates"][0]["status"] != "pass":
                    raise RefusedError("no programmer sheet: the first check (family, chip, anchors) did not pass for these images; see the report")
                sh = lib.programmer_sheet(ref, data, family=fam)
                write_new(sheet, (flashplan.render_sheet(sh) + "\n").encode("utf-8"))
        else:
            checks = lib.run(data, ref)
            pc = lib.protected_check(data, ref)
            if pc is not None:
                checks.append(pc)
    if target == "usb":
        emit(build_usb_report(path, usb, sh, sheet, sha256(ref)), fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color, exit_code=0 if usb["offline_ok"] else 1)
    rep = build_report(path, data, checks, reference, ref)
    if ref is not None:
        emulator_only.mark(rep, ref, data)  # GO means that the file is consistent, not that it may be written
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color,
         exit_code=1 if any(c.status == lib.FAIL for c in checks) else 0)


def register(app: typer.Typer) -> None:
    app.command("preflight")(preflight_cmd)
