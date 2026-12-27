"""Every mstarfw command says what it touches and every option and argument has a help text."""

import typer
from typer.testing import CliRunner

from mstarfw import __version__, clidoc
from mstarfw.build import verify
from mstarfw.cli import app

ROOT = typer.main.get_command(app)
COMMANDS = clidoc.typer_commands(ROOT)
# Typer's own completion options carry their help already; nothing here is excused.
ALL = [("mstarfw", p) for p in clidoc.typer_params(ROOT)]
ALL += [(c.name, p) for c in COMMANDS for p in c.params]
ALL += [("build.verify", p) for p in clidoc.argparse_params(verify.parser())]


def test_every_command_and_group_has_help() -> None:
    assert len(COMMANDS) > 100
    assert [c.name for c in COMMANDS if not c.text] == []


def test_every_option_and_argument_has_help() -> None:
    assert [f"{name} {p.name}" for name, p in ALL if not p.help.strip()] == []


def test_every_command_says_what_it_touches() -> None:
    assert [c.name for c in COMMANDS if not c.group and not c.access.startswith(clidoc.ACCESS_KINDS)] == []


def test_version_works_without_a_command() -> None:
    done = CliRunner().invoke(app, ["--version"])
    assert (done.exit_code, done.output) == (0, f"{__version__}\n")
