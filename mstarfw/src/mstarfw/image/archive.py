"""`mstarfw identify --archive DIR`: triage every package in a firmware archive (Dough layout) in one table.

Read only. For each ZIP (or loose .bin) under DIR: sha256, whether it matches MANIFEST.csv (if the archive has one),
whether the ZIP CRCs pass, and what the firmware inside is. Only MStar images are parsed; Realtek RTD2739 and
8051 / Fresco Logic images and USB updaters are fingerprinted by strings or member names and are NOT parsed.
"""

from __future__ import annotations

import csv
import re
import zipfile
import zlib
from pathlib import Path

from mstarfw.image import identify as ident_mod
from mstarfw.core.io import sha256

FAMILY_NOTE = {
    "mstar-image": "parsed (partition table, checksums)",
    "realtek-rtd2739": "fingerprint only (strings); not parsed",
    "8051-fresco-logic": "fingerprint only (strings); not parsed",
    "raw-8051": "raw 8051 flash image, no MStar descriptor; not parsed",
    "usb-updater": "member names only; nothing opened",
    "7z-wrapped-image": "member names only; the 7z is not opened",
    "lfs-pointer": "Git LFS pointer, not firmware",
    "unknown": "not recognised",
}


def _manifest(root: Path) -> dict[str, dict]:
    f = root / "MANIFEST.csv"
    if not f.exists():
        return {}
    with f.open(newline="") as fh:
        return {r["local_path"]: r for r in csv.DictReader(fh)}


def _version_from_name(name: str) -> str | None:
    m = re.search(r"(?:_v?(\d+\.\d+\.\d+)|[_-](?:fw_)?(\d{3,4}(?:-Beta\d+)?)(?:\.|_))", name, re.I)
    return (m.group(1) or m.group(2)) if m else None


def _norm(v: str) -> str:
    m = re.fullmatch(r"[Vv.]*(\d+)\.(\d+)\.(\d+)", v)
    return f"{m[1]}{m[2]}{int(m[3]):02d}" if m else re.sub(r"\D", "", v)


def classify(path: Path) -> dict:
    """family, version, details for one package; never raises on a bad file."""
    data = path.read_bytes()
    r = ident_mod.identify(data)
    row = {"size": len(data), "sha256": sha256(data), "family": "unknown", "model": None, "version": None, "image_checks": None,
           "parsed": False, "members": None}
    if r.kind == "lfs-pointer":
        row["family"] = "lfs-pointer"
        return row
    inner = r.details.get("inner", r.details) if r.kind == "zip" else {"kind": r.kind, **r.details}
    if r.kind == "zip":
        row["members"] = r.details.get("members") or [r.details.get("member")]
    kind = inner.get("kind")
    if kind == "mstar-image":
        row["family"], row["parsed"] = "mstar-image", True
        chk = inner.get("checks") or {}
        row["image_checks"] = "ok" if chk and all(chk.values()) else "FAIL"
    elif inner.get("fingerprint"):
        fp = inner["fingerprint"]
        row.update(family=fp["family"], model=fp.get("model"), image_version=fp.get("version"))
    elif inner.get("family"):
        row["family"] = inner["family"]
    elif kind in ("mst-bitmaps", "mst-strings", "tnof-font"):
        row["family"] = kind
    if r.kind == "zip" and row["family"] == "unknown" and r.details.get("members"):
        row["family"] = ident_mod.classify_zip_members(r.details["members"]) or "unknown"
    return row


def _zip_crc(p: Path) -> tuple[bool | None, list[str]]:
    """(do the CRCs of the readable members pass, names of encrypted members). None: nothing could be checked, or not all of it."""
    with zipfile.ZipFile(p) as z:
        locked = [i.filename for i in z.infolist() if i.flag_bits & 1]
        for i in z.infolist():
            if not i.flag_bits & 1:
                with z.open(i) as f:
                    while f.read(1 << 20):  # reading to the end checks the CRC
                        pass
    return (None if locked else True), locked


def triage(root: Path) -> list[dict]:
    root = root.resolve()
    manifest = _manifest(root)
    out = []
    for p in sorted([*root.rglob("*.zip"), *root.rglob("*.bin")]):
        if any(part.startswith(".") for part in p.relative_to(root).parts):
            continue
        rel = str(p.relative_to(root))
        try:
            row = classify(p)
        except Exception as e:  # a damaged package must not stop the triage
            row = {"size": p.stat().st_size, "sha256": None, "family": "error", "model": None, "version": None,
                   "image_checks": None, "parsed": False, "members": None, "error": str(e)[:120]}
        row["path"] = rel
        zip_ok, locked = None, []
        if p.suffix == ".zip":
            try:
                zip_ok, locked = _zip_crc(p)
            except (zipfile.BadZipFile, zlib.error, OSError, NotImplementedError):
                zip_ok = False
        if locked:
            row["encrypted_members"] = locked
        m = manifest.get(rel)
        sha_ok = None if m is None else (row["sha256"] == m["sha256"])
        row.update(zip_crc=zip_ok, manifest_sha=sha_ok, vendor_hash=(m or {}).get("vendor_hash_match"))
        if m:
            row["version"] = m.get("version")
            row["manifest_models"] = m.get("models")
            row["component"] = m.get("component")
            row["model"] = row["model"] or m.get("models")
        row["package_version"] = row["version"] or _version_from_name(p.name)
        iv = row.get("image_version")
        row["version"] = iv or row["package_version"]
        row["version_mismatch"] = bool(iv and row["package_version"] and _norm(iv) != _norm(row["package_version"]))
        # verified: the file is byte-for-byte what the manifest recorded and the ZIP CRCs pass; says nothing about safety
        row["verified"] = bool(sha_ok) and zip_ok is not False if m else None
        out.append(row)
    return out


def render(rows: list[dict]) -> str:
    head = f"{'file':<62} {'family':<18} {'model':<16} {'version':<17} {'size':>9} {'sha256':<12} {'verified':<9} parse"
    lines = [head]
    for r in rows:
        ver = {True: "yes", False: "NO", None: "no-manifest"}[r["verified"]]
        parse = FAMILY_NOTE.get(r["family"], "")
        if r.get("image_checks"):
            parse += f", image checks {r['image_checks']}"
        lines.append(f"{r['path'].removeprefix('downloads/')[-62:]:<62} {r['family']:<18} {str(r['model'] or '-')[:16]:<16} {(str(r['version'] or '-') + ('*' if r.get('version_mismatch') else ''))[:17]:<17} "
                     f"{r['size']:>9} {(r['sha256'] or '-')[:12]:<12} {ver:<9} {parse}")
    fam: dict[str, int] = {}
    for r in rows:
        fam[r["family"]] = fam.get(r["family"], 0) + 1
    lines.append(f"{len(rows)} packages: " + ", ".join(f"{n} {k}" for k, n in sorted(fam.items())))
    for r in rows:
        if r.get("version_mismatch"):
            lines.append(f"* {r['path']}: the version string inside the image ({r['version']}) differs from the package version ({r['package_version']})")
    for r in rows:
        if r.get("encrypted_members"):
            lines.append(f"! {r['path']}: {len(r['encrypted_members'])} encrypted member(s) not read: {', '.join(r['encrypted_members'])}; ZIP CRCs not checked for them")
    lines.append("verified = sha256 equals MANIFEST.csv and the ZIP CRCs pass (integrity, not safety). Only mstar-image is parsed; "
                 "every other family is named from strings or member names and its format is not read.")
    return "\n".join(lines)
