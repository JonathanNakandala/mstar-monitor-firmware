# Boot logo guard

| | |
|---|---|
| What it changes | Loading the boot logo (flash partition `0880`): its picture count is set to 0 first, and its checksum is tested before it is unpacked. With a wrong checksum the logo is skipped |
| Why | Dell unpacks a damaged logo and then reads the number of pictures from whatever is in memory. The start can hang there |
| How it was checked | Emulator only: starts with a damaged logo, stock against patched. That test is not in this repository |
| In the installed menu C4 | No, and not on the test monitor: it would have to run before the menu |

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/logo_guard/patch.toml --skip-vectors

`--skip-vectors`: called on its own, the changed function stops in the flash read, with stock too. The patch kit then says
"incomplete". To compare whole starts, use `gate.py`. The guard reads the logo once more than stock, which shows as more writes
of two flash controller registers.
