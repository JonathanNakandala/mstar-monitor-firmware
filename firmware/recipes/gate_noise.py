"""gate.py: what of the recorded writes can be judged. Register, EEPROM and flash observations depend on where the tick falls
in the firmware's code, which a patch changes by costing instructions. Stock is therefore run several times with that phase
shifted; a field that differs between stock runs is not judged, an observation that only some stock runs have is not judged,
and both are counted and listed in the report. The other observations (state, picture, DDC replies, ...) stay strict, with one exception that is listed: a patched value that a
shifted stock run also produced is timing, not the patch."""
from __future__ import annotations

import re

EFFECT = (":mmio/", ":eeprom", ":flash", ":i2c/", ":queue/")
# The record of one register in a probe scenario (regs_report): <scenario>/<label>/0x...[@bank]. The same kind of write record.
PROBE_REG = re.compile(r"/0x[0-9a-f]{8}(@[0-9a-f]{2})?$")
# The address register of the application's bridge to 8051 XDATA. Its last value is the address
# of whichever access came last before the run stopped, so it says where the run stopped. Only that field is left out.
ADDRESS_LATCH = "/0xa0007804"


def without_latch_last(obs: dict) -> dict:
    return {k: {f: x for f, x in v.items() if f != "last"} if k.endswith(ADDRESS_LATCH) and isinstance(v, dict) else v
            for k, v in obs.items()}


def is_effect(key: str) -> bool:
    return any(part in key for part in EFFECT) or PROBE_REG.search(key) is not None


def denoise(variants: list[dict], patched: dict) -> tuple[dict, dict, dict]:
    """(stock, patched, notes): `variants` are the observations of the stock runs, the unshifted one first."""
    variants = [without_latch_last(v) for v in variants]
    stock, patched = dict(variants[0]), without_latch_last(patched)
    notes: dict = {"not_judged": [], "partly_judged": [], "strict_unstable_on_stock": [], "strict_as_shifted_stock": []}
    for key in sorted(set().union(*variants)):
        values = [v.get(key) for v in variants]
        present = [key in v for v in variants]
        same = all(present) and all(x == values[0] for x in values)
        if same:
            continue
        if not is_effect(key):
            notes["strict_unstable_on_stock"].append(key)
            seen = [v[key] for v in variants if key in v]
            if key in stock and key in patched and patched[key] != stock[key] and patched[key] in seen:
                patched[key] = stock[key]
                notes["strict_as_shifted_stock"].append(key)
            continue
        fields: list = []
        if all(present) and all(isinstance(x, dict) for x in values):
            fields = [f for f in values[0] if all(x.get(f) == values[0][f] for x in values)]
        # `more` alone says nothing: without one stable field about the writes there is nothing to judge.
        if not set(fields) - {"more"}:
            stock.pop(key, None)
            patched.pop(key, None)
            notes["not_judged"].append(key)
            continue
        stock[key] = {f: values[0][f] for f in fields}
        if isinstance(patched.get(key), dict):
            patched[key] = {f: patched[key].get(f) for f in fields}
        notes["partly_judged"].append(f"{key}: only {', '.join(fields)}")
    return stock, patched, notes
