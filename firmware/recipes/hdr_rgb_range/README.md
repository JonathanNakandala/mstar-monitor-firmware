# Limited-range RGB in HDR

| | |
|---|---|
| What it changes | In HDR, an RGB signal that says "limited range" is expanded to full range, as SDR does |
| Why | Stock switches the input conversion off in HDR and never looks at the range, so black would be grey and white too dark |
| How it was checked | Emulator only: the registers are those of the SDR case. That stock's picture is wrong is **inferred** from its code |
| In the installed menu C4 | Yes, without a row in the menu |

Full range, YCbCr, SDR and a signal that states no range stay as stock.

    poetry run python -I firmware/recipes/gate.py firmware/recipes/hdr_rgb_range/patch.toml

The gate ends with exit code 1 and lists 126 register writes. They are the change itself: the 21 registers of the input matrix, in the
six runs with limited-range RGB in HDR. The recipe declares the result (`matrix`) as expected, but not the single registers.
