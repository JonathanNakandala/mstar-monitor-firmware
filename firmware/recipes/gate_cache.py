"""gate.py: stock results kept across patches.

A stock result may be reused only if nothing it depends on has changed, so the key is made of contents, never of times or of a
patch's name: the emulator binaries, the gate's own code, the stock image and application, the emulator's data folder, the register
table, the scenario with every file it names (and the files those name), the tick-period shift, the EMU* environment, and for
python scenarios the packages they import. Nothing of the patched side goes in, because a stock run gets none of it.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
from importlib import metadata
from pathlib import Path

import compare

SCHEMA = "gate-stock/3"
DATA = "emulator-rs/data"
DELL_TABLE = f"{DATA}/boards/dell-up2718q/registers.json"
# What importing compare.py pulls in from outside this folder (test_gate_cache.py checks the list).
IMPORTED = ("compiler/flashfit.py", "compiler/patchkit/source.py")
# What a python scenario may load: any module of the recipes, and the dimming model.
PYTHON_DEPS = ("firmware/recipes", "simulators/fald_sim")


def emulator_env() -> dict:
    """The environment of an emulator process: the register table is named, so that the file read is the one in the key and not
    the one beside the sources the binary was built from."""
    return {"EMU_REGISTERS_JSON": str(compare.ROOT / DELL_TABLE), **os.environ}


def sha(path: Path) -> str:
    try:
        if path.exists() and compare.DUMP.exists() and path.samefile(compare.DUMP):
            path = compare.STOCK  # the dump without the places that are never read
        with path.open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()
    except (FileNotFoundError, IsADirectoryError):
        return "<absent>"


def tree(folder: str, pattern: str = "*", skip: str | None = None) -> dict:
    root = compare.ROOT / folder
    found = {p.relative_to(root).as_posix(): p for p in root.rglob(pattern) if p.is_file() and "__pycache__" not in p.parts}
    return {f"{folder}/{n}": sha(p) for n, p in sorted(found.items()) if not (skip and n.startswith(skip))}


def strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)


def documents(path: Path) -> list:
    """The JSON values of a .json or .jsonl file; nothing for any other file or for a line that is not JSON."""
    if path.suffix not in (".json", ".jsonl"):
        return []
    text = path.read_text(errors="replace")
    out = []
    for part in [text] if path.suffix == ".json" else text.splitlines():
        try:
            out.append(json.loads(part))
        except json.JSONDecodeError:
            pass
    return out


def references(scenario: dict) -> dict:
    """{path: hash} of every existing file a string of the scenario names, followed through JSON files."""
    found: dict = {}
    todo = [(scenario, compare.ROOT)]
    while todo:
        value, beside = todo.pop()
        for s in strings(value):
            if not s or len(s) > 500 or "\n" in s or "{SCRATCH}" in s:
                continue
            for base in (compare.ROOT, beside):
                p = base / s
                try:
                    if str(p) in found or not p.is_file():
                        continue
                except OSError:
                    continue
                found[str(p)] = sha(p)
                todo += [(doc, p.parent) for doc in documents(p)]
    return {os.path.relpath(p, compare.ROOT): h for p, h in found.items()}


def environment() -> dict:
    out = {}
    for name, value in sorted(os.environ.items()):
        if name.startswith("EMU"):
            # A variable naming a file counts by the file's content; where the file lies does not matter.
            out[name] = f"file:{sha(Path(value))}" if os.path.isfile(value) else value
    return out


def key_parts(scenario: dict, bin_dir: Path, registers: Path | None, skew: int = 0) -> dict:
    here = compare.HERE
    code = [*here.glob("*.py"), *(here / "scenarios").glob("*.py"), *(compare.ROOT / n for n in IMPORTED)]
    parts = {
        "schema": SCHEMA,
        "python": sys.version,
        "binaries": {n: sha(bin_dir / n) for n in ("emu", "examples/recipe_probe")},
        "code": {p.relative_to(compare.ROOT).as_posix(): sha(p) for p in sorted(code)},
        "images": {"stock": sha(compare.STOCK), "app": sha(compare.APP)},
        "data": tree(DATA, skip="scenarios/"),  # a scenario file counts for the scenarios that name it
        "registers": sha(registers) if registers else None,
        "scenario": scenario,
        "files": references(scenario),
        "skew": skew,
        "env": environment(),
    }
    if scenario["kind"] == "python":
        parts["imports"] = {k: v for folder in PYTHON_DEPS for k, v in tree(folder, "*.py").items() if "/tests/" not in k}
        parts["numpy"] = metadata.version("numpy")
    return parts


def stock_key(scenario: dict, bin_dir: Path, registers: Path | None, skew: int = 0) -> str:
    return hashlib.sha256(json.dumps(key_parts(scenario, bin_dir, registers, skew), sort_keys=True).encode()).hexdigest()


def cached(cache: Path, scenario: dict, bin_dir: Path, registers: Path | None, use: bool, skew: int, run) -> dict:
    """The stored result of this key, or `run()` stored under it. A result with errors is not stored, nor one during whose run
    an input changed."""
    key = stock_key(scenario, bin_dir, registers, skew)
    suffix = f"-skew{skew:+d}" if skew else ""
    path = cache / f"{scenario['name']}{suffix}-{key[:32]}.json"
    if use:
        try:
            return {**json.loads(path.read_text()), "cached": True}
        except (OSError, json.JSONDecodeError):
            pass
    res = run()
    if not res["errors"] and stock_key(scenario, bin_dir, registers, skew) == key:
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=cache, suffix=".tmp", delete=False) as tmp:
            tmp.write(json.dumps(res))
        os.replace(tmp.name, path)
    return res
