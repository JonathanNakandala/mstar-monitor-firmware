"""A private folder for a test: made-up records in a temporary place."""

from pathlib import Path

from fwtool import private


def records(tmp_path: Path, monkeypatch, unit: str, make: bool = False) -> Path:
    """Point the tool at a private folder under tmp_path; returns where the records of `unit` are."""
    monkeypatch.setenv(private.ENV, str(tmp_path / "private"))
    folder = private.of(unit)
    return folder.create("records") if make else folder.records


def make(directory: Path) -> Path:
    return private.make(directory)
