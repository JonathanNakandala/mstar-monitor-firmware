"""ZIP reader, also for a Windows self-extractor (PE stub + embedded ZIP: Python's zipfile finds the central directory).

The stub's program is never run or loaded; it is only bytes in front of the ZIP. Encrypted members, symlinks and
bombs are refused (listed with a reason); names with a path or `..` are refused.
"""

from __future__ import annotations

import io
import stat
import zipfile

from mstarfw.unpack.limits import DEFAULT, Budget, Limits, Member, UnpackError, check_ratio, clean_name, name_problem, sha256_hex


def sniff(data: bytes) -> str | None:
    """'zip' for a plain ZIP, 'exe-zip' for a PE (MZ) file that carries a ZIP central directory, else None."""
    if data[:4] == b"PK\x03\x04" or data[:4] == b"PK\x05\x06":
        return "zip"
    if data[:2] == b"MZ" and data.rfind(b"PK\x05\x06", max(0, len(data) - (1 << 20))) >= 0:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                return "exe-zip" if z.infolist() else None
        except zipfile.BadZipFile:
            return None
    return None


def members(data: bytes, lim: Limits = DEFAULT) -> list[Member]:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise UnpackError(f"zip: {e}") from e
    budget, out = Budget(lim), []
    with z:
        for zi in z.infolist():
            budget.take(zi.file_size, "zip")
            is_dir = zi.is_dir()
            link = stat.S_ISLNK(zi.external_attr >> 16)
            bad = name_problem(zi.filename)
            m = Member(clean_name(zi.filename) if not bad else zi.filename, zi.file_size, "dir" if is_dir else ("symlink" if link else "file"))
            if bad:
                m.refused = bad
            elif link:
                m.refused = "symlink (never followed)"
            elif zi.flag_bits & 1:
                m.refused = "encrypted member (not read)"
            elif not is_dir:
                check_ratio(zi.file_size, zi.compress_size, lim, f"zip member {zi.filename}")
                with z.open(zi) as f:
                    blob = f.read(lim.max_member + 1)  # the declared size is not trusted
                if len(blob) != zi.file_size:
                    raise UnpackError(f"zip member {zi.filename}: size differs from the directory entry")
                m.data, m.sha256 = blob, sha256_hex(blob)
            out.append(m)
    return out
