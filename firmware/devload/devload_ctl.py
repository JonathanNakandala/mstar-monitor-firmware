#!/usr/bin/env python3
"""Compile a function and send it to a monitor in developer mode (README.md). Never tried on a monitor.

    devload_ctl.py build  FILE.c                      compile only
    devload_ctl.py send   FILE.c --hook value         compile and upload    (needs --execute)
    devload_ctl.py status | log | stop                                      (need --execute)

Without --execute nothing is opened or sent. Developer mode is armed only at the monitor, by holding SELECT; there is no
message that arms it. Before an upload the monitor must answer a status request as developer mode does: stock firmware,
a normal build and a disarmed developer build answer with the null message, and then nothing more is sent.
The live build answers the status too; it refuses the upload's first message, which has another length there.
"""

import argparse
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parents[1] / "calibration"))
from usb.ddcci import parse_reply  # noqa: E402
from usb.messages import ERRORS, OPCODE, STATES, HidTransport, Stop, payload  # noqa: E402

LLVM = Path("/opt/homebrew/opt/llvm/bin")
ABI, CHUNK, CODE_MAX = 1, 24, 2048
STATUS, BEGIN, DATA, COMMIT, STOP, LOG = range(6)
HOOKS = {"tick": 1, "value": 2, "curve": 3}
RESULTS = ["ok", "bad instruction", "bad address", "misaligned", "out of fuel", "bad call"]


def tool(name: str) -> str:
    local = LLVM / name
    found = str(local) if local.is_file() else shutil.which(name)
    if not found:
        raise Stop(f"{name} not found (a clang with the riscv32 target is needed)")
    return found


def linker() -> str:
    for candidate in (
        shutil.which("ld.lld"),
        "/opt/homebrew/opt/lld/bin/ld.lld",
        str(HERE.parents[1] / "toolchain-work/llvm-build/bin/ld.lld"),
    ):
        if candidate and Path(candidate).is_file():
            return candidate
    raise Stop("ld.lld not found")


def build(source: Path, out: Path) -> bytes:
    """`source` as a flat RV32IM image with `patch` at offset 0. Refuses writable globals."""
    obj, elf, flat = out / "patch.o", out / "patch.elf", out / "patch.bin"
    script = out / "patch.ld"
    script.write_text(
        "SECTIONS { . = 0; .image : { *(.text.patch) *(.text*) *(.rodata*) *(.srodata*) . = ALIGN(4); }\n"
        " .writable : { *(.data*) *(.sdata*) *(.bss*) *(.sbss*) *(COMMON) }\n"
        ' ASSERT(SIZEOF(.writable) == 0, "writable globals are not supported") }\n'
    )
    compile_command = [
        tool("clang"),
        "--target=riscv32-unknown-elf",
        "-march=rv32im",
        "-mabi=ilp32",
        "-Os",
        "-ffreestanding",
        "-fno-jump-tables",
        "-fno-pic",
        "-msmall-data-limit=0",
        "-mno-relax",
        "-ffunction-sections",
        "-I",
        str(HERE),
        "-c",
        str(source),
        "-o",
        str(obj),
    ]
    for command in (
        compile_command,
        [linker(), "-T", str(script), "-e", "patch", "--no-relax", str(obj), "-o", str(elf)],
        [tool("llvm-objcopy"), "-O", "binary", "--only-section=.image", str(elf), str(flat)],
    ):
        if subprocess.run(command).returncode:
            raise Stop(f"{Path(command[0]).name} failed")
    image = flat.read_bytes()
    if not image or len(image) > CODE_MAX:
        raise Stop(f"the function is {len(image)} bytes, 1 to {CODE_MAX} fit")
    return image


def upload(image: bytes, hook: int) -> list[bytes]:
    """The messages of one upload, without DDC/CI framing."""
    begin = struct.pack(">HIBB", len(image), zlib.crc32(image), ABI, hook)
    chunks = [
        payload(DATA, struct.pack(">H", at) + image[at : at + CHUNK])
        for at in range(0, len(image), CHUNK)
    ]
    return [payload(BEGIN, begin), *chunks, payload(COMMIT)]


def describe(data: bytes) -> dict:
    error, state, hook, last, faults = data[1:6]
    out = {
        "error": ERRORS[error % len(ERRORS)],
        "state": STATES[state % 4],
        "hook": hook,
        "last_run": RESULTS[last % len(RESULTS)],
        "faults": faults,
        "received": int.from_bytes(data[6:8], "big"),
    }
    if len(data) == 16:
        out["value"] = int.from_bytes(data[8:12], "big")
        out["runs"] = int.from_bytes(data[12:16], "big")
    elif len(data) == 12:
        out["log"] = int.from_bytes(data[8:12], "big")
    return out


def ask(transport, message: bytes, tries: int = 3) -> bytes:
    """One message and its reply; repeated for a lost or damaged one (a repeated data message is accepted)."""
    for _ in range(tries):
        try:
            data = parse_reply(transport.exchange(message))
        except (TimeoutError, OSError, ValueError):
            data = None
        if data == b"":
            raise Stop(
                "the monitor does not answer developer mode: not armed (hold SELECT on Custom > Developer mode), "
                "or it does not run the developer build"
            )
        if data and data[0] == OPCODE and len(data) in (12, 16):
            return data
    raise Stop("no valid reply")


def log_word(transport, index: int) -> int:
    reply = describe(ask(transport, payload(LOG, bytes([index]))))
    if "log" not in reply:
        raise Stop(f"no log ({reply['error']}): this is not the developer build")
    return reply["log"]


def send(transport, image: bytes, hook: int) -> dict:
    ask(transport, payload(STATUS))  # nothing else goes out unless developer mode answers
    messages = upload(image, hook)
    for i, message in enumerate(messages):
        reply = ask(transport, message)
        done = (
            i == len(messages) - 1 and describe(reply)["state"] == "loaded"
        )  # a repeated commit reports "state"
        if reply[1] and not done:
            raise Stop(f"message {i + 1} of {len(messages)} refused: {describe(reply)['error']}")
    return describe(ask(transport, payload(STATUS)))


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("command", choices=["build", "send", "status", "log", "stop"])
    p.add_argument("source", type=Path, nargs="?", help="the .c file (build, send)")
    p.add_argument("--hook", choices=list(HOOKS), help="where the function runs (send)")
    p.add_argument("--execute", action="store_true", help="talk to the monitor")
    return p


def main(argv=None, transport_factory=HidTransport) -> int:
    args = parser().parse_args(argv)
    if args.command in ("build", "send") and args.source is None:
        print("a source file is needed")
        return 2
    if args.command == "send" and args.hook is None:
        print("--hook is needed")
        return 2
    try:
        image = b""
        if args.command in ("build", "send"):
            with tempfile.TemporaryDirectory() as out:
                image = build(args.source.resolve(), Path(out))
            print(f"{args.source.name}: {len(image)} bytes, CRC-32 {zlib.crc32(image):08x}")
        if args.command == "build":
            return 0
        if not args.execute:
            count = {"send": len(upload(image, HOOKS[args.hook or "tick"])) + 2, "log": 8}.get(
                args.command, 1
            )
            print(
                f"DRY RUN: '{args.command}' would send {count} message(s) with opcode 0xB5. Nothing opened or sent."
            )
            return 0
        transport = transport_factory()
        try:
            if args.command == "send":
                print(send(transport, image, HOOKS[args.hook]))
            elif args.command == "log":
                print([log_word(transport, i) for i in range(8)])
            else:
                print(describe(ask(transport, payload(STOP if args.command == "stop" else STATUS))))
        finally:
            transport.close()
    except Stop as e:
        print(f"STOPPED: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
