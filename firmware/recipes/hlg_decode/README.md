# Read HLG as HLG

| | |
|---|---|
| What it changes | An HLG signal gets an HLG curve instead of the PQ curve |
| Why | Stock reads broadcast HDR (HLG) as if it were PQ, which gives the wrong brightness everywhere |
| How it was checked | Emulator only: the table that the firmware builds |
| In the installed menu C4 | Yes, as a choice: HDR screen > HLG. The code there comes from [hdr_tone](../hdr_tone/README.md), which holds the same curve |

The brightness gain of HLG is applied to each colour by itself, which shifts strong colours a little. This recipe does not tell
the source that the monitor takes HLG. PQ and SDR stay as stock.

    poetry run python -I firmware/recipes/gate.py firmware/recipes/hlg_decode/patch.toml

More: [HLG](../../../docs/dell-up2718q/hlg.md).
