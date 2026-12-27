"""The steps on the way to a flashed monitor: their plain names, and the codes the record file uses.

The record file (ledger.py, schema mstarfw.ledger/1) and the code hold short codes. People see and type the names
here; `fwtool record` takes either.
"""

import re

NAMES = {
    "E0": "two-reads",
    "E1": "rehearsal",
    "E2": "test-sector",
    "E3": "first-data-write",
    "E5": "trailer-rewrite",
    "E10": "programmer-proven",
    "E11": "clamp-works",
    "E12": "loader-works",
    "E13": "fixes-work",
    "E14": "manager-works",
    "E15": "menu-a-works",
    "E16": "menu-b-works",
    "E17": "calibration-a-works",
    "E18": "calibration-b-works",
    "E20": "hdmi-answers",
    "E21": "no-programmer-write",
}
CODES = {name: code for code, name in NAMES.items()}
_CODE = re.compile(r"\bE\d{1,2}\b")


def name(code: str) -> str:
    return NAMES.get(code, code)


def names(codes) -> str:
    return ", ".join(name(c) for c in codes)


def code(word: str) -> str:
    """The code for a name or a code; ValueError for anything else."""
    if word in NAMES:
        return word
    if word in CODES:
        return CODES[word]
    raise ValueError(f"unknown step {word!r}")


def plain(text: str) -> str:
    """`text` with every known code replaced by its name."""
    return _CODE.sub(lambda m: name(m.group()), text)
