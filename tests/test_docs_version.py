"""The site is built with the same version of Zensical on GitHub and on a computer."""

import re
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def test_zensical_version_is_the_same_everywhere():
    group = tomllib.loads((REPO / "pyproject.toml").read_text())["dependency-groups"]["docs"]
    wanted = re.fullmatch(r"zensical \(==([\d.]+)\)", group[0])[1]
    workflow = (REPO / ".github/workflows/docs.yml").read_text()
    assert re.findall(r"zensical==([\d.]+)", workflow) == [wanted]
    lock = tomllib.loads((REPO / "poetry.lock").read_text())
    assert [p["version"] for p in lock["package"] if p["name"] == "zensical"] == [wanted]
