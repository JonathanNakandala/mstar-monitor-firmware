"""Static derivation of a firmware image from an installer, for `library scan` (sources.json `derive` rule).

The one method so far is `zip-then-7z`: a self-extracting installer (Xceed stub) that carries a ZIP, one member of which
is a 7-Zip archive that holds the firmware image. Both layers are opened as DATA: the ZIP with Python's `zipfile` (which
finds the central directory behind the PE stub), the 7-Zip archive with the local `7zz` binary writing to standard output.
Nothing in the installer is executed, loaded or unpacked with an installer tool. Only the files the rule names are written,
into a git-ignored work directory; every other member is hashed in memory and discarded.

What is returned is hashes, names, sizes, a few version lines and the section names of a text member: no payload.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from mstarfw.core.errors import MstarfwError

METHOD = "zip-then-7z"
MEMBER_CAP = 64 << 20  # a layer member above this is listed, not read
PROBES = (b"MStar ISP Utility - South Bridge GPIO", b"SERDB", b"MSTAR", b"W25Q32", b"MX25", b"EN25")  # presence only


class DeriveError(MstarfwError):
    """The installer could not be opened statically (not a ZIP, no 7zz, member missing)."""


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sevenzip() -> str:
    exe = shutil.which("7zz") or shutil.which("7z")
    if not exe:
        raise DeriveError("7zz (or 7z) not found: needed to list and read the 7-Zip member; the installer is not executed")
    return exe


def _is_file(cur: dict[str, str]) -> bool:
    return "Path" in cur and "Size" in cur and not cur.get("Attributes", "").startswith("D")


def _seven_names(exe: str, archive: Path) -> list[tuple[str, int]]:
    out = subprocess.run([exe, "l", "-slt", "-y", "-bd", str(archive)], capture_output=True, text=True, timeout=120, check=False)
    if out.returncode != 0:
        raise DeriveError(f"7zz could not list {archive.name}: {out.stderr.strip()[:120]}")
    rows, cur = [], {}
    for line in out.stdout.splitlines():
        if not line.strip():
            if _is_file(cur):
                rows.append((cur["Path"], int(cur.get("Size", "0") or 0)))
            cur = {}
        elif " = " in line:
            k, v = line.split(" = ", 1)
            cur[k] = v
    if _is_file(cur):
        rows.append((cur["Path"], int(cur.get("Size", "0") or 0)))
    return rows


def _seven_read(exe: str, archive: Path, name: str) -> bytes:
    out = subprocess.run([exe, "e", "-so", "-y", "-bd", str(archive), name], capture_output=True, timeout=300, check=False)
    if out.returncode != 0:
        raise DeriveError(f"7zz could not read {name}: {out.stderr.decode(errors='replace').strip()[:120]}")
    return out.stdout


def _kv(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        k, sep, v = line.partition(":")
        if sep and k.strip() and v.strip() and k.strip() in ("Title", "Version", "OEM Version", "Computers", "Created"):
            out[k.strip()] = v.strip()
    return out


def run(exe_path: Path, rule: dict[str, Any], repo: Path) -> dict[str, Any]:
    """Derive the files named by `rule` from `exe_path`. Returns {members, installer, files}; `files` are the written paths."""
    if rule.get("method") == "pkg-expand-then-upg3-split":
        from mstarfw.image import derive_pkg

        return derive_pkg.run(exe_path, rule, repo, DeriveError)
    if rule.get("method") != METHOD:
        raise DeriveError(f"unknown derive method {rule.get('method')!r}")
    zname, want = rule["zip_member"], list(rule["extract"])
    into = (repo / rule["into"]).resolve()
    if repo.resolve() not in into.parents:
        raise DeriveError("derive target is outside the repository")
    exe = _sevenzip()
    members: list[dict[str, Any]] = []
    info: dict[str, Any] = {}
    seven_blob = b""
    try:
        z = zipfile.ZipFile(exe_path)
    except zipfile.BadZipFile as e:
        raise DeriveError(f"{exe_path.name}: no embedded ZIP ({e})") from e
    with z:
        for zi in sorted((i for i in z.infolist() if not i.is_dir()), key=lambda i: i.filename):
            row: dict[str, Any] = {"name": zi.filename, "size": zi.file_size, "in": "zip"}
            if zi.file_size > MEMBER_CAP or zi.flag_bits & 1:
                members.append(row)
                continue
            blob = z.read(zi)
            row["sha256"] = _sha(blob)
            members.append(row)
            if zi.filename == zname:
                seven_blob = blob
            if zi.filename == rule.get("info_member"):
                info["version_info"] = _kv(blob.decode("latin-1"))
    if not seven_blob:
        raise DeriveError(f"{exe_path.name}: ZIP member {zname} not found")
    files: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="mstarfw-derive-") as tmp:
        arc = Path(tmp) / "inner.7z"
        arc.write_bytes(seven_blob)
        names = _seven_names(exe, arc)
        probes: dict[str, bool] = {}
        for name, size in sorted(names):
            if "/" in name or "\\" in name or name.startswith("."):
                raise DeriveError(f"refusing a 7z member name with a path: {name!r}")
            blob = _seven_read(exe, arc, name) if size <= MEMBER_CAP else b""
            row = {"name": name, "size": size, "in": f"7z:{zname}"}
            if blob:
                row["sha256"] = _sha(blob)
            members.append(row)
            low = name.lower()
            if low.endswith(".ini"):
                info["ini_sections"] = re.findall(r"^\[([^\]\r\n]+)\]", blob.decode("latin-1"), re.M)
            elif low.endswith(".exe") and blob:
                for p in PROBES:
                    probes[p.decode()] = p in blob
                info["flasher_name"] = name
            if name in want:
                into.mkdir(parents=True, exist_ok=True)
                dest = into / name
                if not dest.exists() or dest.read_bytes() != blob:
                    dest.write_bytes(blob)
                files.append({"name": name, "path": str(dest.relative_to(repo.resolve())), "sha256": row["sha256"], "size": size})
        if probes:
            info["flasher_strings_present"] = sorted(k for k, v in probes.items() if v)
    missing = [w for w in want if w not in {f["name"] for f in files}]
    if missing:
        raise DeriveError(f"7z member(s) not found: {', '.join(missing)}")
    info["executed"] = False
    info["method"] = f"{METHOD}: python zipfile on the embedded ZIP, 7zz to stdout for the 7-Zip member; nothing executed"
    return {"members": members, "installer": info, "files": files}
