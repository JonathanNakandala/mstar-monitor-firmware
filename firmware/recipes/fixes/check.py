"""Inputs for the patch kit: those of ddc_checks, standby_race and freesync_limit as they are, plus the start-up check on the
stock settings check. The instruction blocks of standby_race and freesync_limit must be in patch.toml as their recipes have them.

The clamp must change nothing when every stored table byte is 0..2, and store 2 over each byte above it before stock runs."""

import importlib.util
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent


def recipe(name):
    spec = importlib.util.spec_from_file_location(f"{name}_check", HERE.parent / name / "check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ddc, standby, freesync = recipe("ddc_checks"), recipe("standby_race"), recipe("freesync_limit")


def instructions(name):
    return tomllib.loads((HERE.parent / name / "patch.toml").read_text())["instructions"]


SANITISER = 0x264C1B
SETTINGS = 0x4EDC60  # *0x3bfd70 in the main-loop state
FIRST_TABLE_BYTE = SETTINGS + 0x1CEB + 1
# name: {(input, window): stored byte}
CLAMP_CASES = {
    "clamp-legal": {(0, 0): 0, (1, 0): 1, (3, 3): 2},
    "clamp-input0": {(0, 0): 0x0B},
    "clamp-input1": {(1, 0): 0xFF},
    "clamp-input3-window3": {(3, 3): 3},
}

# The window signal reset calls the frame sync routine, which freesync_limit hooks. For the standby vectors that routine returns
# at once (bt.jr r9, in both images): it has its own vectors, and the tracer reads the jump back from the cave into it,
# seen from a caller, as a call with a foreign stack frame.
FRAME_SYNC_RETURNS = {"addr": 0x2233EE, "hex": "8529"}

# The function with the changed call. As a bare vector it does not get as far as that call (it waits on the OSD first), so
# it is only run for ABI and stack; check_behaviour.py proves what the call does on a booted machine.
EXECUTOR = 0x270B92


def address(record):
    return FIRST_TABLE_BYTE + record[0] * 0x8C + record[1] * 0x23


def vectors():
    out = ddc.vectors()
    for name, bytes_ in CLAMP_CASES.items():
        mem = [{"addr": address(record), "hex": f"{value:02x}"} for record, value in bytes_.items()]
        out.append({"name": name, "entry": SANITISER, "args": [], "mem": mem})
    out.append(
        {"name": "reset-executor", "entry": EXECUTOR, "args": [], "mem": [], "may_not_return": True}
    )
    out += [{**v, "mem": [*v["mem"], FRAME_SYNC_RETURNS]} for v in standby.vectors()]
    return out + freesync.vectors()


def judge(vecs, stock, patched):
    problems = ddc.judge(vecs, stock, patched)
    for module in (standby, freesync):
        names = {v["name"] for v in module.vectors()}
        own = [k for k, v in enumerate(vecs) if v["name"] in names]
        if len(own) != len(names):
            problems.append(f"{module.__name__}: {len(own)} of {len(names)} cases ran")
        problems += module.judge(*([rows[k] for k in own] for rows in (vecs, stock, patched)))
    ours = instructions("fixes")
    problems += [f"patch.toml: the block at {b['at']:#x} of {name} is missing or differs"
                 for name in ("standby_race", "freesync_limit") for b in instructions(name) if b not in ours]
    for v, x, y in zip(vecs, stock, patched):
        stored = CLAMP_CASES.get(v["name"])
        if stored is None:
            continue
        ours = {address(r) for r, value in stored.items() if value > 2}
        a, b = ddc.seen(x), ddc.seen(y)
        written = {e[1] for e in b["RAM stores"]}
        if ours - written:
            problems.append(f"{v['name']}: {len(ours - written)} bad bytes not stored over")
        # stock bounds input 0 itself; for the other inputs only the patch may write the byte
        if {address(r) for r, value in stored.items() if value > 2 and r[0]} & {
            e[1] for e in a["RAM stores"]
        }:
            problems.append(f"{v['name']}: stock stores over the byte too, the case shows nothing")
        if x["fault"] or y["fault"]:
            problems.append(f"{v['name']}: fault stock {x['fault']}, patched {y['fault']}")
        if not ours and (a != b or x["r3"] != y["r3"]):
            problems.append(f"{v['name']}: differs from stock with legal bytes")
    return problems
