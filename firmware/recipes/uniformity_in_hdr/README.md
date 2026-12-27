# Uniformity Compensation in HDR

| | |
|---|---|
| What it changes | With the option on, Uniformity Compensation stays as you set it when HDR starts. Off by default |
| Why | Stock switches it off for HDR |
| How it was checked | Emulator only |
| In the installed menu C4 | Yes: Fixes and options > Uniformity in HDR |

If a preset other than Standard is selected, stock applies Standard for a moment, with Standard's stored choice. With the option on
that call sees your state, and the stored choice is put back.

Code `E6` over DDC/CI sets and reads the option in this build (0 off, 1 on). It counts from the next start of HDR and is not saved.

    poetry run python -I firmware/recipes/gate.py firmware/recipes/uniformity_in_hdr/patch.toml

More: [uniformity compensation](../../../docs/chip/colour.md#uniformity-compensation).
