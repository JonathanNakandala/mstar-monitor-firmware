"""Command line entry point: builds the Typer app from the command registry and configures logging.

The only place that configures logging. Commands live in `mstarfw/commands/`; see `commands/registry.py`.
"""

from __future__ import annotations

import importlib
import logging
import sys
from enum import Enum

import structlog
import typer

from mstarfw import __version__
from mstarfw.commands.registry import COMMAND_MODULES

app = typer.Typer(help="Read, extract, re-encode and rebuild MStar scaler firmware images. Offline: never touches a monitor.",
                  no_args_is_help=True, add_completion=True)


class LogFormat(str, Enum):
    console = "console"
    json = "json"


def configure_logging(level: str = "WARNING", fmt: LogFormat = LogFormat.console) -> None:
    logging.basicConfig(format="%(message)s", stream=sys.stderr, level=getattr(logging, level.upper()), force=True)
    renderer = structlog.processors.JSONRenderer() if fmt == LogFormat.json else structlog.dev.ConsoleRenderer(colors=False)
    structlog.configure(
        processors=[structlog.stdlib.add_log_level, structlog.processors.TimeStamper(fmt="iso"), renderer],
        logger_factory=structlog.stdlib.LoggerFactory(), wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False)


def show_version(wanted: bool) -> None:
    """Runs before a command is asked for, so that `mstarfw --version` works by itself."""
    if wanted:
        typer.echo(__version__)
        raise typer.Exit()


@app.callback()
def main(log_level: str = typer.Option("WARNING", "--log-level", help="DEBUG, INFO, WARNING, ERROR"),
         log_format: LogFormat = typer.Option(LogFormat.console, "--log-format", help="format of log lines on stderr: console or json"),
         version: bool = typer.Option(False, "--version", is_eager=True, callback=show_version,
                                      help="print the version and exit")) -> None:
    configure_logging(log_level, log_format)


def build_app() -> typer.Typer:
    for name in COMMAND_MODULES:
        importlib.import_module(name).register(app)
    return app


build_app()

if __name__ == "__main__":  # pragma: no cover
    app()
