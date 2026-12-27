"""The build number of the live menu is one the tools know: an unknown one is refused by `send`."""

import re
from pathlib import Path

from liveloop.settings import BUILDS

MENU = Path(__file__).resolve().parents[3] / "firmware/menu/menu.h"


def test_the_live_build_of_the_menu_is_known():
    number = re.search(r'#ifdef LIVECAL\n#define CUSTOM_VERSION "(\d+)"', MENU.read_text(encoding="utf-8"))[1]
    assert BUILDS[int(number)] == "live"
