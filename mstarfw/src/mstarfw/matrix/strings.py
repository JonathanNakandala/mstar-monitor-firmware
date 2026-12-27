"""Text sets of the applications: which printable strings exist in one firmware and not in another, and feature words.

ASCII strings of at least `min_len` printable characters. Log and debug format strings dominate (the SDK prints a
lot); the OSD menu text is not in this set for the KTC and Cooler Master images (see `mstarfw.osdtext`).
"""

from __future__ import annotations

import re

# feature name -> regex over a string (case-insensitive); counts are of distinct strings matching
FEATURES = {
    "HDR (any)": r"\bHDR",
    "PCHDR": r"PCHDR",
    "HDR10/PQ": r"HDR10|\bPQ\b|ST2084|ST 2084",
    "Dolby Vision": r"dolby|\bDV\b",
    "HLG": r"\bHLG\b",
    "DSC": r"\bDSC\b",
    "HDMI 2.1 / FRL": r"HDMI ?2\.1|\bFRL\b|HDMI21",
    "DP 2.x / UHBR": r"UHBR|DP ?2\.|DP20",
    "USB download": r"USB.{0,12}(download|update|upgrade)|download.{0,12}USB",
    "USB / KVM": r"\bKVM\b|\bUSB",
    "FreeSync / VRR": r"freesync|\bVRR\b|\bAMD\b|adaptive.?sync",
    "PIP / PBP": r"\bPIP\b|\bPBP\b",
    "Local dimming / FALD": r"\bFALD\b|local.?dimm|\bLD_",
    "Overdrive": r"overdrive|\bOD_|\bOD\b",
    "HDCP": r"HDCP",
    "Panel / eDP": r"\beDP\b|panel",
    "Thunderbolt / USB-C": r"thunderbolt|type.?c|\bTBT\b",
}


def ascii_strings(app: bytes, min_len: int = 6) -> set[str]:
    return {m.group().decode("latin-1") for m in re.finditer(rb"[ -~]{%d,}" % min_len, app)}


def diff_sets(a: set[str], b: set[str]) -> dict:
    return {"only_a": len(a - b), "only_b": len(b - a), "common": len(a & b), "a": len(a), "b": len(b),
            "jaccard": round(len(a & b) / len(a | b), 4) if a | b else 0.0}


def only_in(newer: set[str], older: set[str], limit: int = 40, pattern: str | None = None) -> list[str]:
    """Strings of `newer` not in `older`, longest first, optionally filtered by a case-insensitive regex."""
    rx = re.compile(pattern, re.I) if pattern else None
    items = [s for s in newer - older if not rx or rx.search(s)]
    return sorted(items, key=lambda s: (-len(s), s))[:limit]


def feature_matrix(sets: dict[str, set[str]]) -> dict:
    """{feature: {label: count of distinct matching strings}}."""
    out = {}
    for name, pat in FEATURES.items():
        rx = re.compile(pat, re.I)
        out[name] = {lab: sum(1 for s in ss if rx.search(s)) for lab, ss in sets.items()}
    return out
