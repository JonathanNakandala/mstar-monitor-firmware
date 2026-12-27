"""Stock and patched images and probes for the backlight tests (both recipes), without the gate."""
import contextlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "firmware/recipes"))
import compare  # noqa: E402


@contextlib.contextmanager
def images(names: list[str]):
    """`images(recipe names)(tag)` gives an `open_probe` of the stock image or of the image with those patches."""
    pokes = [f".mstarfw/patchkit/out/{n}/pokes.json" for n in names]
    if not all((ROOT / p).is_file() for p in pokes) or not (compare.BIN / "emu").is_file():
        import pytest

        pytest.skip(f"build {names} with patch.py first, and run compare.py on any recipe once (firmware/recipes/README.md)")
    compare.prepare()
    bin_dir = compare.BIN
    out = compare.out_dir(f"backlight-test-{'-'.join(names)}")
    built = {"stock": compare.STOCK, "patched": compare.build(_merged(names, out, pokes), out, bin_dir)[0]}
    registers = compare.register_table(out)  # with the two LED registers that the send path reads
    opened = []

    def opener(tag: str):
        def open_probe():
            opened.append(compare.Probe(bin_dir, built[tag], out / f"probe_{tag}_{len(opened)}.log", registers))
            return opened[-1]

        return open_probe

    try:
        yield opener
    finally:
        for p in opened:
            p.close()
            p.p.stdout.close()


def _merged(names: list[str], work: Path, pokes: list[str]) -> dict:
    """One poke list of several patches; the shared heap reservation word appears once, other overlaps are refused."""
    import json

    merged, seen = [], {}
    for path in pokes:
        for e in json.loads((ROOT / path).read_text()):
            key = (int(str(e["addr"]), 0), len(e["new"]))
            if key in seen:
                assert seen[key] == e["new"], f"patches disagree at {key[0]:#x}"
                continue
            seen[key] = e["new"]
            merged.append(e)
    out = work / f"{'+'.join(names)}.pokes.json"
    out.write_text(json.dumps(merged))
    return {"name": "-".join(names), "pokes_file": str(out)}
