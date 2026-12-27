"""The diagram of docs/examples/unknown-firmware.md says nothing that the page does not."""

from __future__ import annotations

import html
import re
from pathlib import Path

import pytest

PAGE = Path(__file__).resolve().parents[1] / "docs/examples/unknown-firmware.md"
PROGRAMS = ("mstarfw ", "emu ", "7zz ")


def labels(page: str) -> list[str]:
    diagram = re.search(r"```mermaid\n(.*?)```", page, re.S)
    assert diagram, "no diagram"
    return [html.unescape(t.replace("#quot;", '"')) for t in re.findall(r'\["(.*?)"\]', diagram[1])]


def commands(line: str) -> list[str]:
    """`mstarfw report · mstarfw where`, or `emu discover, four runs`."""
    parts = (part.split(",")[0] for part in line.split(" · "))
    return [part for part in parts if part.startswith(PROGRAMS)]


def faults(page: str) -> list[str]:
    """Commands and section titles in the diagram that the text below it does not have."""
    text = page.split("## 1. ", 1)
    assert len(text) == 2, "no first section"
    body = "## 1. " + text[1]
    headings = re.findall(r"^## (.+)$", body, re.M)
    found = []
    for label in labels(page):
        for title in re.findall(r"<b>(\d\. .*?)</b>", label):
            if title not in headings:
                found.append(f"no section {title!r}")
        for line in label.split("<br/>"):
            for command in commands(line):
                # The text also writes `poetry run mstarfw` and the emulator's whole path.
                if command not in body:
                    found.append(f"command not on the page: {command!r}")
    return found


def test_diagram_matches_the_page() -> None:
    page = PAGE.read_text(encoding="utf-8")
    assert len(labels(page)) >= 8
    assert faults(page) == []


def test_every_mstarfw_command_exists() -> None:
    from typer.main import get_command

    from mstarfw.cli import app

    root = get_command(app)
    named = {
        command
        for label in labels(PAGE.read_text(encoding="utf-8"))
        for line in label.split("<br/>")
        for command in commands(line)
        if command.startswith("mstarfw ")
    }
    assert named
    for line in named:
        command = root
        for word in line.split()[1:]:
            assert word in getattr(command, "commands", {}), line
            command = command.commands[word]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("· mstarfw where<br/>", "· mstarfw find<br/>"),
        ("<b>4. Texts and codes</b>", "<b>4. Words and codes</b>"),
    ],
)
def test_a_wrong_diagram_is_noticed(old: str, new: str) -> None:
    page = PAGE.read_text(encoding="utf-8")
    assert old in page
    assert faults(page.replace(old, new, 1))
