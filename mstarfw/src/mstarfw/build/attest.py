"""Release attestation of a built image: every input hash, computed field and verifier result, so a build can be proved reproducible.

`attest(doc, store, base=...)` runs the assembler and the verifier suite on the result and returns one JSON-ready
dict, `mstarfw.attest/1`:

* `inputs`: the manifest (sha256 of its canonical JSON), the base image, every sealed blob by its manifest hash, every payload
  by the hash of the bytes its source supplied, the data tables the build read (field table, layout policy, trust map).
* `computed`: every field instance of the field table (offset, width, algorithm, input ranges, dependencies, final value).
* `output`: image size and sha256, and the sha256 of every region of the manifest as it sits in the image.
* `verifiers`: the verdict, each check's status and summary, a hash of its evidence, and which checks were skipped.
* `signature`, `footprint`, `invariants`: as the assembler reported them (the signature is carried, never recomputed).
* `attest_sha256`: hash of everything above, so two attestations compare by one line.

The document holds offsets, lengths, names and hashes only: no sealed byte, no signature string, nothing from a key
partition (0817/0827) or the PM key blob range beyond the region hashes the build manifest already records. It has no clock,
no host, no path (a file payload is named by the manifest's own relative `source`); keys are sorted, so two builds from the same
manifest are byte-identical. Names are our own region and field ids; the vendor-spelling alias column is for function
names, which an attestation never carries.

`diff(a, b)` lists the entries that differ; `check_image(att, image)` re-derives the output and field entries from a given image;
`to_report(att)` builds a `Report` for the usual renderers (text, json, md, html).
"""

from __future__ import annotations

import hashlib
import json
from importlib import resources
from pathlib import Path

from mstarfw.build import assemble as asm
from mstarfw.build import fields as fields_mod
from mstarfw.build import manifest as man
from mstarfw.build import regions as reg
from mstarfw.build import verify
from mstarfw.core.errors import FormatError, RefusedError

SCHEMA = "mstarfw.attest/1"
ATTEST_VERSION = 1


def schema() -> dict:
    return json.loads(resources.files("mstarfw").joinpath("schemas/attest.schema.json").read_text(encoding="utf-8"))


def canonical(obj) -> bytes:
    """The one byte form every hash here is taken over: sorted keys, no spaces, UTF-8."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def render_json(att: dict) -> str:
    """The bytes written to disk: sorted keys, indent 1, one trailing newline."""
    return json.dumps(att, sort_keys=True, indent=1, ensure_ascii=False) + "\n"


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def seal(att: dict) -> dict:
    """Set `attest_sha256` over everything else (idempotent)."""
    body = {k: v for k, v in att.items() if k != "attest_sha256"}
    return {**body, "attest_sha256": _sha(canonical(body))}


def _data_hash(rel: str) -> str:
    return _sha(resources.files("mstarfw").joinpath(rel).read_bytes())


def _tables(family: str) -> dict:
    out = {}
    for kind, d in (("field_table", "fieldtables"), ("layout_policy", "layout_policy"), ("trust_map", "trustmap")):
        rel = f"data/{d}/{family}.json"
        try:
            out[kind] = {"file": rel, "sha256": _data_hash(rel)}
        except (FileNotFoundError, OSError):
            out[kind] = {"file": rel, "sha256": None}
    return out


def _regions(doc: dict) -> list[tuple[str, str, int, int, dict]]:
    return asm._regions(doc)


def _payload_source(e: dict, a: int, b: int, base: bytes | None, mdir: Path) -> tuple[str, str | None]:
    """(source name, sha256 of the bytes the source supplied before padding)."""
    if e["source"] == "base":
        return "base", (_sha(base[a:b]) if base is not None else None)
    p = (mdir / e["source"]).resolve()
    if mdir.resolve() not in p.parents:
        raise RefusedError(f"payload {e['id']}: source {e['source']!r} leaves the manifest directory")
    return e["source"], _sha(p.read_bytes())


def _field_rows(final: bytes, specs, info_fields: list[dict]) -> list[dict]:
    placed = {f["field"]: f for f in info_fields}
    rows = []
    for f in fields_mod.evaluate(final, specs):
        pf = placed.get(f.id, {})
        rows.append({"id": f.id, "spec": f.spec, "offset": man.hx(f.offset), "width": f.width, "algorithm": f.algorithm,
                     "endian": "big" if f.big else "little", "inputs": [[man.hx(a), man.hx(b)] for a, b in f.inputs], "deps": list(f.deps),
                     "value": f"{f.computed:0{2 * f.width}x}", "placed": pf.get("old"), "recomputed": bool(pf.get("changed"))})
    return sorted(rows, key=lambda r: (int(r["offset"], 16), r["id"]))


def _check_rows(rep: dict) -> list[dict]:
    return [{"id": c["id"], "status": c["status"], "summary": c["summary"], "tag": c["tag"], "evidence_sha16": _sha(canonical(c["evidence"]))[:16]}
            for c in rep["checks"]]


def attest(doc: dict, store, *, base: bytes | None = None, manifest_dir: Path = Path("."), target: str = "usb",
           judge=None, no_base: bool = False) -> dict:
    """Build the image the manifest describes (never written here) and return its sealed attestation.

    Raises RefusedError when the assembler reports problems: a failed build has no attestation.
    """
    built = asm.assemble(doc, store, base=base, manifest_dir=manifest_dir, no_base=no_base)
    if built.problems:
        raise RefusedError("the build has problems, nothing to attest: " + "; ".join(built.problems))
    final, info = built.data, built.info
    family = doc["target"]["family"]
    specs = fields_mod.load_table(doc.get("fields", "").split("/")[0] or family)
    vrep = verify.verify(final, stock=base, manifest=doc, build_report={"output_sha256": info["output_sha256"], "size": info["size"]},
                         family=family, target=target, judge=judge)
    regs = _regions(doc)
    inputs_sealed, inputs_payload, out_regions = [], [], []
    for kind, rid, a, b, e in regs:
        out_regions.append({"id": rid, "kind": kind, "start": man.hx(a), "length": man.hx(b - a), "sha256": _sha(final[a:b])})
        if kind == reg.SEALED:
            inputs_sealed.append({"id": rid, "start": man.hx(a), "length": man.hx(b - a), "hash": e["hash"],
                                  "overlay": [{"field": o["field"], "at": o["at"], "width": o["width"]} for o in e.get("overlay", [])]})
        elif kind == reg.PAYLOAD:
            src, h = _payload_source(e, a, b, base, manifest_dir)
            inputs_payload.append({"id": rid, "start": man.hx(a), "length": man.hx(b - a), "source": src, "source_sha256": h,
                                   "pad": e.get("pad", "none"), "slot": e.get("slot", ""), "placed_sha256": _sha(final[a:b])})
    att = {
        "schema": SCHEMA, "attest_version": ATTEST_VERSION, "name": doc["name"],
        "toolchain": {"build_schema": man.SCHEMA, "verifier_schema": verify.SCHEMA, "verifier_version": verify.VERIFIER_VERSION,
                      "field_table": doc.get("fields", ""), "tables": _tables(family)},
        "inputs": {"manifest_sha256": _sha(canonical(doc)), "family": family, "flash_bytes": man.hx(man.num(doc["target"]["flash_bytes"])),
                   "base": ({"sha256": _sha(base), "size": len(base), **{k: doc["base"][k] for k in ("family_id", "version", "library_id") if k in doc["base"]}}
                    if base is not None else None),
                   "sealed": inputs_sealed, "payload": inputs_payload,
                   "computed": [{"id": rid, "start": man.hx(a), "length": man.hx(b - a), "init": e.get("init", "")} for kind, rid, a, b, e in regs if kind == reg.COMPUTED],
                   "fill": [{"start": man.hx(a), "end": man.hx(b), "byte": man.hx(man.num(e["byte"]))} for kind, rid, a, b, e in regs if kind == reg.FILL],
                   "expect": doc.get("expect", {})},
        "computed": _field_rows(final, specs, info["fields"]),
        "output": {"size": len(final), "sha256": _sha(final), "regions": out_regions},
        "verifiers": {"target": target, "verdict": vrep["verdict"], "complete": vrep["complete"], "ran": vrep["ran"], "skipped": vrep["skipped"],
                      "summary": vrep["summary"], "checks": _check_rows(vrep), "report_sha256": vrep["report_sha256"]},
        "signature": info["signature"],
        "footprint": info["footprint"],
        "invariants": info["invariants"],
        "notes": sorted(built.notes + ([doc["emulator_only"]] if doc.get("emulator_only") else [])),
    }
    return seal(att)


# ---------------------------------------------------------------- compare


def _entries(att: dict) -> dict[str, object]:
    """Flatten an attestation into `section:id -> value` entries, so a diff names exactly the entries that moved."""
    out: dict[str, object] = {}
    i = att["inputs"]
    for k in ("manifest_sha256", "family", "flash_bytes", "base", "expect"):
        out[f"inputs:{k}"] = i.get(k)
    for sec in ("sealed", "payload", "computed", "fill"):
        for n, e in enumerate(i.get(sec, [])):
            out[f"inputs.{sec}:{e.get('id', n)}"] = e
    for e in att["computed"]:
        out[f"computed:{e['id']}"] = e
    out["output:image"] = {"size": att["output"]["size"], "sha256": att["output"]["sha256"]}
    for e in att["output"]["regions"]:
        out[f"output.region:{e['id']}"] = e
    for e in att["verifiers"]["checks"]:
        out[f"verifier:{e['id']}"] = e
    for k in ("verdict", "complete", "ran", "skipped", "summary", "target", "report_sha256"):
        out[f"verifiers:{k}"] = att["verifiers"][k]
    for k in ("signature", "footprint", "invariants", "notes", "toolchain", "name"):
        out[k] = att[k]
    return out


def diff(a: dict, b: dict) -> list[str]:
    """Entry names that are added, removed or different between two attestations (sorted; empty when identical)."""
    ea, eb = _entries(a), _entries(b)
    return sorted(k for k in set(ea) | set(eb) if ea.get(k, _MISSING) != eb.get(k, _MISSING))


_MISSING = object()


def is_sealed_consistent(att: dict) -> bool:
    return seal(att)["attest_sha256"] == att.get("attest_sha256")


def check_image(att: dict, image: bytes) -> list[str]:
    """Problems found when `image` is compared with the attestation (empty: the image is what was attested).

    Re-derives the output hash, every region hash and every field value from the image bytes alone; trusts nothing in the
    attestation but the claims it is checking.
    """
    p: list[str] = []
    if not is_sealed_consistent(att):
        p.append("attest_sha256 does not match the attestation's own content")
    out = att["output"]
    if len(image) != out["size"]:
        p.append(f"size {len(image):#x} differs from the attested {out['size']:#x}")
    if _sha(image) != out["sha256"]:
        p.append("image sha256 differs from the attested output")
    for r in out["regions"]:
        a = int(r["start"], 16)
        n = int(r["length"], 16)
        if _sha(image[a:a + n]) != r["sha256"]:
            p.append(f"region {r['id']} ({r['start']}+{r['length']}) differs")
    try:
        specs = fields_mod.load_table(att["inputs"]["family"] if not att["toolchain"]["field_table"] else att["toolchain"]["field_table"].split("/")[0])
        now = {f.id: f for f in fields_mod.evaluate(image, specs)}
    except (FormatError, ValueError, IndexError) as e:
        return p + [f"fields cannot be evaluated on this image: {e}"]
    for f in att["computed"]:
        g = now.get(f["id"])
        if g is None:
            p.append(f"field {f['id']} is not in this image")
        elif f"{g.computed:0{2 * g.width}x}" != f["value"]:
            p.append(f"field {f['id']}: attested {f['value']}, this image computes {g.computed:0{2 * g.width}x}")
        elif not g.ok:
            p.append(f"field {f['id']} is stale in this image (stored {g.stored:0{2 * g.width}x})")
    return p


# ---------------------------------------------------------------- report


def to_report(att: dict):
    """A `Report` (command `attest`) for report.render in text, json, md or html."""
    from mstarfw.report import Report, Table

    v = att["verifiers"]
    rep = Report("attest", f"{att['name']}: attestation of {att['output']['sha256'][:16]} ({att['output']['size']:#x} bytes), verifiers {v['verdict']}", subject=att["name"])
    rep.add("ok", "attest-hash", f"attest_sha256 {att['attest_sha256']}", "[C]")
    for s in att["signature"]:
        rep.add("warn" if s["status"].startswith("stale") else "info", "attest-signature",
                f"signature {s['carried']} in {s['region']} (signed range {s['signed_range'][0]}..{s['signed_range'][1]}): {s['status']}; carried, never recomputed", "[C]")
    for c in v["checks"]:
        sev = {"pass": "ok", "warn": "warn", "fail": "fail", "skip": "info"}[c["status"]]
        rep.add(sev, "attest-" + c["id"].lower(), c["summary"], c["tag"])
    if not v["complete"]:
        rep.add("warn", "attest-incomplete", "verifiers skipped: " + ", ".join(f"{s['id']} ({s['reason']})" for s in v["skipped"]), "[C]")
    i = att["inputs"]
    rep.section("Inputs").text = (f"manifest sha256 {i['manifest_sha256']}\nbase {i['base']['sha256'] if i['base'] else 'none'}\n"
                                  f"family {i['family']}, flash {i['flash_bytes']}\n" + "\n".join(f"{k}: {t['sha256']}" for k, t in att["toolchain"]["tables"].items()))
    rep.sections[-1].pre = True
    rep.section("Sealed inputs (by hash)").tables.append(Table(["id", "start", "length", "hash"], [[s["id"], s["start"], s["length"], s["hash"]] for s in i["sealed"]]))
    rep.section("Payload inputs").tables.append(Table(["id", "start", "length", "source", "source sha256", "placed sha256"],
                                                      [[s["id"], s["start"], s["length"], s["source"], (s["source_sha256"] or "")[:16], s["placed_sha256"][:16]] for s in i["payload"]]))
    rep.section("Computed fields").tables.append(Table(["field", "offset", "width", "algorithm", "value", "recomputed"],
                                                       [[f["id"], f["offset"], f["width"], f["algorithm"], f["value"], "yes" if f["recomputed"] else ""] for f in att["computed"]]))
    rep.section("Output regions").tables.append(Table(["id", "kind", "start", "length", "sha256"], [[r["id"], r["kind"], r["start"], r["length"], r["sha256"][:16]] for r in att["output"]["regions"]]))
    rep.section("Verifiers").tables.append(Table(["check", "status", "evidence"], [[c["id"], c["status"], c["evidence_sha16"]] for c in v["checks"]]))
    fp = att["footprint"]
    rep.section("Footprint").text = f"{fp['sectors']} changed 4 KiB sector(s) against the base: {', '.join(fp['offsets'][:16])}" + (" ..." if fp["sectors"] > 16 else "")
    rep.data = att
    return rep


# ---------------------------------------------------------------- command


def register(app) -> None:
    """`mstarfw attest make|show|check|diff`."""
    import typer

    from mstarfw.build import sealed
    from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
    from mstarfw.image import identify as ident_mod

    at = typer.Typer(help="Release attestation of a built image: input hashes, computed fields, verifier results. Hashes only.", no_args_is_help=True)

    def _write_new(path: Path, text: str) -> None:
        if path.exists():
            raise RefusedError(f"{path} exists; never overwritten")
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "x", encoding="utf-8") as f:
            f.write(text)

    def _load(path: Path) -> dict:
        att = json.loads(path.read_text(encoding="utf-8"))
        if att.get("schema") != SCHEMA:
            raise FormatError(f"{path}: not a {SCHEMA} attestation")
        return att

    @at.command("make")
    def make_cmd(manifest: Path = typer.Argument(..., help="build.manifest.json"), output: Path = typer.Argument(None, help="NEW attestation JSON file (omit for a dry run)"),
                 base: Path = typer.Option(None, "--base", help="the base image"), member: str = typer.Option(None, help="member of a ZIP base"),
                 target: str = typer.Option("usb", "--target", help="usb or programmer"),
                 fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
        """Build in memory from the manifest and attest the result. The image itself is not written.

        Access: reads files; writes a new attestation file to OUTPUT; without OUTPUT it is a dry run.
        """
        with handled(as_json or fmt == "json"):
            doc = man.load(manifest)
            data = ident_mod.read_firmware(base, member) if base else None
            att = attest(doc, sealed.FromBase(data), base=data, manifest_dir=manifest.parent, target=target)
            if output is not None:
                _write_new(output, render_json(att))
        emit(to_report(att), fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)

    @at.command("show")
    def show_cmd(attestation: Path = typer.Argument(..., help="attestation JSON file"), fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET,
                 no_color: bool = NO_COLOR) -> None:
        """Render an attestation file.

        Access: reads files only.
        """
        with handled(as_json or fmt == "json"):
            att = _load(attestation)
        emit(to_report(att), fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)

    @at.command("check")
    def check_cmd(attestation: Path = typer.Argument(..., help="attestation JSON file"), image: Path = typer.Argument(..., help="the image to compare"),
                  member: str = typer.Option(None, help="member of a ZIP"),
                  fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
        """Is IMAGE the image this attestation describes? Re-derives hashes and field values from the image.

        Access: reads files only.
        """
        from mstarfw.report import Report

        with handled(as_json or fmt == "json"):
            att = _load(attestation)
            problems = check_image(att, ident_mod.read_firmware(image, member))
        rep = Report("attest check", f"{image}: " + ("matches the attestation" if not problems else f"{len(problems)} difference(s)"), subject=str(image))
        for m in problems:
            rep.add("fail", "attest-mismatch", m, "[C]")
        rep.data = {"problems": problems, "attest_sha256": att["attest_sha256"]}
        emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)

    @at.command("diff")
    def diff_cmd(a: Path = typer.Argument(..., help="first attestation file"), b: Path = typer.Argument(..., help="second attestation file"), fmt: str = FORMAT,
                 as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
        """Which entries differ between two attestations.

        Access: reads files only.
        """
        from mstarfw.report import Report

        with handled(as_json or fmt == "json"):
            d = diff(_load(a), _load(b))
        rep = Report("attest diff", f"{len(d)} differing entr{'y' if len(d) == 1 else 'ies'}" if d else "attestations are identical", subject=f"{a} {b}")
        for k in d:
            rep.add("warn", "attest-differs", k, "[C]")
        rep.data = {"differing": d}
        emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)

    app.add_typer(at, name="attest")
