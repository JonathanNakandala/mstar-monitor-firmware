"""Optional alias column for the tools that print function names.

Our own function name is always the primary name. With `--alias` a tool adds one more column that carries a vendor
spelling read from a table you supply, `private/function_aliases.tsv` or `--alias-file` (key: our name `repo_name`), plus the `source_pointer` of the
fact. The alias is a spelling only; no source text is stored or printed. Without `--alias` nothing changes.
No alias table is shipped with this project.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from mstarfw.core.errors import MstarfwError

REL = Path("private") / "function_aliases.tsv"
HEADER = ("address", "repo_name", "alias", "source_pointer", "confidence")
ALIAS_OPTION_HELP = "add an `alias` column (a vendor spelling with a source pointer); this project's names stay primary"
ALIAS_FILE_HELP = "alias table to read instead of private/function_aliases.tsv"


@dataclass(frozen=True)
class Alias:
    name: str
    alias: str
    pointer: str
    confidence: str


def default_path() -> Path | None:
    for base in Path(__file__).resolve().parents:
        if (base / REL).is_file():
            return base / REL
    return None


class Aliases:
    def __init__(self, rows: dict[str, Alias]):
        self.rows = rows

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Aliases":
        p = Path(path) if path else default_path()
        if p is None:
            raise MstarfwError(f"--alias needs {REL} (not found above the package); give --alias-file")
        try:
            with open(p, newline="", encoding="utf-8") as f:
                rd = csv.DictReader(f, delimiter="\t")
                if tuple(rd.fieldnames or ()) != HEADER:
                    raise MstarfwError(f"{p}: expected the columns {', '.join(HEADER)}")
                rows: dict[str, Alias] = {}
                for r in rd:
                    rows.setdefault(r["repo_name"], Alias(r["repo_name"], r["alias"], r["source_pointer"], r["confidence"]))
        except OSError as e:
            raise MstarfwError(f"cannot read the alias table {p}: {e}") from e
        return cls(rows)

    def get(self, name: str) -> Alias | None:
        """The alias of a function by our primary name; `name+0xN` (an enclosing-function label) is accepted."""
        return self.rows.get(name.split("+", 1)[0])

    def text(self, name: str) -> str:
        a = self.get(name)
        return a.alias if a else ""

    def pointer(self, name: str) -> str:
        a = self.get(name)
        return a.pointer if a else ""
