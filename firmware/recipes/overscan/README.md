# No overscan on HDMI

| | |
|---|---|
| What it changes | Two numbers, 97 to 100 (percent), in the only place that asks for the smaller picture |
| Why | Some HDMI video formats lose 3 % at the edges: 1920 x 1080 becomes 1862 x 1046 |
| How it was checked | Emulator only |
| In the installed menu C4 | Yes: Fixes and options > Overscan, with stock's value as the other choice |

What stock trims, when the source does not say "this is computer content":

| Format | RGB | YCbCr |
|---|---|---|
| 480p, 576p, 640x480p, 720p50, 720p60 | Full | 97 % |
| 480i, 576i, 1080i50, 1080i60 | 97 % | 97 % |
| 1080p and all others | Full | Full |

Old video, converted from analogue, can show a few lines of noise at the edges when nothing is trimmed. With two pictures on
screen both are affected.

    poetry run python -I firmware/recipes/gate.py firmware/recipes/overscan/patch.toml

The emulator cannot make an interlaced source, so `windows.py` sets the interlace bit and calls the routine itself. That a real
signal sets that bit was not shown. More: [overscan](../../../docs/dell-up2718q/overscan.md).
