"""The standby program of your own dump, as `mstarfw pm extract` writes it: one masked file per bank and pm.json.

The masked ranges (key material, and what the tool could not show to be code) stay closed here too: nothing here lists or
changes them. In the emulator's copy they hold 0xA5, the one byte that is not an 8051 instruction, so a run that enters one
stops with an error.

Of bank 1 the tool can show little to be code, so a run that needs bank 1 needs the dump as well. Then the emulator gets those
parts too, unseen. The key material stays closed even then.
"""

import json
from dataclasses import dataclass
from pathlib import Path

MARGIN = 8  # nothing this close to a masked range is listed or changed
UNDEFINED = 0xA5
SCHEMA = "mstarfw.pm/2"


class FolderError(RuntimeError):
    pass


@dataclass(frozen=True)
class Bank:
    number: int
    code: bytes  # position = 8051 code address
    end: int  # first address of the blank rest
    masked: tuple[tuple[int, int], ...]  # (first, one past the last)
    to_run: bytes  # `code` as the emulator gets it

    def closed(self, address: int, length: int = 1) -> bool:
        return any(address < last + MARGIN and first - MARGIN < address + length for first, last in self.masked)

    def free(self, address: int, length: int) -> bool:
        """Blank flash: nothing there, and erased bytes can be written."""
        part = self.code[address : address + length]
        return address >= self.end and len(part) == length and set(part) <= {0xFF} and not self.closed(address, length)


@dataclass(frozen=True)
class Program:
    banks: tuple[Bank, ...]
    common_end: int  # below this address every bank holds the same code
    left_out: str  # why bank 1 is not here, or ""

    def bank(self, number: int) -> Bank:
        for b in self.banks:
            if b.number == number:
                return b
        raise FolderError(f"there is no bank {number} to use. {self.left_out}".strip())

    def images(self, changes: dict[int, dict[int, bytes]] | None = None) -> list[bytes]:
        """The banks for the emulator, with `changes` (bank -> address -> bytes) put in. In memory only."""
        out = []
        for b in self.banks:
            data = bytearray(b.to_run)
            for address, new in (changes or {}).get(b.number, {}).items():
                if b.closed(address, len(new)):
                    raise FolderError(f"bank {b.number}, {address:#06x}: too close to a masked range")
                data[address : address + len(new)] = new
            out.append(bytes(data))
        return out


def _to_run(code: bytes, masked: list[dict], start: int, dump: bytes | None) -> bytes:
    data = bytearray(code)
    if dump is not None:
        data[:] = dump[start : start + len(code)]
        for m in masked:
            first, last = m["offset"], m["offset"] + m["length"]
            data[first:last] = code[first:last]
        if data != code:
            raise FolderError("the dump is not the one this folder was extracted from")
        for m in masked:
            if m["kind"] != "key":
                first, last = m["offset"], m["offset"] + m["length"]
                data[first:last] = dump[start + first : start + last]
    for m in masked:
        if m["kind"] == "key" or dump is None:
            data[m["offset"] : m["offset"] + m["length"]] = bytes([UNDEFINED]) * m["length"]
    return bytes(data)


def load(folder: Path, dump: Path | None = None) -> Program:
    """`dump`: the file the folder was extracted from, for runs that need bank 1."""
    folder = Path(folder)
    try:
        doc = json.loads((folder / "pm.json").read_text())
    except (OSError, ValueError) as e:
        raise FolderError(f"no readable pm.json in {folder}. Make the folder with: poetry run mstarfw pm extract YOUR_DUMP {folder}") from e
    if doc.get("schema") != SCHEMA:
        raise FolderError(f"{folder}/pm.json is of another version ({doc.get('schema')}); extract again")
    whole = Path(dump).read_bytes() if dump else None
    banks, common_end, left_out = [], 0, "The image has one bank only."
    for item in doc["banks"]:
        code = (folder / item["file"]).read_bytes()
        masked = tuple(sorted((m["offset"], m["offset"] + m["length"]) for m in item["masked"]))
        policy = item["bank_policy"]
        if policy:
            mirror = policy["mirror"]
            if mirror["verdict"] != "mirrored":
                left_out = (f"Bank {item['bank']} is left out: its start does not match bank 0 ({mirror['verdict']}), so it is not known "
                            "whether the key mask covers it.")
                continue
            common_end, left_out = mirror["common_end"], ""
        banks.append(Bank(item["bank"], code, item["code_end"], masked, _to_run(code, item["masked"], item["flash_start"], whole)))
    if not banks or banks[0].number != 0:
        raise FolderError(f"{folder}: no bank 0")
    return Program(tuple(banks), common_end, left_out)
