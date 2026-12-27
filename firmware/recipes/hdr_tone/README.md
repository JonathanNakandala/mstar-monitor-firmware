# HDR tone and HLG as a choice

| | |
|---|---|
| What it changes | Smart HDR Vivid can roll off or clip bright highlights at 1200 cd/m2, and HLG can be read as HLG. Stock by default |
| Why | The monitor cannot show what is above its peak. A roll-off (ITU-R BT.2390) keeps detail there; a clip keeps everything below exact |
| How it was checked | Emulator only: `verify.py` compares the tables with the published formulas |
| In the installed menu C4 | Yes: HDR screen > Tone and HLG |

Code `EF` over DDC/CI in this build:

| Value | HDR10 in Vivid | HLG |
|---|---|---|
| `00` | Stock (after every start) | Stock: read as PQ |
| `01` | Roll-off from the source's peak to 1200 cd/m2 | Stock |
| `02` | PQ, clipped at 1200 cd/m2 | Stock |
| `10` | Stock | Read as HLG, and offered to DisplayPort sources |
| `11`, `12` | Roll-off, clip | Read as HLG |

Other values do nothing. What is offered to the source changes when the monitor next loads its EDID: switch Smart HDR off and on.
HDMI is not changed, and Smart HDR Normal neither.

## Try it

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/hdr_tone/patch.toml
    poetry run python -I firmware/recipes/hdr_tone/verify.py
    poetry run python -I firmware/recipes/gate.py firmware/recipes/hdr_tone/patch.toml

It includes `hlg_decode`. `ddc_new_codes` hooks the same call: list both sources in one `patch.toml`, with
`cflags = ["-DPARSER=ddc_new_codes_dispatch"]`.
