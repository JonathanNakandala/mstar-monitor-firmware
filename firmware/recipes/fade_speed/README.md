# Fade speed, two bytes

| | |
|---|---|
| What it changes | Two bytes of the dimming settings: rise 246 to 192, fall 246 to 240. Smaller is faster |
| Why | Zones reach their level in far fewer frames: 90 % of a small white window after 10 updates, not 72 |
| How it was checked | Emulator only, with the LED message compared frame by frame with a separate model |
| In the installed menu C4 | No. The menu's Response row does the same with code, and can be switched: [dimming](../dimming/README.md) |

    poetry run python -I firmware/recipes/compare.py firmware/recipes/fade_speed/recipe.json

There is nothing to compile, so this is a good first recipe to run and to copy.
