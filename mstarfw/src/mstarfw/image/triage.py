"""`mstarfw triage`: sniff a container chain down to its images and say what each image is and what is missing.

Read only and static: containers are opened as data with `mstarfw.unpack` (nothing is executed or installed), members are
hashed in memory, key-like members are not hashed. Per image, `triage_image` reads only what the protection rule allows.
"""

from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import Any

from mstarfw import protected
from mstarfw.core.errors import MstarfwError
from mstarfw.core.io import load, sha256
from mstarfw.image import layout as layout_mod
from mstarfw.image import library as lib
from mstarfw.image import filekinds, guide, nextsteps
from mstarfw.image import triage_image as ti
from mstarfw.unpack.limits import DEFAULT, Limits
from mstarfw.unpack.walk import Node, walk

SCHEMA = "mstarfw.triage/1"
IMAGE_KINDS = ("full-flash-dump", "update-package", "firmware-image", "update-image")


def _repo() -> Path | None:
    try:
        return lib.find_repo()
    except MstarfwError:
        return None


def catalog_index(repo: Path | None) -> dict[str, dict]:
    if repo is None or not (repo / lib.LIB_DIR / lib.CATALOG_NAME).exists():
        return {}
    try:
        recs = json.loads((repo / lib.LIB_DIR / lib.CATALOG_NAME).read_text())["images"]
    except (OSError, ValueError, KeyError):
        return {}
    return {r["sha256"]: {"family": r.get("family"), "model": r.get("model"), "version": r.get("version"), "kind": r.get("kind")} for r in recs}


def references(repo: Path | None, cat: dict[str, dict]) -> list[dict[str, Any]]:
    """Library images on disk that have protected-domain data (so they can be compared with their protected spans masked)."""
    if repo is None:
        return []
    out = []
    for sha, meta in cat.items():
        if meta["kind"] not in IMAGE_KINDS:
            continue
        fam, rngs, basis = protected.ranges_for_image(sha)
        if basis != "image":
            continue
        rec = next((r for r in json.loads((repo / lib.LIB_DIR / lib.CATALOG_NAME).read_text())["images"] if r["sha256"] == sha), None)
        paths = [repo / lib.LIB_DIR / rec["library"]["path"]] if rec and rec.get("library", {}).get("path") else []
        paths += [repo / loc["path"] for loc in (rec or {}).get("locations", [])]
        path = next((p for p in paths if p.is_file()), None)
        if path is None:
            continue
        data = path.read_bytes()
        lay = layout_mod.scan(data)
        if lay.desc is None:
            continue
        spans = ti.spans_of(data, lay, rngs)
        out.append({"sha256": sha, "family": meta["family"], "model": meta["model"], "version": meta["version"], "clean": ti.masked(data, spans),
                    "spans": spans, "lay": lay})
    return out


def triage(path: Path, limits: Limits = DEFAULT, repo: Path | None = None, out: Path | None = None) -> dict[str, Any]:
    """The triage document (`mstarfw.triage/1`) for a file; the image bytes are available through `images_out`.
    `out` is the folder the images will be copied to; the advice names the files in it."""
    data = load(path)
    repo = repo or _repo()
    cat = catalog_index(repo)
    refs: list[dict[str, Any]] | None = None
    blobs: dict[str, bytes] = {}

    def on_image(where: str, blob: bytes) -> dict[str, Any]:
        nonlocal refs
        if refs is None:
            refs = references(repo, cat)
        blobs[where] = blob
        return ti.analyse(blob, where.rsplit("/", 1)[-1], repo, refs, cat)

    makers: dict[str, tuple[str, str]] = {}

    def on_leaf(name: str, blob: bytes) -> None:
        if filekinds.FIRMWARE_NAME.search(name) and (found := filekinds.other_maker(blob)):
            makers[name] = found

    tree = walk(data, path.name, limits, on_image, on_leaf=on_leaf)
    images = [{"path": n.image["name"] and _path_of(tree, n), **n.image} for n in tree.images()]
    for im in images:
        _add_next_steps(im, path, blobs)
    doc = {"schema": SCHEMA, "input": {"name": path.name, "size": len(data), "sha256": tree.sha256, "kind": tree.kind},
           "tree": tree.as_dict(), "images": images,
           "rules": ["read only and static: nothing is executed, installed or written (except images copied with --out)",
                     "partitions with a protected or sealed id are never opened; their id, place, size and checksum are listed",
                     "key-like members are listed by name and size, never hashed; the UPG3 manifest is never read"]}
    doc["guide"] = guide.look_inside(path, tree, images, makers, out).as_dict()
    doc["_blobs"] = blobs
    return doc


OUT_IMAGES = f"{nextsteps.OUT}/images"


def _add_next_steps(im: dict[str, Any], path: Path, blobs: dict[str, bytes]) -> None:
    """Commands for one image of the file; an image inside a package is copied out by `--out` first."""
    if im.get("format") != "mstar-image":
        return
    blob = next((b for b in blobs.values() if sha256(b) == im["sha256"]), None)
    if blob is None:
        return
    if (target := nextsteps.commands_target(path, blob)) is not None:
        im["next_steps"] = nextsteps.steps(target, blob, im["layout"], im["text"])
        return
    name = f"{im['sha256'][:16]}.bin"
    im["next_steps"] = [{"command": f"mstarfw triage {shlex.quote(str(path))} --out {OUT_IMAGES}", "why": f"copies this image out of the package ({OUT_IMAGES}/ must be new or empty)"},
                        {"command": f"mstarfw triage {OUT_IMAGES}/{name}", "why": "the next steps for the image itself"}]


def _path_of(root: Node, target: Node) -> str:
    def find(n: Node, acc: str) -> str | None:
        here = f"{acc}/{n.name}" if acc else n.name
        if n is target:
            return here
        for c in n.children:
            if (r := find(c, here)):
                return r
        return None

    return find(root, "") or target.name


def public(doc: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in doc.items() if not k.startswith("_")}
