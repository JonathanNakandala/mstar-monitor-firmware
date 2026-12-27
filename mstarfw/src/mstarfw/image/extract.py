"""Extract, verify and replace. Writes only under the output directory it is given.

Never extracted: the boot and power-management area, partition 0109 and the other opaque partitions
(containers.OPAQUE_IDS), and any raw partition that is not a recognised resource container (it may be key
material). Those appear in the manifest with offset and length only. 0817 and 0827 are written where they are the menu data
of a listed file, and so is a resource container whose length is in its own header (`FirmwareImage.view_of`). The application
is written complete, because changed copies are made from it; `left_out` in the manifest lists its closed areas.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import structlog

from mstarfw.formats import images
from mstarfw.image import access, edit, leftout
from mstarfw.image.model import SUSPECT_SIGNATURE_MIN, FirmwareImage  # noqa: F401
from mstarfw.codecs import deflate, get, gzip133, resources
from mstarfw.core.errors import MstarfwError, RefusedError
from mstarfw.core.io import sha256

log = structlog.get_logger()
NEVER_BOOT = "boot code and standby program: never written to a file"
NOT_RESOURCE = "partition that is not a recognised resource container (may be key material or code)"


@dataclass
class PartReport:
    ident: str
    method: str  # how the stored bytes were reproduced: raw | gzip133 | zlib | replay | opaque
    exact: bool
    stored: int
    detail: dict = field(default_factory=dict)


@dataclass
class VerifyReport:
    sha256: str
    rebuilt_sha256: str
    identical: bool
    parts: list[PartReport]
    application: PartReport
    checks: dict

    def as_dict(self) -> dict:
        return {"sha256": self.sha256, "rebuilt_sha256": self.rebuilt_sha256, "identical": self.identical,
                "checks": self.checks, "application": self.application.__dict__, "partitions": [p.__dict__ for p in self.parts]}


def _reproduce_stream(content: bytes, stream: bytes) -> tuple[bytes, PartReport]:
    """Re-encode `content`: the stock compressor (gzip 1.3.3) when it matches, else zlib, else replay."""
    out = gzip133.compress(content)
    if out == stream:
        return out, PartReport("", "gzip133", True, len(stream), {"level": 9})
    res = deflate.search(content, stream, None if len(content) < (1 << 20) else deflate.SEARCH_LARGE)
    if res.exact:
        out = deflate.compress(content, res.exact)
        return out, PartReport("", "zlib", out == stream, len(stream),
                               {"level": res.exact.level, "mem_level": res.exact.mem_level, "wbits": res.exact.wbits})
    out = deflate.replay(stream)
    return out, PartReport("", "replay", out == stream, len(stream),
                           {"zlib_closest_size": res.closest_size, "zlib_delta": res.closest_size - len(stream),
                            "zlib_level": res.closest.level})


def verify_image(data: bytes) -> VerifyReport:
    """Parse, re-encode every stream from its decoded content, rebuild the image, compare."""
    img = FirmwareImage.parse(data).closed(access.closed_ids(data))
    streams, reports = {}, []
    for p in img.parts:
        if p.opaque or not p.compressed:
            reports.append(PartReport(p.label(), "opaque" if p.opaque else "raw", True, p.length))
            continue
        stream, rep = _reproduce_stream(p.content, p.stream)
        rep.ident = p.label()
        streams[p.ident] = stream
        reports.append(rep)
    app_stream, app_rep = _reproduce_stream(img.app.content, img.app.stream)
    app_rep.ident = "application"
    rebuilt = edit.restream(img, streams, app_stream).to_bytes()
    log.info("verify", identical=rebuilt == data, partitions=len(reports))
    return VerifyReport(sha256(data), sha256(rebuilt), rebuilt == data, reports, app_rep, img.checks())


# ---- extract --------------------------------------------------------------------------------------------


def _prepare(out: Path, force: bool) -> None:
    if out.exists() and any(out.iterdir()) and not force:
        raise RefusedError(f"{out} is not empty; refusing to overwrite (use --force to write into it)")
    out.mkdir(parents=True, exist_ok=True)


def _write(out: Path, rel: str, data: bytes) -> str:
    target = (out / rel).resolve()
    if out.resolve() not in target.parents:
        raise RefusedError(f"refusing to write outside {out}: {rel}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return rel


def extract_image(data: bytes, out: Path, *, force: bool = False, pictures: bool = True) -> dict:
    img = FirmwareImage.view_of(data)
    _prepare(out, force)
    manifest: dict = {"tool": "mstarfw", "image": img.describe(), "opaque": img.region_list(), "files": [], "parts": []}
    from mstarfw.image.facts import pm_layout

    manifest["pm_layout"] = [{**b, "sha256": sha256(data[b["code_start"] : b["code_end"]])} for b in pm_layout(data)]
    manifest["package"] = img.package
    sig = img.possible_signature
    if sig:
        manifest["warnings"] = [f"a {sig}-character hex string follows the partitions; possibly a signature [I]; never recomputed"]
    manifest["files"].append({"path": _write(out, "application.bin", img.app.content), "sha256": sha256(img.app.content),
                              "what": "inflated application (AEON code and data)"})
    held, closed = leftout.of_image(img), {a.start: a for a in leftout.closed_parts(img)}
    manifest["left_out"] = [a.as_dict() for a in [leftout.Area(leftout.FILE, 0, img.app_start, NEVER_BOOT, leftout.CAUTION), *closed.values()]]
    manifest["application_areas"] = {"content_here": "complete, not blanked", "areas": [a.as_dict() for a in held]}
    place = img.places()
    for p in (*img.parts, *img.loose):
        ident = p.ident
        rec: dict = {"id": p.label(), "address": place[ident][0], "length": place[ident][1], "flags": p.flags}
        if p.opaque:
            rec["opaque"] = p.opaque_reason
            manifest["parts"].append(rec)
            continue
        if p.read_only:
            rec["read_only"] = p.read_only
        content = p.content
        kind = resources.detect(content)
        if kind is None:
            rec["opaque"] = NOT_RESOURCE
            manifest["parts"].append(rec)
            continue
        rec["codec"] = "deflate" if p.compressed else "raw"
        if p.compressed:
            dec = get("deflate").decode(p.stream)
            rec["deflate"] = dec.params
            rec["inflated"] = len(content)
        rec["container"] = kind
        rec["sha256"] = sha256(content)
        rec["file"] = _write(out, f"parts/{ident:04x}.bin", content)
        if kind and pictures:
            try:
                rec["extras"] = _extras(out, ident, kind, content)
            except MstarfwError as e:  # a known container with an unsupported variant: keep the decoded part
                rec["extras_error"] = str(e)
        manifest["parts"].append(rec)
    _write(out, "manifest.json", (json.dumps(manifest, indent=2) + "\n").encode())
    log.info("extracted", out=str(out), parts=len(manifest["parts"]))
    return manifest


def _extras(out: Path, ident: int, kind: str, content: bytes) -> list[str]:
    files = []
    if kind == "mst-bitmaps":
        c = resources.BitmapContainer.parse(content)
        for i, b in enumerate(c.bitmaps):
            name = f"images/{ident:04x}/bmp_{i:03d}_{b.width}x{b.height}_{resources.FMT_NAMES[b.fmt]}.png"
            files.append(_write(out, name, images.bitmap_to_png(b)))
    elif kind == "mst-strings":
        c = resources.StringContainer.parse(content)
        text = [[c.text(lang, sid) for sid in range(len(c.languages[lang]))] for lang in range(len(c.languages))]
        files.append(_write(out, f"strings/{ident:04x}.json", (json.dumps(text, ensure_ascii=False, indent=1) + "\n").encode()))
    elif kind == "tnof-font":
        f = resources.Font.parse(content)
        if f.glyphs:
            files.append(_write(out, f"fonts/{ident:04x}.png", images.font_sheet_png(f)))
    return files


# ---- replace --------------------------------------------------------------------------------------------


def replace_partition(data: bytes, ident: int, new_content: bytes, *, allow_resize: bool = False,
                      acknowledge_possible_signature: bool = False) -> tuple[bytes, dict]:
    """The image with partition `ident` carrying `new_content`. Returns (new image, report). Writes nothing.
    A thin wrapper over `image.edit.replace_partition`."""
    img = FirmwareImage.parse(data)
    old_length = img.part(ident).length if img.has_part(ident) else None
    res = edit.replace_partition(img, ident, new_content, allow_resize=allow_resize,
                                 acknowledge_possible_signature=acknowledge_possible_signature)
    if allow_resize:
        edit.resize_guard(img, res.image)
    out = res.image.to_bytes()
    new_length = res.image.part(ident).length
    report = {"partition": f"{ident:04x}", "old_length": old_length, "new_length": new_length,
              "checks": res.image.checks(), "moved_later_partitions": new_length != old_length}
    log.info("replaced", partition=f"{ident:04x}", new_length=new_length)
    return out, report
