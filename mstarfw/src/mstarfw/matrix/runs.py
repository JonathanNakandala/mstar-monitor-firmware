"""Shared byte runs between firmware images: pairwise application matrix, shifted-run detection, 8051 PM code.

A run is a stretch of bytes that two images have in common, found by `compare.shared_runs` (64-byte seeds at any
offset). "Shifted" means the run sits at a different offset in the two images; code that moved because something
before it grew is still the same code [I]. The matrix is directional only in its denominators: shared bytes are
counted in the first image, so the two fractions of a pair are reported side by side.
"""

from __future__ import annotations

from collections import Counter

from mstarfw.image import compare as cmp


def pair_stats(a: bytes, b: bytes, min_run: int = 256) -> dict:
    runs = cmp.shared_runs(a, b, min_run)
    total = sum(r["length"] for r in runs)
    deltas = Counter()
    for r in runs:
        deltas[r["b_offset"] - r["a_offset"]] += r["length"]
    dominant = deltas.most_common(1)[0][0] if deltas else 0
    shifted = sum(r["length"] for r in runs if r["b_offset"] - r["a_offset"] != dominant)
    return {"runs": len(runs), "shared_bytes": total, "of_a": round(total / len(a), 4) if a else 0.0,
            "of_b": round(total / len(b), 4) if b else 0.0, "same_offset_bytes": sum(r["length"] for r in runs if r["a_offset"] == r["b_offset"]),
            "dominant_shift": dominant, "shifted_bytes": shifted, "shifted_fraction_of_shared": round(shifted / total, 4) if total else 0.0,
            "largest_run": max((r["length"] for r in runs), default=0)}


def app_matrix(apps: dict[str, bytes], min_run: int = 256) -> dict:
    """Pairwise shared-run statistics of the applications, for every unordered pair."""
    labels = list(apps)
    pairs = {}
    for i, x in enumerate(labels):
        for y in labels[i + 1 :]:
            pairs[f"{x}|{y}"] = pair_stats(apps[x], apps[y], min_run)
    return {"labels": labels, "sizes": {k: len(v) for k, v in apps.items()}, "min_run": min_run, "pairs": pairs}


def shingle_coverage(a: bytes, b: bytes, k: int = 32) -> dict:
    """Fraction of `a` covered by k-byte windows that also occur anywhere in `b` (every offset in both).

    This is the loose measure for 8051 code, where changes are small and local: it also counts runs shorter than the
    256 bytes the application matrix needs. Exact windows only, so a changed address or constant breaks the cover for
    k bytes around it.
    """
    if len(a) < k or len(b) < k:
        return {"k": k, "covered": 0, "of_a": 0.0}
    seen = {b[i : i + k] for i in range(len(b) - k + 1)}
    mark = bytearray(len(a))
    for i in range(len(a) - k + 1):
        if a[i : i + k] in seen:
            mark[i : i + k] = b"\x01" * k
    covered = sum(mark)
    return {"k": k, "covered": covered, "of_a": round(covered / len(a), 4)}


def pm_code(data: bytes) -> dict[str, bytes]:
    """The 8051 PM program of each bank of an image, as {bank label: code bytes without the 0xFF fill}."""
    from mstarfw.image.facts import pm_layout

    return {f"bank{n + 1}": data[b["code_start"] : b["code_end"]] for n, b in enumerate(pm_layout(data))}


def pm_matrix(datas: dict[str, bytes], k: int = 32) -> dict:
    """Shingle coverage between the PM code of every pair of images, bank by bank (same bank index)."""
    code = {lab: pm_code(d) for lab, d in datas.items()}
    labels = list(datas)
    pairs = {}
    for i, x in enumerate(labels):
        for y in labels[i + 1 :]:
            for bank in sorted(set(code[x]) & set(code[y])):
                pairs[f"{x}|{y}|{bank}"] = {"a_bytes": len(code[x][bank]), "b_bytes": len(code[y][bank]),
                                            **shingle_coverage(code[x][bank], code[y][bank], k)}
    return {"labels": labels, "k": k, "pairs": pairs}
