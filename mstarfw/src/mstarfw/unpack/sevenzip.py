"""7z reader through the local `7zz` binary writing member bytes to standard output. Nothing is executed
from the archive; `7zz` only lists and decodes. Sizes are checked from the listing before any member is read."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from mstarfw.unpack.limits import DEFAULT, Budget, Limits, Member, UnpackError, check_ratio, clean_name, name_problem, sha256_hex

MAGIC = b"7z\xbc\xaf\x27\x1c"


def sniff(data: bytes) -> bool:
    return data[:6] == MAGIC


def tool() -> str:
    exe = shutil.which("7zz") or shutil.which("7z")
    if not exe:
        raise UnpackError("7zz (or 7z) not found: needed to read a 7-Zip archive; nothing is executed from the archive")
    return exe


def _listing(exe: str, arc: Path) -> list[dict[str, str]]:
    out = subprocess.run([exe, "l", "-slt", "-y", "-bd", str(arc)], capture_output=True, text=True, timeout=120, check=False)
    if out.returncode != 0:
        raise UnpackError(f"7zz could not list the archive: {out.stderr.strip()[:120]}")
    rows, cur = [], {}
    for line in out.stdout.splitlines() + [""]:
        if not line.strip():
            if "Path" in cur and "Size" in cur:
                rows.append(cur)
            cur = {}
        elif " = " in line:
            k, v = line.split(" = ", 1)
            cur[k] = v
    return rows


def _read(exe: str, arc: Path, name: str, size: int) -> bytes:
    with subprocess.Popen([exe, "e", "-so", "-y", "-bd", str(arc), name], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as p:
        assert p.stdout is not None
        blob = p.stdout.read(size + 1)  # never more than the listed size
        if len(blob) > size:
            p.kill()
            raise UnpackError(f"7z member {name}: more bytes than listed")
        p.wait(timeout=300)
        if p.returncode != 0:
            raise UnpackError(f"7zz could not read {name}")
    return blob


def members(data: bytes, lim: Limits = DEFAULT) -> list[Member]:
    exe = tool()
    out, budget = [], Budget(lim)
    with tempfile.TemporaryDirectory(prefix="mstarfw-7z-") as tmp:
        arc = Path(tmp) / "in.7z"
        arc.write_bytes(data)
        rows = _listing(exe, arc)
        for r in rows:
            budget.take(int(r.get("Size") or 0), "7z")
        for r in rows:
            name, size = r["Path"], int(r.get("Size") or 0)
            attrs = r.get("Attributes", "")
            is_dir = attrs.startswith("D") or r.get("Folder") == "+"
            link = bool(r.get("Symbolic Link")) or r.get("Link") not in (None, "") or (len(attrs) > 1 and attrs.startswith("L"))
            bad = name_problem(name)
            m = Member(clean_name(name) if not bad else name, size, "dir" if is_dir else ("symlink" if link else "file"))
            if bad:
                m.refused = bad
            elif link:
                m.refused = "symlink (never followed)"
            elif r.get("Encrypted") == "+":
                m.refused = "encrypted member (not read)"
            elif not is_dir:
                check_ratio(size, len(data), lim, f"7z member {name}")
                m.data = _read(exe, arc, name, size)
                if len(m.data) != size:
                    raise UnpackError(f"7z member {name}: size differs from the listing")
                m.sha256 = sha256_hex(m.data)
            out.append(m)
    return out
