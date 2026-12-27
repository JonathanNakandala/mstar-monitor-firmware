#!/usr/bin/env python3
"""Build what the emulator's loader tests need: the modules of test_modules/, most of them faulty on purpose, and the map of the
loader's blocks.

    poetry run python firmware/loader/build_test_modules.py      # writes firmware/loader/out/

For the emulator only: none of these goes on a monitor. Needs your own dump and the tool copies of
`compiler/patchkit/patch.py --setup`.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import asm  # noqa: E402
import build_loader as loader  # noqa: E402
import patch  # noqa: E402
from fwtool import module  # noqa: E402


def build(source: Path, app_id: int) -> bytes:
    return module.pack(asm.build(f"test_{source.stem}", source.read_text(), {"text": module.LOAD}, {})["text"], app_id)


def main() -> int:
    try:
        app_id = module.build_id(patch.stock_image().read_bytes())
        modules = {source.stem: build(source, app_id) for source in sorted((HERE / "test_modules").glob("*.s"))}
        where = loader.build()[1]
    except patch.PatchError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    loader.OUT.mkdir(exist_ok=True)
    for name, packed in modules.items():
        (loader.OUT / f"{name}.module").write_bytes(packed)
    (loader.OUT / "safe_loader.map.json").write_text(json.dumps({k: hex(v) for k, v in where.items()}, indent=1) + "\n")
    print(f"{len(modules)} test modules and safe_loader.map.json in {loader.OUT.relative_to(asm.ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
