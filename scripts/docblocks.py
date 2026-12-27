"""Generated blocks inside hand-written Markdown pages.

A block stands between `<!-- begin generated: NAME -->` and `<!-- end generated: NAME -->`.
"""

from __future__ import annotations

from pathlib import Path


def cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ") or " "


def table(head: list[str], rows: list[list[str]]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    if any(len(r) != len(head) for r in rows):
        raise ValueError(f"a row does not have {len(head)} cells")
    return "\n".join("| " + " | ".join(cell(c) for c in r) + " |" for r in lines)


def replace(page: str, name: str, body: str) -> str:
    begin, end = f"<!-- begin generated: {name} -->", f"<!-- end generated: {name} -->"
    if page.count(begin) != 1 or page.count(end) != 1 or page.index(begin) > page.index(end):
        raise ValueError(f"the page needs exactly one block named {name}")
    return page[: page.index(begin) + len(begin)] + f"\n\n{body}\n\n" + page[page.index(end):]


def finish(wanted: dict[Path, str], check: bool, root: Path, command: str) -> int:
    """Write the pages, or with `check` only say which are out of date (exit code 1)."""
    stale = [p for p, text in wanted.items() if not p.is_file() or p.read_text(encoding="utf-8") != text]
    if check:
        for p in stale:
            print(f"out of date: {p.relative_to(root)}; run `{command}`")
        return 1 if stale else 0
    for p in stale:
        p.write_text(wanted[p], encoding="utf-8")
    print(f"{len(wanted)} pages, {len(stale)} changed")
    return 0
