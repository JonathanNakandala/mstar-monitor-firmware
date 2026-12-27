"""firmware-library/: the catalogue that ships holds no firmware, nothing of one owner's monitor and no private path; git ignores the rest."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from mstarfw.image import library, libtree

REPO = Path(__file__).resolve().parents[1]
FOLDER = REPO / "firmware-library"
SHIPPED = {".gitignore", "README.md", "FIRMWARE_SOURCES.md", "catalog.json", "sources.json", "monitors_manual.json"}
GENERATOR = REPO / "scripts" / "gen_firmware_tables.py"


def published() -> list[dict]:
    records = [r for r in json.loads((FOLDER / "catalog.json").read_text(encoding="utf-8"))["images"] if r.get("published")]
    assert records
    return records


def test_the_catalogue_is_valid_and_written_as_the_tool_writes_it() -> None:
    cat = library.Catalog.load(FOLDER / "catalog.json")
    assert library.check_catalog(cat) == []
    assert cat.dumps() == (FOLDER / "catalog.json").read_text(encoding="utf-8")


def test_published_records_hold_no_dump_no_place_and_no_link() -> None:
    for r in published():
        assert r["kind"] != "full-flash-dump", r["name"]
        assert "partitions" not in r and "pm_key_regions" not in r, r["name"]
        assert not re.search(r"https?://|/Users/|/home/|sharepoint", json.dumps(r), re.I), r["name"]
        assert set(r["provenance"]) == {"source", "license"}, r["name"]


def test_every_hash_on_the_monitor_pages_is_in_the_catalogue() -> None:
    known = [r["sha256"] for r in published()]
    found = 0
    for page in (REPO / "docs" / "monitors").glob("*.md"):
        for digest in re.findall(r"`([0-9a-f]{12}|[0-9a-f]{64})`", page.read_text(encoding="utf-8")):
            found += 1
            assert sum(k.startswith(digest) for k in known) == 1, f"{page.name}: {digest}"
    assert found >= 20


def test_every_monitor_is_known_to_the_sorting() -> None:
    cat, manual = library.Catalog.load(FOLDER / "catalog.json"), libtree.load_manual(REPO)
    assert {libtree.monitor_for(r, cat, manual)["id"] for r in published()} == {m["id"] for m in manual["monitors"]}


def test_the_tables_match_the_catalogue(tmp_path: Path) -> None:
    def check(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, "-B", str(GENERATOR), "--check", *args], capture_output=True, text=True, timeout=60)

    assert check().returncode == 0
    (tmp_path / "firmware-library").mkdir()
    for name in ("FIRMWARE_SOURCES.md", "catalog.json", "monitors_manual.json"):
        shutil.copy(FOLDER / name, tmp_path / "firmware-library" / name)
    page = tmp_path / "firmware-library" / "FIRMWARE_SOURCES.md"
    page.write_text(page.read_text(encoding="utf-8").replace("| M2T204 | Package |", "| M2T205 | Package |"), encoding="utf-8")
    r = check("--root", str(tmp_path))
    assert r.returncode == 1 and "out of date" in r.stdout


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_git_ignores_everything_but_the_shipped_files(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, timeout=60)
    folder = tmp_path / "firmware-library"
    folder.mkdir()
    shutil.copy(FOLDER / ".gitignore", folder)  # on its own, without the rules of the top folder
    names = [*SHIPPED, "my-dump.bin", "UPDATE.DAT", "monitor.upg", "no-ending", "package.zip", "notes.md", "monitors.json", "CATALOG.md",
             "mstar/mst9u4/some-monitor/x.bin", "mstar/mst9u4/some-monitor/README.md", "mstar/mst9u4/some-monitor/versions.json", "private/catalog.json"]
    for name in names:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        if name != ".gitignore":
            (folder / name).write_text("x", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True, timeout=60)
    listed = subprocess.run(["git", "-C", str(tmp_path), "ls-files"], check=True, capture_output=True, text=True, timeout=60).stdout.split()
    assert {n.removeprefix("firmware-library/") for n in listed} == SHIPPED
