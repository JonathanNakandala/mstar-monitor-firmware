"""`pkg-expand-then-upg3-split` derive method: a macOS flat `.pkg` whose payload holds a UPG3 update file.

Read only, in memory: the xar archive, the gzip+cpio Payload and the UPG3 outer structure are opened as DATA by
`mstarfw.unpack`; every non-key-like member is hashed in memory, and only the payload copies the rule names are written, into
a git-ignored work directory. The UPG3 manifest is not read, no key blob is used, no script or binary is executed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mstarfw.unpack import cpio, upg3, xar
from mstarfw.unpack.limits import DEFAULT, UnpackError, inflate, sha256_hex
from mstarfw.unpack.walk import KEYLIKE

METHOD = "pkg-expand-then-upg3-split"
SKIP_ROWS = "/Resources/help/"  # help pages and pictures: counted, not listed


def run(pkg_path: Path, rule: dict[str, Any], repo: Path, err: type[Exception]) -> dict[str, Any]:
    into = (repo / rule["into"]).resolve()
    if repo.resolve() not in into.parents:
        raise err("derive target is outside the repository")
    want: dict[str, str] = dict(rule["extract"])  # payload copy name (copy-A) -> output file name
    for out_name in want.values():
        if "/" in out_name or "\\" in out_name or out_name.startswith("."):
            raise err(f"refusing an output name with a path: {out_name!r}")
    try:
        outer = xar.members(pkg_path.read_bytes(), DEFAULT)
        payloads = [m for m in outer if m.name.endswith("/Payload") and m.data]
        if not payloads:
            raise err("no Payload member in the package")
        members: list[dict[str, Any]] = [{"name": m.name, "size": m.size, "in": "xar", **({"sha256": m.sha256} if m.sha256 else {})} for m in outer if m.kind == "file"]
        info: dict[str, Any] = {}
        upg_blob, upg_name, helped = None, None, 0
        for p in payloads:
            for m in cpio.members(inflate(p.data or b"", DEFAULT, what="Payload"), DEFAULT):
                if m.kind != "file":
                    continue
                if SKIP_ROWS in "/" + m.name:
                    helped += 1
                    continue
                key = bool(KEYLIKE.search(m.name))  # key-like names: size only, never hashed
                row = {"name": m.name, "size": m.size, "in": f"cpio:{p.name}"}
                if m.sha256 and not key:
                    row["sha256"] = m.sha256
                members.append(row)
                if m.name == rule["payload"]:
                    upg_blob, upg_name = m.data, m.name
        if helped:
            info["help_files_not_listed"] = helped
        if upg_blob is None:
            raise err(f"payload member {rule['payload']} not found")
        d = upg3.describe(upg_blob)
        info["upg3"] = {k: d[k] for k in ("format_version", "manifest_length", "payload_length", "split_rule", "manifest")}
        copies = dict(upg3.copies(upg_blob))
        files = []
        into.mkdir(parents=True, exist_ok=True)
        for copy, out_name in want.items():
            if copy not in copies:
                raise err(f"UPG3 payload copy {copy} not found (have {', '.join(copies)})")
            blob = copies[copy]
            dest = into / out_name
            if not dest.exists() or dest.read_bytes() != blob:
                dest.write_bytes(blob)
            sha = sha256_hex(blob)
            members.append({"name": f"{upg_name}#{copy}", "size": len(blob), "in": "upg3", "sha256": sha})
            files.append({"name": out_name, "path": str(dest.relative_to(repo.resolve())), "sha256": sha, "size": len(blob)})
    except UnpackError as e:
        raise err(str(e)) from e
    info["executed"] = False
    info["method"] = f"{METHOD}: xar TOC, gzip, cpio and the UPG3 outer header read as data in memory; manifest and key-like members not read; nothing executed"
    return {"members": members, "installer": info, "files": files}
